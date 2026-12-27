#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自愈镜像字节级 1:1（根治 core.autocrlf 换行转换）→ 推送 → 触发云端 run。"""
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc

NODE = mc.NODE
MIRROR = mc.MIRROR_ROOT
MIRROR_URL = "https://ghproxy.net/https://github.com/lixinyu-husn/ai-24x7-cloud-loop.git"
REPO = "lixinyu-husn/ai-24x7-cloud-loop"


def git(*args, timeout=300, check=True):
    tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
    hdr = "Authorization: Basic " + base64.b64encode(("x-access-token:" + tok).encode()).decode()
    cmd = ["git", "-c", "rebase.autosquash=false", "-c", "core.autocrlf=false",
           "-c", "http.extraheader=" + hdr, *args]
    p = subprocess.run(cmd, cwd=str(NODE), capture_output=True, text=True,
                       errors="replace", timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} rc={p.returncode}: {(p.stdout+p.stderr)[-400:]}")
    return (p.stdout + p.stderr).strip()


def main():
    out = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    # 1) 字节级 1:1：禁止 git 换行转换
    subprocess.run(["git", "-C", str(NODE), "config", "core.autocrlf", "false"], check=True)
    mc.atomic_write_text(NODE / ".gitattributes",
                         "* -text -diff\n*.ps1 binary\n*.cmd binary\n*.bat binary\n*.vbs binary\n*.sh -text\n")

    # 2) 自愈 mirror/files 中与 MANIFEST 哈希不符的文件（从本机原文件按 manifest 校验重写）
    man = json.loads((MIRROR / "MANIFEST.json").read_text(encoding="utf-8"))
    healed = unrecoverable = ok = 0
    for item in man["files"]:
        rel, sha = item["rel"], item["sha256"]
        src = MIRROR / "files" / rel
        if src.exists() and mc.sha256_file(src) == sha:
            ok += 1
            continue
        dst = mc.rel_to_abs(rel)
        if dst.exists() and mc.sha256_file(dst) == sha:
            mc.atomic_write(src, dst.read_bytes())
            assert mc.sha256_file(src) == sha
            healed += 1
        else:
            unrecoverable += 1
    out["mirror_files"] = {"ok": ok, "healed": healed, "unrecoverable": unrecoverable,
                           "total": len(man["files"])}
    print(json.dumps(out["mirror_files"], ensure_ascii=False), flush=True)

    # 3) 提交
    git("add", "-A")
    if subprocess.run(["git", "-C", str(NODE), "diff", "--cached", "--quiet"]).returncode != 0:
        out["commit"] = git("commit", "-m", "fix mirror byte-for-byte 1:1 (autocrlf=false) + gitattributes")[-300:]
    else:
        out["commit"] = "nothing_to_commit"

    # 4) 推送（远端可能已在上一轮超时中接受，用 HEAD 比对判定成功）
    local_head = git("rev-parse", "HEAD")
    subprocess.run(["git", "-C", str(NODE), "remote", "set-url", "origin", MIRROR_URL], check=True)
    try:
        git("push", "-u", "origin", "main", timeout=600)
    except Exception as e:
        out["push_warn"] = str(e)[-200:]
    for _ in range(8):
        try:
            remote = git("ls-remote", "--heads", "origin", "main", timeout=45)
            if local_head in remote:
                out["push_verified"] = True
                break
        except Exception:
            pass
        time.sleep(4)
    out["local_head"] = local_head
    out["push_verified"] = out.get("push_verified", False)
    print(json.dumps({"push_verified": out["push_verified"], "head": local_head[:10]}, ensure_ascii=False), flush=True)

    # 5) 触发真实云端 run
    tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/always-on-heal.yml/dispatches",
        data=json.dumps({"ref": "main", "inputs": {"reason": "v3-immortal-heal-verify"}}).encode(),
        headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "User-Agent": "ai-24x7-heal"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            out["dispatch_http"] = r.status
    except Exception as e:
        out["dispatch_http"] = f"ERR:{type(e).__name__}:{str(e)[:160]}"
    out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    mc.atomic_write_text(mc.STATE_DIR / "HEAL-AND-PUSH-RECEIPT.json",
                         json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({"dispatch_http": out["dispatch_http"]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
