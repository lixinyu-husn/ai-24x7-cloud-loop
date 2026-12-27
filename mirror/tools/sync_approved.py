#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新会话查验云端成果后，由老大显式调用把云端成果同步回本机。

开机绝不会调用本脚本；只有本脚本带 --confirm（代表已人工查验）才会执行还原。
仍强制经过 cloud_safety_gate 熔断闸门，云端卡死/异常绝不污染本机。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_safety_gate as gate
import boot_reconnect as boot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm", action="store_true",
                    help="已在新会话查验云端成果，确认同步回本机")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    safety = gate.audit()
    cloud = boot.collect_cloud_results()
    preview = {
        "action": "manual_approved_sync",
        "safety_gate_ok": safety["ok"],
        "safety_reason": safety["reason"],
        "cloud_results": cloud,
        "local_health_before": gate.local_health_snapshot(),
    }
    print(json.dumps(preview, ensure_ascii=False))
    if not a.confirm:
        print(json.dumps({"status": "preview_only", "hint": "查验后加 --confirm 执行同步"}, ensure_ascii=False))
        return 0
    if not safety["ok"]:
        print(json.dumps({"status": "circuit_broken", "reason": safety["reason"]}, ensure_ascii=False))
        return 1
    r = boot.run(dry_run=a.dry_run, skip_pull=False, approve_sync=True)
    print(json.dumps({"status": r.get("status"), "file_stats": r.get("file_stats"),
                      "vault_errors": r.get("vault", {}).get("errors"),
                      "local_health_after": r.get("local_health_after")}, ensure_ascii=False))
    return 0 if r.get("status") == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
