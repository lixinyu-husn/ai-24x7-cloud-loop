#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把升级后的 24x7 loop + 全量镜像推送到 GitHub 并触发一次真实云端 run。"""
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc

NODE = mc.NODE
REMOTE = "https://github.com/lixinyu-husn/ai-24x7-cloud-loop.git"
MIRROR_GBP = "https://ghproxy.net/https://github.com/lixinyu-husn/ai-24x7-cloud-loop.git"
REPO = "lixinyu-husn/ai-24x7-cloud-loop"


def auth_header():
    tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
    return "Authorization: Basic " + base64.b64encode(("x-access-token:" + tok).encode()).decode()


def git(*args, timeout=300):
    hdr = auth_header()
    cmd = ["git", "-c", "rebase.autosquash=false", "-c", "http.extraheader=" + hdr, *args]
    p = subprocess.run(cmd, cwd=str(NODE), capture_output=True, text=True,
                       errors="replace", timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} rc={p.returncode}: {(p.stdout + p.stderr)[-600:]}")
    return (p.stdout + p.stderr).strip()


def main():
    # 始终走 ghproxy 镜像 + 内存 token（直连 github.com 会与本机 deploy key 冲突）
    subprocess.run(["git", "remote", "set-url", "origin", MIRROR_GBP], cwd=str(NODE),
                   capture_output=True, timeout=20)
    out = {"start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    out["status_initial"] = git("status", "--short")[:1200]
    git("add", "-A")
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(NODE), capture_output=True)
    if diff.returncode != 0:
        git("commit", "-m", "24x7 v2 + 1:1 cloud mirror + encrypted vault + boot reconnect")
    # 云端可能有新提交，先无损 rebase 再推
    heads = git("ls-remote", "--heads", "origin", "main", timeout=60)
    if "refs/heads/main" in heads:
        out["pull"] = git("pull", "--rebase", "-X", "theirs", "origin", "main", timeout=300)[-600:]
    out["push"] = git("push", "-u", "origin", "main", timeout=480)[-800:]
    out["remote_head"] = git("ls-remote", "--heads", "origin", "main", timeout=60)[-200:]
    # 触发一次真实云端 run
    tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
    import urllib.request
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/always-on-c.yml/dispatches",
        data=json.dumps({"ref": "main", "inputs": {"reason": "v2-mirror-upgrade-verify"}}).encode(),
        headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "User-Agent": "ai-24x7-mirror"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            out["dispatch_http"] = r.status
    except Exception as e:
        out["dispatch_http"] = f"ERR:{type(e).__name__}:{str(e)[:200]}"
    out["finish"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    mc.atomic_write_text(mc.STATE_DIR / "PUSH-MIRROR-RECEIPT.json",
                         json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
