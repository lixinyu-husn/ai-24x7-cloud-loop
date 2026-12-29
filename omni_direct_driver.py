# -*- coding: utf-8 -*-
"""全知 1 亿集群 · 直连 GitHub 权威源执行器（绕过 Actions runner 排队）。

与云端 workflow 使用完全相同的 omni_swarm_1e8.py / omni_hourly_coupling.py 源码：
  拉取权威状态 -> 本地真实执行 cycle / coupling -> Git Data API 原子提交（CAS 乐观并发）
文件级证据：state/billion/DIRECT_DRIVER.json 记录每次直连驱动的执行时间、代次与原因。

用法：
  python omni_direct_driver.py --catchup 4     # 补齐 4 次缺失的小时耦合
  python omni_direct_driver.py --tick          # 守护单次巡检（心跳/耦合超龄才动）
  python omni_direct_driver.py --status        # 只读权威状态
"""
import argparse
import base64
import datetime as dt
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = os.environ.get("OMNI_SWARM_REPO", "lixinyu-husn/ai-24x7-cloud-loop")
BRANCH = os.environ.get("OMNI_SWARM_BRANCH", "main")
API = "https://api.github.com/repos/" + REPO
INTERVAL_SEC = 3600
HEARTBEAT_MAX_AGE = 600

STATE_PREFIX = "state/billion/"
TRACKED = (
    "omni_swarm_1e8.py",
    "omni_hourly_coupling.py",
    STATE_PREFIX + "MANIFEST.json",
    STATE_PREFIX + "VERSION.json",
    STATE_PREFIX + "HEARTBEAT.json",
    STATE_PREFIX + "COUPLING.json",
    STATE_PREFIX + "OMNI_SYSTEM.json",
    STATE_PREFIX + "kb/GLOBAL_KB.json",
    STATE_PREFIX + "DIRECT_DRIVER.json",
)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def get_token():
    tok = os.environ.get("GITHUB_TOKEN") or ""
    if not tok:
        tok = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    return tok


TOKEN = get_token()


def api(method, path, body=None, retries=4):
    url = path if path.startswith("http") else API + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdr = {
        "Authorization": "Bearer " + TOKEN,
        "Accept": "application/vnd.github+json",
        "User-Agent": "omni-direct-driver/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if data is not None:
        hdr["Content-Type"] = "application/json"
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdr, method=method)
            with urllib.request.urlopen(req, timeout=45) as r:
                raw = r.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code in (409, 422, 423, 429, 500, 502, 503) and i < retries - 1:
                time.sleep(1.5 * (i + 1))
                continue
            raise RuntimeError("API %s %s -> %s: %s" % (method, path[:90], e.code, e.read()[:300]))
        except Exception:
            if i < retries - 1:
                time.sleep(1.5 * (i + 1))
                continue
            raise
    raise RuntimeError("API failed: " + method + " " + path)


def snapshot():
    """返回 (commit_sha, tree_sha, {path: blob_sha})。"""
    ref = api("GET", "/git/ref/heads/" + BRANCH)
    sha = ref["object"]["sha"]
    commit = api("GET", "/git/commits/" + sha)
    tree = api("GET", "/git/trees/" + commit["tree"]["sha"] + "?recursive=1")
    blobs = {t["path"]: t["sha"] for t in tree.get("tree", []) if t.get("type") == "blob"}
    return sha, commit["tree"]["sha"], blobs


def read_blob(blob_sha):
    d = api("GET", "/git/blobs/" + blob_sha)
    return base64.b64decode(d["content"])


def load_state(work, blobs, cycle_from=0, cycle_to=0):
    """把云端权威状态、引擎源码与待归总 wave/fusion 拉到本次工作区。"""
    work = Path(work)
    needed = set(TRACKED)
    for c in range(max(0, cycle_from), max(cycle_from, cycle_to + 1)):
        needed.add(STATE_PREFIX + "waves/wave-%06d.json" % c)
        needed.add(STATE_PREFIX + "fusion/fusion-%06d.json" % c)
    for p in needed:
        if p not in blobs:
            continue
        dst = work / p
        dst.parent.mkdir(parents=True, exist_ok=True)
        b = read_blob(blobs[p])
        if dst.exists() and dst.read_bytes() == b:
            continue
        dst.write_bytes(b)
    return work


def changed_files(work, blobs):
    work = Path(work)
    out = []
    for p in work.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(work).as_posix()
        if rel.startswith(".") or "__pycache__" in rel:
            continue
        raw = p.read_bytes()
        if blobs.get(rel) == sha1_git_blob(raw):
            continue
        out.append((rel, raw))
    return out


def sha1_git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def commit_changes(base_sha, base_tree, changes, message):
    if not changes:
        return None
    entries = []
    for rel, raw in changes:
        b = api("POST", "/git/blobs", {"content": base64.b64encode(raw).decode("ascii"), "encoding": "base64"})
        entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": b["sha"]})
    tree = api("POST", "/git/trees", {"base_tree": base_tree, "tree": entries})
    com = api("POST", "/git/commits", {"message": message, "tree": tree["sha"], "parents": [base_sha]})
    api("PATCH", "/git/refs/heads/" + BRANCH, {"sha": com["sha"], "force": False})
    return com["sha"]


def load_engine(work, name):
    p = Path(work) / name
    spec = importlib.util.spec_from_file_location(name[:-3], str(p))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_age(ts):
    try:
        return (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds()
    except Exception:
        return 1e9


def tmp_root():
    custom = os.environ.get("OMNI_DIRECT_TMP")
    if custom:
        Path(custom).mkdir(parents=True, exist_ok=True)
        return custom
    for cand in ("D:/DiskExpander", "Z:/Outputs"):
        if Path(cand).is_dir():
            return cand
    return tempfile.gettempdir()


def run_round(reason, do_couple, rounds=1):
    """一轮或多轮：真实 cycle + 小时耦合，CAS 提交回 GitHub。"""
    events = []
    for r in range(rounds):
        for attempt in range(5):
            base_sha, base_tree, blobs = snapshot()
            def peek(p, default):
                return json.loads(read_blob(blobs[p]).decode("utf-8")) if p in blobs else default
            prev_cpl = peek(STATE_PREFIX + "COUPLING.json", {})
            cur_hb = peek(STATE_PREFIX + "HEARTBEAT.json", {})
            c_from = int(prev_cpl.get("last_coupled_cycle", -1)) + 1
            c_to = int(cur_hb.get("cycles", 0))
            work = Path(tempfile.mkdtemp(prefix="omni_direct_", dir=tmp_root()))
            try:
                load_state(work, blobs, c_from, c_to)
                os.environ["OMNI_SWARM_STATE"] = str(work / "state/billion")
                os.environ["GITHUB_TOKEN"] = TOKEN
                swarm = load_engine(work, "omni_swarm_1e8.py")
                cpl = load_engine(work, "omni_hourly_coupling.py")
                c1 = swarm.cycle()
                c2 = None
                cp = None
                if do_couple:
                    cp = cpl.run()
                    c2 = swarm.cycle()
                drv_path = work / "state/billion/DIRECT_DRIVER.json"
                drv = json.loads(drv_path.read_text(encoding="utf-8")) if drv_path.exists() else {"history": []}
                drv.update({
                    "status": "alive", "at": utc(), "driver": "direct-github-api-cas",
                    "bypasses": "github-actions-runner-queue", "last_reason": reason,
                    "executions": int(drv.get("executions", 0)) + 1,
                })
                drv.setdefault("history", []).append({
                    "at": utc(), "reason": reason, "cycle": c1["cycle"],
                    "new_info_items": c1["new_info_items"],
                    "coupling_generation": cp["generation"] if cp else None,
                })
                drv["history"] = drv["history"][-60:]
                drv_path.write_text(json.dumps(drv, ensure_ascii=False, indent=2), encoding="utf-8")
                changes = changed_files(work, blobs)
                msg = "omni direct driver: %s cycle=%d%s" % (
                    reason, c1["cycle"], (" coupling=%d" % cp["generation"]) if cp else "")
                try:
                    new_sha = commit_changes(base_sha, base_tree, changes, msg)
                except RuntimeError as e:
                    if ("422" in str(e) or "409" in str(e)) and attempt < 4:
                        continue
                    raise
                ev = {"commit": new_sha, "files": len(changes), "cycle": c1["cycle"],
                      "new_info_items": c1["new_info_items"], "coupling": cp, "cycle_after": c2}
                events.append(ev)
                print("DIRECT_ROUND", json.dumps(ev, ensure_ascii=False)[:700], flush=True)
                break
            finally:
                import shutil
                shutil.rmtree(work, ignore_errors=True)
        else:
            raise RuntimeError("CAS retry exhausted for " + reason)
    return events


def status():
    _, _, blobs = snapshot()
    def get(p, default=None):
        if p not in blobs:
            return default
        return json.loads(read_blob(blobs[p]).decode("utf-8"))
    hb = get(STATE_PREFIX + "HEARTBEAT.json", {})
    cpl = get(STATE_PREFIX + "COUPLING.json", {})
    ver = get(STATE_PREFIX + "VERSION.json", {})
    drv = get(STATE_PREFIX + "DIRECT_DRIVER.json", {})
    out = {
        "heartbeat_age_sec": round(parse_age(hb.get("at", ""))),
        "coupling_age_sec": round(parse_age(cpl.get("at", ""))),
        "couplings": cpl.get("couplings"), "cycles": hb.get("cycles"),
        "version": ver.get("version"), "system_id": cpl.get("current_system_id"),
        "active_simultaneous": cpl.get("active_simultaneous"),
        "replaced_project_count": cpl.get("replaced_project_count"),
        "driver_executions": drv.get("executions", 0),
    }
    print("DIRECT_STATUS", json.dumps(out, ensure_ascii=False), flush=True)
    return out


TRIAD_FILES = ("triad-keepalive-a.yml", "triad-keepalive-b.yml", "triad-keepalive-c.yml")


def ensure_triad(max_age_sec=1800):
    """三角保活权威心跳巡检：任一方超龄无成功 run，立即 dispatch 互拉，杜绝集体排班沉默。"""
    try:
        runs = api("GET", "/actions/runs?per_page=100").get("workflow_runs", [])
        last = {}
        for r in runs:
            wf = (r.get("path") or "").split("/")[-1]
            if wf in TRIAD_FILES and wf not in last and r.get("conclusion") == "success":
                last[wf] = r.get("created_at", "")
        revived = []
        for wf in TRIAD_FILES:
            ts = last.get(wf)
            sec = parse_age(ts) if ts else 10 ** 9
            if sec > max_age_sec:
                api("POST", "/actions/workflows/%s/dispatches" % wf, {"ref": BRANCH})
                revived.append("%s(age=%ss)" % (wf, sec))
        print("TRIAD_CHECK", json.dumps({"last": last, "revived": revived}, ensure_ascii=False), flush=True)
        return revived
    except Exception as e:
        print("TRIAD_CHECK_ERR", type(e).__name__, str(e)[:180], flush=True)
        return []


class _Tee:
    def __init__(self, a, path):
        self.a, self.path = a, path
    def write(self, s):
        try:
            self.a.write(s)
            self.a.flush()
        except Exception:
            pass
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(s)
        except Exception:
            pass
        return len(s)
    def flush(self):
        try:
            self.a.flush()
        except Exception:
            pass


def main():
    logp = os.environ.get("OMNI_DIRECT_LOG", "")
    if not logp and Path("D:/DiskExpander/omni-direct").is_dir():
        logp = "D:/DiskExpander/omni-direct/tick.log"
    if logp:
        sys.stdout = _Tee(sys.stdout, logp)
    ap = argparse.ArgumentParser()
    ap.add_argument("--catchup", type=int, default=0)
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--force-couple", action="store_true")
    ap.add_argument("--triad-only", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.triad_only:
        ensure_triad()
    elif a.status:
        status()
    elif a.catchup > 0:
        run_round("hourly-coupling-backfill", True, rounds=a.catchup)
        status()
    elif a.tick:
        ensure_triad()
        st = status()
        if a.force_couple or st["coupling_age_sec"] >= INTERVAL_SEC:
            run_round("hourly-coupling-direct-tick", True, 1)
        elif st["heartbeat_age_sec"] >= HEARTBEAT_MAX_AGE:
            run_round("heartbeat-direct-tick", False, 1)
        else:
            print("DIRECT_TICK healthy, no action", flush=True)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
