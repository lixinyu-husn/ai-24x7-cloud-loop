#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端闭环：拉取云端 v2 运行成果 -> 开机对接还原 -> 全量验收。"""
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc
import boot_reconnect
import verify_system

NODE = mc.NODE
MIRROR = mc.MIRROR_ROOT
MIRROR_URL = "https://ghproxy.net/https://github.com/lixinyu-husn/ai-24x7-cloud-loop.git"


def pull():
    tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
    hdr = "Authorization: Basic " + base64.b64encode(("x-access-token:" + tok).encode()).decode()
    subprocess.run(["git", "-C", str(NODE), "remote", "set-url", "origin", MIRROR_URL], check=True)
    subprocess.run(["git", "-C", str(NODE), "config", "core.autocrlf", "false"], check=True)
    p = subprocess.run([
        "git", "-c", "rebase.autosquash=false", "-c", "core.autocrlf=false",
        "-c", "http.extraheader=" + hdr, "pull", "--rebase", "-X", "theirs",
        "origin", "main"], cwd=str(NODE), capture_output=True, text=True,
        errors="replace", timeout=240)
    return {"rc": p.returncode, "out": (p.stdout + p.stderr).strip()[-600:]}


def main():
    p = pull()
    man = json.loads((MIRROR / "MANIFEST.json").read_text(encoding="utf-8"))
    bad = [x["rel"] for x in man["files"]
           if not (MIRROR / "files" / x["rel"]).exists()
           or mc.sha256_file(MIRROR / "files" / x["rel"]) != x["sha256"]]
    boot = boot_reconnect.run(skip_pull=True)
    vrc = verify_system.main()
    out = {
        "pull": p,
        "mirror_sha256_ok": len(bad) == 0,
        "mirror_sha256_mismatch_count": len(bad),
        "boot_status": boot.get("status"),
        "verify_rc": vrc,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    mc.atomic_write_text(mc.STATE_DIR / "E2E-CLOSED-LOOP-RECEIPT.json",
                         json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if (p["rc"] == 0 and not bad and boot.get("status") == "ok" and vrc == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
