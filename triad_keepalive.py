#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端三层三角互保：A/B/C 每个保活盯 1 个指定项目 + 另外 2 个保活机制，真实修复落地。

修复能力由 triad_repair_engine.py 提供（同步修复、WB 修复、兄弟保活修复、workflow 精确字节重建）。
防冲突：全 6 角色共享 state/triad/GLOBAL-LEASE.json SHA-CAS 原子租约锁 + 动作冷却 + 幂等。
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import triad_repair_engine as eng

NODE = Path(__file__).resolve().parent
STATE = NODE / "state/triad"
ROLES = eng.ROLES
CRONS = {"A": "*/5 * * * *", "B": "*/7 * * * *", "C": "*/11 * * * *"}


def gen_workflows():
    for role, wf in ROLES.items():
        txt = f"""name: AI 24x7 Triad Keepalive {role} (triangle mutual heal + real repair)

on:
  schedule:
    - cron: '{CRONS[role]}'
  workflow_dispatch:
    inputs:
      reason:
        description: '触发原因'
        required: false
        default: 'triad-{role.lower()}-dispatch'

permissions:
  contents: write
  actions: write

concurrency:
  group: ai-24x7-triad-{role.lower()}
  cancel-in-progress: false

jobs:
  triad_{role.lower()}:
    runs-on: ubuntu-latest
    timeout-minutes: 6
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Triad {role} guards target + 2 sibling keepalives with real repair
        env:
          GITHUB_TOKEN: ${{{{ secrets.GITHUB_TOKEN }}}}
          AI_ENDPOINT: ''
          AI_API_KEY: ''
          FREE_AI_ENDPOINT: ''
          FREE_AI_KEY: ''
        run: python triad_keepalive.py --role {role} --source cloud
"""
        (NODE / ".github/workflows" / wf).write_text(txt, encoding="utf-8")
    cfg = eng.rd(STATE / "WATCH_TARGET.json", {})
    if not cfg.get("watch_target"):
        cfg = {
            "version": "1.0", "architecture": "cloud_triad_mutual_keepalive",
            "rule": "每个保活机制覆盖 3 个目标：1 个老大指定项目 + 另外 2 个保活机制",
            "roles": ROLES, "crons": CRONS, "cooldown_sec": eng.ACTION_COOLDOWN_SEC,
            "watch_target": {
                "name": "通宵五任务与24x7主循环",
                "heartbeat_files": ["state/overnight/LAST-TICK-cloud.json", "state/overnight/KEEPALIVE-cloud.json"],
                "max_age_sec": 900,
                "dispatch_workflows": eng.SYNC_WORKFLOWS, "local_commands": []},
            "repair_engine": "triad_repair_engine.py",
            "forbidden": ["wb_credit_touched", "paid_model_touched",
                          "forbidden_wb_process_touched", "cloud_result_auto_restored"]}
        eng.wr(STATE / "WATCH_TARGET.json", cfg)
    print("WORKFLOWS_GENERATED", len(ROLES))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["A", "B", "C"], default="A")
    ap.add_argument("--source", default="cloud")
    ap.add_argument("--generate-workflows", action="store_true")
    a = ap.parse_args()
    if a.generate_workflows:
        gen_workflows()
        return

    role = a.role
    me = "TRIAD-" + role
    cloud = eng.Cloud()
    cfg = eng.rd(STATE / "WATCH_TARGET.json", {})
    wt = cfg.get("watch_target", {})
    cooldowns, _ = cloud.get_json("state/triad/COOLDOWN.json")
    cooldowns = cooldowns if isinstance(cooldowns, dict) else {}
    wf_state = cloud.workflows()

    # 三目标检测：指定项目 + 另外两个保活角
    targets = [{"name": "WATCH_TARGET:" + wt.get("name", "通宵五任务与24x7主循环"),
                "kind": "specified_project",
                "dispatch_workflows": wt.get("dispatch_workflows", eng.SYNC_WORKFLOWS),
                "heartbeat_files": wt.get("heartbeat_files", []),
                "max_age_sec": int(wt.get("max_age_sec", 900))}]
    for sib in [x for x in ROLES if x != role]:
        targets.append({"name": "TRIAD-" + sib, "kind": "sibling_keepalive",
                        "dispatch_workflows": [ROLES[sib]],
                        "heartbeat_files": ["state/triad/TRIAD-%s.json" % sib],
                        "max_age_sec": 900})
    checks = []
    for tg in targets:
        ages = {}
        for f in tg["heartbeat_files"]:
            o, _ = cloud.get_json(f)
            ages[f] = eng.age_sec(o)
        stale = any(v is None or v > tg["max_age_sec"] for v in ages.values()) if ages else True
        inactive = [w for w in tg["dispatch_workflows"] if wf_state.get(w) not in (None, "active")]
        missing = [w for w in tg["dispatch_workflows"] if w not in wf_state]
        checks.append({"target": tg["name"], "kind": tg["kind"],
                       "workflows": tg["dispatch_workflows"], "heartbeat_ages_sec": ages,
                       "stale": stale, "inactive": inactive, "missing": missing,
                       "need_revive": stale or bool(inactive) or bool(missing),
                       "_cooldowns": cooldowns})

    # 全局单写者租约锁：持锁者执行真实修复（同步 + WB + 兄弟 + workflow 重建）
    owner, _ = eng.acquire_lease(cloud, me)
    receipts = []
    if owner == me:
        try:
            eng.sync_compat_wb_lock(cloud, me, True)
            eng.repair_sync(cloud, role, checks, cooldowns, receipts)
            eng.repair_wb(cloud, role, cooldowns, receipts)
            for sib in [x for x in ROLES if x != role]:
                eng.repair_sibling(cloud, role, "TRIAD-" + sib, checks, receipts)
            # 顺带修主三角 A/B/C 自身 workflow 文件（互修落地）
            for wf in ROLES.values():
                eng.repair_workflow(cloud, wf, receipts)
            cloud.put_json("state/triad/COOLDOWN.json", cooldowns, "triad-" + role.lower() + " cooldown")
        finally:
            eng.sync_compat_wb_lock(cloud, me, False)
            eng.release_lease(cloud, me)

    me_rec = {"role": me, "status": "alive", "source": a.source, "at": eng.utc(),
              "guards": ["WATCH_TARGET"] + ["TRIAD-" + x for x in ROLES if x != role],
              "guard_count": 3, "checks": [{k: v for k, v in c.items() if not k.startswith("_")} for c in checks],
              "lease_owner": owner, "lock_contended": owner != me,
              "repair_receipts": receipts,
              "repair_capabilities": ["sync", "wb", "sibling_revive", "workflow_exact_byte_rebuild"],
              "forbidden_wb_process_touched": False, "wb_credit_touched": False,
              "paid_model_touched": False, "cloud_result_auto_restored": False}
    eng.wr(STATE / ("%s.json" % me), me_rec)
    cloud.put_json("state/triad/%s.json" % me, me_rec, "triad-" + role.lower() + " heartbeat")
    audit = STATE / "TRIAD-AUDIT.jsonl"
    line = json.dumps({"at": me_rec["at"], "role": role, "lease": owner,
                       "repairs": [r for r in receipts if "repaired" in r.get("result", "")
                                   or r.get("result") == "dispatched"]}, ensure_ascii=False) + "\n"
    with open(audit, "a", encoding="utf-8") as f:
        f.write(line)
    old_audit, _ = cloud.get_raw("state/triad/TRIAD-AUDIT.jsonl")
    tail = ((old_audit.decode("utf-8", "replace") if old_audit else "")[-18000:] + line).encode("utf-8")
    cloud.put_exact("state/triad/TRIAD-AUDIT.jsonl", tail, "triad-" + role.lower() + " audit append")
    print(json.dumps({"role": me, "status": "alive", "guards": me_rec["guards"],
                      "lease_owner": owner, "repair_receipts": len(receipts),
                      "repaired": [r for r in receipts if "repaired" in r.get("result", "")],
                      "dispatched": [r for r in receipts if r.get("result") == "dispatched"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
