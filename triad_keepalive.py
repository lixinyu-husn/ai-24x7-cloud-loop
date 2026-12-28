#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端三层三角互保：A/B/C 每个保活盯 1 个指定项目 + 另外 2 个保活机制，任一失效由另两者修复。"""
import argparse, base64, datetime, hashlib, json, os, subprocess, sys, time, urllib.request
from pathlib import Path

NODE = Path(__file__).resolve().parent
STATE = NODE / "state/triad"
REPO = "lixinyu-husn/ai-24x7-cloud-loop"
API = "https://api.github.com/repos/" + REPO
ROLES = {"A": "triad-keepalive-a.yml", "B": "triad-keepalive-b.yml", "C": "triad-keepalive-c.yml"}
CRONS = {"A": "*/5 * * * *", "B": "*/7 * * * *", "C": "*/11 * * * *"}
COOLDOWN_SEC = 120

def utc(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def rd(p, d):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return d
def wr(p, o):
    p.parent.mkdir(parents=True, exist_ok=True)
    b = (json.dumps(o, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    t = p.with_name(p.name + ".tmp"); t.write_bytes(b); os.replace(t, p)
    return hashlib.sha256(b).hexdigest()

def token():
    t = os.environ.get("GITHUB_TOKEN", "").strip()
    if t: return t
    try: return subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
    except Exception: return ""

def api(method, path, payload=None, tok=""):
    t = tok or token()
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(API + "/" + path, data=data, method=method,
        headers={"Authorization": "Bearer " + t, "Accept": "application/vnd.github+json",
                 "User-Agent": "triad-keepalive/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def dispatch(wf, reason, tok=""):
    try:
        api("POST", "actions/workflows/" + wf + "/dispatches",
            {"ref": "main", "inputs": {"reason": reason}}, tok)
        return "dispatched"
    except Exception as e:
        return "dispatch_failed:" + str(e)[:80]

def age_sec(p):
    if not p.exists(): return None
    s = rd(p, {}).get("at")
    if not s: return None
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return max(0, int((datetime.datetime.now(datetime.timezone.utc) - dt).total_seconds()))
    except Exception: return None

def gen_workflows():
    for role, wf in ROLES.items():
        txt = f"""name: AI 24x7 Triad Keepalive {role} (triangle mutual heal)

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
      - name: Triad {role} guards target + 2 sibling keepalives
        env:
          GITHUB_TOKEN: ${{{{ secrets.GITHUB_TOKEN }}}}
          AI_ENDPOINT: ''
          AI_API_KEY: ''
          FREE_AI_ENDPOINT: ''
          FREE_AI_KEY: ''
        run: python triad_keepalive.py --role {role} --source cloud
"""
        (NODE / ".github/workflows" / wf).write_text(txt, encoding="utf-8")
    cfg = {
        "version": "1.0", "architecture": "cloud_triad_mutual_keepalive",
        "rule": "每个保活机制覆盖 3 个目标：1 个老大指定项目 + 另外 2 个保活机制",
        "roles": ROLES, "crons": CRONS, "cooldown_sec": COOLDOWN_SEC,
        "watch_target": {
            "name": "通宵五任务与24x7主循环",
            "heartbeat_files": ["state/overnight/LAST-TICK-cloud.json", "state/overnight/KEEPALIVE-cloud.json"],
            "max_age_sec": 900,
            "dispatch_workflows": ["overnight-watchdog.yml", "endless-paint.yml", "always-on-heal.yml"],
            "local_commands": []
        },
        "forbidden": ["wb_credit_touched", "paid_model_touched", "forbidden_wb_process_touched", "cloud_result_auto_restored"]
    }
    wr(STATE / "WATCH_TARGET.json", cfg)
    print("WORKFLOWS_GENERATED", len(ROLES))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["A", "B", "C"], default="A")
    ap.add_argument("--source", default="cloud")
    ap.add_argument("--generate-workflows", action="store_true")
    a = ap.parse_args()
    if a.generate_workflows:
        gen_workflows(); return
    role = a.role
    cfg = rd(STATE / "WATCH_TARGET.json", {})
    cooldown = rd(STATE / "COOLDOWN.json", {})
    tok = token()
    targets = []
    wt = cfg.get("watch_target", {})
    targets.append({"name": "WATCH_TARGET:" + wt.get("name", "default"),
                    "kind": "specified_project", "dispatch_workflows": wt.get("dispatch_workflows", []),
                    "heartbeat_files": wt.get("heartbeat_files", []), "max_age_sec": wt.get("max_age_sec", 900)})
    for sib in [x for x in ROLES if x != role]:
        targets.append({"name": "TRIAD-" + sib, "kind": "sibling_keepalive",
                        "dispatch_workflows": [ROLES[sib]],
                        "heartbeat_files": [f"state/triad/TRIAD-{sib}.json"], "max_age_sec": 900})

    actions = []
    wf_state = {}
    try:
        for w in api("GET", "actions/workflows", tok=tok).get("workflows", []):
            wf_state[w["path"].split("/")[-1]] = w["state"]
    except Exception as e:
        actions.append({"target": "workflow_state_api", "action": "error", "error": str(e)[:80]})

    for tg in targets:
        name = tg["name"]
        ages = {f: age_sec(NODE / f) for f in tg["heartbeat_files"]}
        stale = any(v is None or v > tg["max_age_sec"] for v in ages.values())
        inactive = [w for w in tg["dispatch_workflows"] if wf_state.get(w) not in (None, "active")]
        missing = [w for w in tg["dispatch_workflows"] if w not in wf_state]
        need = stale or bool(inactive) or bool(missing)
        last = cooldown.get(name, 0)
        cooled = (time.time() - last) >= COOLDOWN_SEC
        act = "ok"
        if need and cooled:
            for w in tg["dispatch_workflows"]:
                r = dispatch(w, f"triad-{role.lower()}-revives-{name}", tok)
                actions.append({"target": name, "workflow": w, "action": r})
                act = "revived" if r == "dispatched" else "revive_failed"
            cooldown[name] = time.time()
        elif need:
            act = "cooldown_skip"
        actions.append({"target": name, "kind": tg["kind"], "heartbeat_ages_sec": ages,
                        "stale": stale, "inactive": inactive, "missing": missing, "result": act})

    me = {"role": "TRIAD-" + role, "status": "alive", "source": a.source, "at": utc(),
          "guards": ["WATCH_TARGET"] + ["TRIAD-" + x for x in ROLES if x != role],
          "guard_count": 3, "actions": actions,
          "forbidden_wb_process_touched": False, "wb_credit_touched": False, "paid_model_touched": False,
          "cloud_result_auto_restored": False}
    wr(STATE / f"TRIAD-{role}.json", me)
    wr(STATE / "COOLDOWN.json", cooldown)
    audit = STATE / "TRIAD-AUDIT.jsonl"
    audit.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"at": me["at"], "role": role, "guards": me["guards"],
                       "revived": [x for x in actions if x.get("action") == "dispatched"]},
                      ensure_ascii=False) + "\n"
    with open(audit, "a", encoding="utf-8") as f: f.write(line)
    def put_state(rel, content):
        for _ in range(3):
            try:
                cur = None
                try: cur = api("GET", "contents/" + rel, tok=tok).get("sha")
                except Exception: pass
                body = {"message": "triad-" + role.lower() + " heartbeat",
                        "content": base64.b64encode(content.encode("utf-8")).decode("ascii")}
                if cur: body["sha"] = cur
                api("PUT", "contents/" + rel, body, tok); return True
            except Exception: time.sleep(1)
        return False
    put_state(f"state/triad/TRIAD-{role}.json", json.dumps(me, ensure_ascii=False, indent=2) + "\n")
    try: put_state("state/triad/TRIAD-AUDIT.jsonl", audit.read_text(encoding="utf-8")[-20000:] + line)
    except Exception: pass
    print(json.dumps({"role": role, "status": "alive", "guards": me["guards"],
                      "actions": actions, "workflow_states": wf_state}, ensure_ascii=False))

if __name__ == "__main__":
    main()
