#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本机 → 云端 实时单向同步（Local-to-Cloud Realtime Sync）· v3

老大 2026-12-27 23:19 新规：
  - 本机变化实时同步到云上；云端成果绝不自动同步回本机（需新会话查验后手动确认）。
  - 精确字节 Git Data API 推送，绕开 autocrlf / deploy key / ghproxy 抖动。
  - 只推本机资产，不 pull、不还原、不解密凭据、不调用模型、不碰 WB 进程与积分。
"""
import argparse
import base64
import datetime as dt
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc

NODE = mc.NODE
MIRROR = mc.MIRROR_ROOT
MANIFEST = MIRROR / "MANIFEST.json"
REPO = "lixinyu-husn/ai-24x7-cloud-loop"
API = "https://api.github.com/repos/" + REPO
LOCAL_STATE = NODE / "_state"
RECEIPT = LOCAL_STATE / "LOCAL-TO-CLOUD-SYNC.json"

MAX_FILES = 50
MAX_BYTES = 20 * 1024 * 1024
MAX_SINGLE = 2 * 1024 * 1024


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def api(method, path, payload=None):
    cmd = ["gh", "api", "-X", method, API + "/" + path]
    if payload is not None:
        cmd += ["--input", "-"]
    p = subprocess.run(cmd, input=(json.dumps(payload) if payload is not None else None),
                       capture_output=True, text=True, timeout=90)
    if p.returncode != 0:
        raise RuntimeError(f"{method} {path}: {p.stderr.strip()[:250]}")
    return json.loads(p.stdout)


def scan_changes():
    """找出本机相对 MANIFEST 变化/新增的资产；只读，不改动本机。"""
    man = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {"files": []}
    by_rel = {it["rel"]: it for it in man.get("files", [])}
    changed = []
    for rel, it in by_rel.items():
        if len(changed) >= MAX_FILES:
            break
        src = mc.rel_to_abs(rel)
        if not src.exists() or not src.is_file():
            continue
        try:
            st = src.stat()
            if st.st_size == 0 or st.st_size > MAX_SINGLE:
                continue
            raw = src.read_bytes()
            sh = sha_bytes(raw)
            if sh != it.get("sha256") or st.st_size != it.get("size"):
                changed.append({"rel": rel, "raw": raw, "sha256": sh,
                                "size": st.st_size, "mtime": int(st.st_mtime), "new": False})
        except Exception:
            continue
    # 新增资产（有界扫描，仅文本/配置/脚本）
    try:
        for a in mc.walk_assets(limit=3000, deadline_sec=20):
            rel = a["rel"]
            if rel in by_rel or a["size"] > MAX_SINGLE:
                continue
            try:
                raw = Path(a["abs"]).read_bytes()
                changed.append({"rel": rel, "raw": raw, "sha256": sha_bytes(raw),
                                "size": len(raw), "mtime": a["mtime"], "new": True})
            except Exception:
                continue
            if len(changed) >= MAX_FILES:
                break
    except Exception:
        pass
    total = sum(len(x["raw"]) for x in changed)
    if total > MAX_BYTES:
        changed = changed[:20]
    return man, changed


def run_once():
    started = dt.datetime.now(dt.timezone.utc)
    man, changed = scan_changes()
    if not changed:
        rec = {"status": "no_change", "checked_utc": started.isoformat(),
               "direction": "local->cloud-only", "pull": False, "wb_credit_touched": False}
        LOCAL_STATE.mkdir(parents=True, exist_ok=True)
        RECEIPT.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        return rec

    ref = api("GET", "git/ref/heads/main")
    parent = ref["object"]["sha"]
    base_tree = api("GET", "git/commits/" + parent)["tree"]["sha"]
    entries, blob_cache = [], {}
    by_rel = {it["rel"]: it for it in man.get("files", [])}
    synced = []
    for ch in changed:
        # 精确字节写入本机权威镜像 + 上传 Git blob
        dst = MIRROR / "files" / ch["rel"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        mc.atomic_write(dst, ch["raw"])
        key = base64.b64encode(ch["raw"]).decode("ascii")
        if key not in blob_cache:
            blob_cache[key] = api("POST", "git/blobs", {"content": key, "encoding": "base64"})["sha"]
        entries.append({"path": "mirror/files/" + ch["rel"], "mode": "100644",
                        "type": "blob", "sha": blob_cache[key]})
        if ch["new"]:
            by_rel[ch["rel"]] = {"rel": ch["rel"], "size": ch["size"],
                                 "mtime": ch["mtime"], "sha256": ch["sha256"]}
        else:
            by_rel[ch["rel"]].update({"size": ch["size"], "mtime": ch["mtime"],
                                      "sha256": ch["sha256"]})
        synced.append(ch["rel"])

    man["files"] = sorted(by_rel.values(), key=lambda x: x["rel"])
    man["file_count"] = len(man["files"])
    man["total_bytes"] = sum(x["size"] for x in man["files"])
    man["synced_at"] = started.isoformat()
    man_bytes = json.dumps(man, ensure_ascii=False, indent=2).encode("utf-8")
    mc.atomic_write(MANIFEST, man_bytes)
    entries.append({"path": "mirror/MANIFEST.json", "mode": "100644", "type": "blob",
                    "sha": api("POST", "git/blobs",
                               {"content": base64.b64encode(man_bytes).decode("ascii"),
                                "encoding": "base64"})["sha"]})

    tree = api("POST", "git/trees", {"base_tree": base_tree, "tree": entries})
    commit = api("POST", "git/commits", {
        "message": f"local->cloud sync {len(synced)} files {started.strftime('%Y-%m-%dT%H%M%SZ')}",
        "tree": tree["sha"], "parents": [parent]})
    api("PATCH", "git/refs/heads/main", {"sha": commit["sha"], "force": False})
    rec = {"status": "synced", "checked_utc": started.isoformat(),
           "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
           "direction": "local->cloud-only", "pull": False,
           "synced_count": len(synced), "synced_files": synced[:20],
           "commit": commit["sha"][:10], "wb_credit_touched": False,
           "paid_model_touched": False, "local_restored": 0}
    LOCAL_STATE.mkdir(parents=True, exist_ok=True)
    RECEIPT.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--daemon", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    a = ap.parse_args()
    if a.daemon:
        while True:
            try:
                run_once()
            except Exception:
                pass
            time.sleep(a.interval)
    print(json.dumps(run_once(), ensure_ascii=False))


if __name__ == "__main__":
    main()
