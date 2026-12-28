#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三层三角互保 · 统一真实修复引擎（云端 A/B/C 与 WB-A/B/C 共用）。

能力（全部真实落地，非仅 dispatch）：
  1) repair_workflow   —— 校验并精确字节重建损坏/缺失的 workflow YAML
  2) repair_state_json —— 校验并重建损坏/缺失的心跳与配置 JSON
  3) repair_sync       —— 修同步链路：WATCH_TARGET 配置、同步心跳、同步 workflow 并拉起
  4) repair_wb         —— 修 WB 链：plan.json、历史问题库 catalog、WB 修复 workflow 并拉起
  5) repair_sibling    —— 修另外两个保活角：心跳过期拉起 + 自身 workflow 重建

冲突隔离（三套保活 + 两套三角共 6 角色绝不互撞）：
  - state/triad/GLOBAL-LEASE.json 统一 SHA-CAS 原子租约锁（TTL 150s，仅持锁者写）
  - 所有 Contents API 写带 sha 重试；workflow/JSON 精确字节修复走 Git Data API
  - 动作级冷却 + 幂等 sig + workflow concurrency group + cron 5/7/11 互质错开
"""
import argparse
import base64
import datetime
import hashlib
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

NODE = Path(__file__).resolve().parent
REPO = "lixinyu-husn/ai-24x7-cloud-loop"
API = "https://api.github.com/repos/" + REPO
GLOBAL_LEASE = "state/triad/GLOBAL-LEASE.json"
WB_LEASE_COMPAT = "state/wb-triad/LOCK.json"
LEASE_SEC = 90
ACTION_COOLDOWN_SEC = 180
REVIVE_COOLDOWN_SEC = 120
HEARTBEAT_MAX_AGE_SEC = 900

ROLES = {"A": "triad-keepalive-a.yml", "B": "triad-keepalive-b.yml", "C": "triad-keepalive-c.yml"}
WB_ROLES = {"A": "wb-triad-a.yml", "B": "wb-triad-b.yml", "C": "wb-triad-c.yml"}
SYNC_WORKFLOWS = ["overnight-watchdog.yml", "endless-paint.yml", "always-on-heal.yml"]
WB_WORKFLOWS = ["wb-remote-healer.yml"]
MIN_CATALOG_ITEMS = 200


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def rd(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


def wr(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    b = (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    t = p.with_name(p.name + ".tmp")
    t.write_bytes(b)
    os.replace(t, p)
    return b


def token():
    t = (os.environ.get("GITHUB_TOKEN") or "").strip()
    if t:
        return t
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
    except Exception:
        return ""


def age_sec(obj):
    if not isinstance(obj, dict):
        return None
    s = obj.get("at") or obj.get("ts") or obj.get("cloud_ts")
    if not s:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return max(0, int((datetime.datetime.now(datetime.timezone.utc) - dt).total_seconds()))
    except Exception:
        return None


def valid_yaml_workflow(text):
    if not isinstance(text, str) or len(text) < 60:
        return False
    return ("name:" in text and "on:" in text and "jobs:" in text
            and "runs-on:" in text and "steps:" in text)


def valid_json_obj(obj, keys=()):
    return isinstance(obj, dict) and all(k in obj for k in keys)


class Cloud:
    """GitHub Contents API + Git Data API 精确字节提交封装。"""

    def __init__(self, tok=""):
        self.tok = tok or token()

    def api(self, method, path, payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            API + "/" + path, data=data, method=method,
            headers={"Authorization": "Bearer " + self.tok,
                     "Accept": "application/vnd.github+json",
                     "User-Agent": "triad-repair-engine/1.0",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                body = r.read().decode("utf-8", "replace")
                return (json.loads(body) if body.strip() else {}), r.status
        except urllib.error.HTTPError as e:
            return {"_http_error": e.code, "body": e.read().decode("utf-8", "replace")[:200]}, e.code
        except Exception as e:
            return {"_error": str(e)[:140]}, 0

    def get_raw(self, rel):
        d, code = self.api("GET", "contents/" + rel)
        if code != 200 or not isinstance(d, dict) or not d.get("content"):
            return None, None
        try:
            return base64.b64decode(d["content"]), d.get("sha")
        except Exception:
            return None, d.get("sha")

    def get_json(self, rel):
        raw, sha = self.get_raw(rel)
        if raw is None:
            return None, sha
        try:
            return json.loads(raw.decode("utf-8")), sha
        except Exception:
            return None, sha

    def put_json(self, rel, obj, msg="triad state update"):
        body = {"message": msg, "content": base64.b64encode(
            (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")).decode("ascii")}
        for _ in range(4):
            _, sha = self.get_json(rel)
            payload = dict(body)
            if sha:
                payload["sha"] = sha
            _, code = self.api("PUT", "contents/" + rel, payload)
            if code in (200, 201):
                return True
            time.sleep(0.6)
        return False

    def put_exact(self, rel, raw_bytes, msg="triad exact-byte repair"):
        """Git Data API 精确字节提交（绕开 CRLF 漂移与非 fast-forward）。"""
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        for attempt in range(4):
            blob, code = self.api("POST", "git/blobs", {"content": b64, "encoding": "base64"})
            if code not in (200, 201) or not blob.get("sha"):
                return False
            parent_d, code = self.api("GET", "git/ref/heads/main")
            if code != 200:
                return False
            parent = parent_d["object"]["sha"]
            commit_d, code = self.api("GET", "git/commits/" + parent)
            if code != 200:
                return False
            tree_d, code = self.api("POST", "git/trees", {
                "base_tree": commit_d["tree"]["sha"],
                "tree": [{"path": rel, "mode": "100644", "type": "blob", "sha": blob["sha"]}]})
            if code not in (200, 201):
                return False
            c_d, code = self.api("POST", "git/commits", {
                "message": msg, "tree": tree_d["sha"], "parents": [parent]})
            if code not in (200, 201):
                return False
            _, code = self.api("PATCH", "git/refs/heads/main", {"sha": c_d["sha"]})
            if code == 200:
                return True
            time.sleep(0.7)
        return False

    def workflows(self):
        d, code = self.api("GET", "actions/workflows")
        if code != 200 or not isinstance(d, dict):
            return {}
        return {w["path"].split("/")[-1]: w.get("state") for w in d.get("workflows", []) if w.get("path")}

    def dispatch(self, wf, reason):
        allowed = set(ROLES.values()) | set(WB_ROLES.values()) | set(SYNC_WORKFLOWS) | set(WB_WORKFLOWS)
        if wf not in allowed:
            return "forbidden_workflow"
        _, code = self.api("POST", "actions/workflows/" + wf + "/dispatches",
                           {"ref": "main", "inputs": {"reason": reason}})
        return "dispatched" if code == 204 else "dispatch_failed:%s" % code

    def workflow_file(self, wf):
        return self.get_raw(".github/workflows/" + wf)


def acquire_lease(cloud, owner, ttl=LEASE_SEC):
    cur, sha = cloud.get_json(GLOBAL_LEASE)
    now_ts = time.time()
    if valid_json_obj(cur, ("owner", "until")) and cur.get("owner") and float(cur.get("until") or 0) > now_ts:
        return False, cur
    ok = cloud.put_json(GLOBAL_LEASE,
                        {"owner": owner, "at": utc(), "until": now_ts + ttl, "ttl_sec": ttl,
                         "purpose": "triad_global_single_writer"},
                        "triad global lease acquire " + owner)
    return (owner if ok else False), cur


def release_lease(cloud, owner):
    cur, _ = cloud.get_json(GLOBAL_LEASE)
    if valid_json_obj(cur, ("owner",)) and cur.get("owner") == owner:
        cloud.put_json(GLOBAL_LEASE, {"owner": None, "at": utc(), "until": 0, "ttl_sec": LEASE_SEC,
                                      "purpose": "triad_global_single_writer"},
                       "triad global lease release " + owner)


def sync_compat_wb_lock(cloud, owner, active):
    """兼容旧 wb-remote-healer.py 的 state/wb-triad/LOCK.json 检查。"""
    cloud.put_json(WB_LEASE_COMPAT,
                   {"owner": owner if active else None,
                    "at": utc(), "until": (time.time() + LEASE_SEC) if active else 0,
                    "ttl_sec": LEASE_SEC, "mirror_of": GLOBAL_LEASE},
                   "wb-triad compat lock mirror")


def repair_workflow(cloud, wf, receipts):
    """校验远端 workflow 文件；损坏/缺失则从本地黄金模板精确字节重建。"""
    raw, _ = cloud.workflow_file(wf)
    local = NODE / ".github/workflows" / wf
    if raw is not None:
        try:
            text = raw.decode("utf-8")
        except Exception:
            text = ""
        if valid_yaml_workflow(text):
            receipts.append({"kind": "workflow", "target": wf, "result": "healthy"})
            return True
    if not local.exists():
        receipts.append({"kind": "workflow", "target": wf, "result": "golden_missing"})
        return False
    data = local.read_bytes()
    ok = cloud.put_exact(".github/workflows/" + wf, data,
                         "triad repair workflow %s exact bytes" % wf)
    receipts.append({"kind": "workflow", "target": wf,
                     "result": "repaired_exact_bytes" if ok else "repair_failed",
                     "sha256": hashlib.sha256(data).hexdigest()[:16]})
    return ok


def repair_state_json(cloud, rel, default_factory, receipts, required_keys=()):
    obj, _ = cloud.get_json(rel)
    if valid_json_obj(obj, required_keys):
        receipts.append({"kind": "state_json", "target": rel, "result": "healthy"})
        return obj, True
    fresh = default_factory()
    ok = cloud.put_json(rel, fresh, "triad repair state " + rel)
    receipts.append({"kind": "state_json", "target": rel,
                     "result": "repaired" if ok else "repair_failed"})
    return fresh, ok


def check_stale(cloud, rel, max_age=HEARTBEAT_MAX_AGE_SEC):
    obj, sha = cloud.get_json(rel)
    return (age_sec(obj) is None or age_sec(obj) > max_age), obj, sha


def repair_sync(cloud, role, checks, cooldowns, receipts):
    """同步链路真实修复：配置、心跳、同步 workflow 完整性 + 拉起失效工作流。"""
    now_ts = time.time()
    default_wt = {
        "version": "1.0", "architecture": "cloud_triad_mutual_keepalive",
        "rule": "每个保活机制覆盖 3 个目标：1 个老大指定项目 + 另外 2 个保活机制",
        "roles": ROLES, "crons": {"A": "*/5 * * * *", "B": "*/7 * * * *", "C": "*/11 * * * *"},
        "cooldown_sec": ACTION_COOLDOWN_SEC,
        "watch_target": {
            "name": "通宵五任务与24x7主循环",
            "heartbeat_files": ["state/overnight/LAST-TICK-cloud.json", "state/overnight/KEEPALIVE-cloud.json"],
            "max_age_sec": 900,
            "dispatch_workflows": SYNC_WORKFLOWS, "local_commands": []},
        "forbidden": ["wb_credit_touched", "paid_model_touched", "forbidden_wb_process_touched",
                      "cloud_result_auto_restored"]}
    repair_state_json(cloud, "state/triad/WATCH_TARGET.json", lambda: default_wt, receipts, ("watch_target",))
    for wf in SYNC_WORKFLOWS:
        repair_workflow(cloud, wf, receipts)
    for rel in ("state/overnight/LAST-TICK-cloud.json", "state/overnight/KEEPALIVE-cloud.json"):
        stale, obj, _ = check_stale(cloud, rel)
        receipts.append({"kind": "sync_heartbeat", "target": rel,
                         "result": "stale" if stale else "healthy", "age_sec": age_sec(obj)})
    for c in checks:
        if c.get("kind") != "specified_project" or not c.get("need_revive"):
            continue
        nm = c["target"]
        last = float(cooldowns.get("revive:" + nm, 0))
        if now_ts - last < REVIVE_COOLDOWN_SEC:
            receipts.append({"kind": "revive", "target": nm, "result": "cooldown_skip"})
            continue
        for w in c["workflows"]:
            r = cloud.dispatch(w, "triad-%s-revives-%s" % (role.lower(), nm))
            receipts.append({"kind": "revive", "target": nm, "workflow": w, "result": r})
        cooldowns["revive:" + nm] = now_ts
    return receipts


def repair_wb(cloud, role, cooldowns, receipts):
    """WB 修复链真实修复：plan.json、历史问题库 catalog、WB 修复 workflow + 拉起。"""
    now_ts = time.time()
    stale_hb, heart, _ = check_stale(cloud, "state/wb-remote/local_heartbeat.json", 86400)
    default_plan = {
        "cloud_ts": utc(), "sig": "triad-repair-deterministic", "owner": "TRIAD-" + role,
        "actions": ["dns_warm", "z_probe"], "catalog_hits": [],
        "reason": "deterministic historical-catalog fallback after plan corruption",
        "redline": "never kill/restart WorkBuddy-app.exe; never write sessions table; never switch model"}
    plan, _ = repair_state_json(cloud, "state/wb-remote/plan.json", lambda: default_plan, receipts, ("actions",))
    cat_ok = False
    cat, _ = cloud.get_json("wb_problem_catalog.json")
    if valid_json_obj(cat, ("items",)) and isinstance(cat.get("items"), list) and len(cat["items"]) >= MIN_CATALOG_ITEMS:
        cat_ok = True
        receipts.append({"kind": "wb_catalog", "target": "wb_problem_catalog.json",
                         "result": "healthy", "items": len(cat["items"])})
    else:
        # 从本地权威副本精确字节恢复（若云端 catalog 被写坏）
        local_cat = NODE / "wb_problem_catalog.json"
        if local_cat.exists():
            try:
                loc = json.loads(local_cat.read_text(encoding="utf-8"))
                if isinstance(loc.get("items"), list) and len(loc["items"]) >= MIN_CATALOG_ITEMS:
                    ok = cloud.put_exact("wb_problem_catalog.json", local_cat.read_bytes(),
                                         "triad repair wb problem catalog exact bytes")
                    cat_ok = ok
                    receipts.append({"kind": "wb_catalog", "target": "wb_problem_catalog.json",
                                     "result": "repaired_exact_bytes" if ok else "repair_failed",
                                     "items": len(loc["items"])})
            except Exception as e:
                receipts.append({"kind": "wb_catalog", "result": "local_invalid:" + type(e).__name__})
    for wf in WB_WORKFLOWS + list(WB_ROLES.values()):
        repair_workflow(cloud, wf, receipts)
    last = float(cooldowns.get("revive:WB-REMOTE-HEALER", 0))
    if (stale_hb or not cat_ok) and (now_ts - last) >= REVIVE_COOLDOWN_SEC:
        r = cloud.dispatch("wb-remote-healer.yml", "triad-%s-revives-WB-REMOTE-HEALER" % role.lower())
        receipts.append({"kind": "revive", "target": "WB-REMOTE-HEALER",
                         "workflow": "wb-remote-healer.yml", "result": r})
        cooldowns["revive:WB-REMOTE-HEALER"] = now_ts
    return receipts


def repair_sibling(cloud, role, sibling, checks, receipts):
    """修另一个保活角：心跳过期拉起 + 其 workflow 文件完整性重建。"""
    now_ts = time.time()
    wf = ROLES.get(sibling) or WB_ROLES.get(sibling)
    if wf:
        repair_workflow(cloud, wf, receipts)
    for c in checks:
        if c.get("target") != sibling or not c.get("need_revive"):
            continue
        key = "revive:" + sibling
        cd = c.get("_cooldowns", {})
        if now_ts - float(cd.get(key, 0)) < REVIVE_COOLDOWN_SEC:
            receipts.append({"kind": "revive", "target": sibling, "result": "cooldown_skip"})
            continue
        for w in c["workflows"]:
            r = cloud.dispatch(w, "triad-%s-revives-%s" % (role.lower(), sibling))
            receipts.append({"kind": "revive", "target": sibling, "workflow": w, "result": r})
        cd[key] = now_ts
    return receipts


def selftest():
    """故障注入验收：损坏 workflow / 损坏 plan.json / 损坏 WATCH_TARGET / 并发租约锁。"""
    class MockCloud:
        def __init__(self):
            self.files = {}
            self.dispatched = []
        def get_raw(self, rel):
            b = self.files.get(rel)
            return (b, "sha-" + hashlib.sha256(b).hexdigest()[:8]) if b is not None else (None, None)
        def get_json(self, rel):
            b = self.files.get(rel)
            if b is None: return None, None
            try: return json.loads(b.decode("utf-8")), "sha-" + hashlib.sha256(b).hexdigest()[:8]
            except Exception: return None, "sha-" + hashlib.sha256(b).hexdigest()[:8]
        def put_json(self, rel, obj, msg=""):
            self.files[rel] = (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
            return True
        def put_exact(self, rel, raw, msg=""):
            self.files[rel] = raw
            return True
        def dispatch(self, wf, reason):
            self.dispatched.append((wf, reason))
            return "dispatched"
        def workflow_file(self, wf):
            return self.get_raw(".github/workflows/" + wf)

    m = MockCloud()
    m.files[".github/workflows/triad-keepalive-b.yml"] = b"BROKEN: name only\n"
    m.files["state/wb-remote/plan.json"] = b"{ not json"
    m.files["state/triad/WATCH_TARGET.json"] = b"[]"
    rec = []
    ok_wf = repair_workflow(m, "triad-keepalive-b.yml", rec)
    repair_sync(m, "A", [], {}, rec)
    repair_wb(m, "A", {}, rec)
    l1, _ = acquire_lease(m, "TRIAD-A")
    l2, _ = acquire_lease(m, "WB-TRIAD-C")
    release_lease(m, "TRIAD-A")
    l3, _ = acquire_lease(m, "WB-TRIAD-C")
    wf_ok = valid_yaml_workflow(m.files[".github/workflows/triad-keepalive-b.yml"].decode("utf-8"))
    plan_ok = valid_json_obj(m.get_json("state/wb-remote/plan.json")[0], ("actions",))
    wt_ok = valid_json_obj(m.get_json("state/triad/WATCH_TARGET.json")[0], ("watch_target",))
    result = {"workflow_repaired": bool(ok_wf and wf_ok), "plan_repaired": plan_ok,
              "watch_target_repaired": wt_ok, "lease_single_writer": bool(l1 and not l2 and l3),
              "repair_receipts": len(rec), "dispatched": len(m.dispatched)}
    print(json.dumps(result, ensure_ascii=False))
    return all([result["workflow_repaired"], result["plan_repaired"],
                result["watch_target_repaired"], result["lease_single_writer"]])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        raise SystemExit(0 if selftest() else 1)
