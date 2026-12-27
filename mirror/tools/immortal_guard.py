#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本机永不死自愈守护（Immortal Local Guard）· 静默、白名单、零 WB 触碰。

设计铁律：
  1. 绝不关闭/重启 WorkBuddy 客户端或任何 WorkBuddy-app.exe 进程（老大绝对禁令）；
  2. 只自愈白名单内自有守护与 Z 盘挂载，卡死判定需连续采样确认，避免误杀；
  3. Windows 任务计划每 5 分钟调 --once（OS 级调度，即使本机曾死机重启后自动恢复）；
  4. 每轮写双落点回执，全程不读凭据明文、不调用任何模型。
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.path.expanduser("~"))
NODE = Path("C:/Users/mzy/AI-Hub/cloud-fleet/nodes/ai-24x7-cloud-loop")
TOOLS = NODE / "mirror/tools"
LOCAL_STATE = NODE / "_state"
Z_STATE = Path("Z:/Outputs/2026-12-27/云上1比1电脑与开机对接/state")
RECEIPT_NAME = "IMMORTAL-GUARD-RECEIPT.json"
PY = Path("C:/Python315/python.exe")
PYW = Path("C:/Python315/pythonw.exe")

# 绝对禁碰（含 WB 客户端）
FORBIDDEN_PROC = ("workbuddy", "codebuddy", "wb-app", "wb_token", "wb-account")

# 只自愈这些自有守护（cmdline 匹配）
WHITELIST = [
    {"name": "z_mount_watch", "match": "cloud_mount.py watch",
     "cmd": [str(PYW), r"C:\Users\mzy\Apps\disk-expander\cloud_mount.py", "watch"]},
]

CPU_HUNG_PCT = 95.0
MEM_CRITICAL_PCT = 97.0


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


def write_receipt(rec):
    data = json.dumps(rec, ensure_ascii=False, indent=2).encode("utf-8")
    for d in (LOCAL_STATE, Z_STATE if Path("Z:/").exists() else LOCAL_STATE):
        try:
            d.mkdir(parents=True, exist_ok=True)
            tmp = d / (RECEIPT_NAME + f".tmp.{os.getpid()}")
            tmp.write_bytes(data)
            os.replace(tmp, d / RECEIPT_NAME)
        except Exception:
            pass


def for_proc(p):
    try:
        name = (p.info.get("name") or "").lower()
        cl = " ".join(p.info.get("cmdline") or []).lower()
        return any(k in name or k in cl for k in FORBIDDEN_PROC)
    except Exception:
        return False


def sample_system():
    import psutil
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory().percent
    procs = list(psutil.process_iter(["pid", "name", "cmdline", "cpu_percent"]))
    return cpu, mem, procs


def ensure_whitelist(procs, actions, forbidden_skipped):
    for item in WHITELIST:
        found = []
        for p in procs:
            if for_proc(p):
                forbidden_skipped.append(p.info.get("name"))
                continue
            cl = " ".join(p.info.get("cmdline") or [])
            if item["match"].lower() in cl.lower():
                found.append(p)
        if not found:
            try:
                subprocess.Popen(item["cmd"], creationflags=0x08000000 | 0x00000008,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                actions.append({"restart_daemon": item["name"]})
            except Exception as e:
                actions.append({"restart_daemon_failed": item["name"], "err": str(e)[:120]})


def heal_z_mount(actions):
    try:
        z_ok = Path("Z:/").exists() and len(list(Path("Z:/Outputs").iterdir())) > 0
    except Exception:
        z_ok = False
    if z_ok:
        return True
    script = Path("C:/Users/mzy/Apps/disk-expander/restart_mount.py")
    if script.exists():
        try:
            r = subprocess.run([str(PY), str(script)], capture_output=True, text=True, timeout=180)
            actions.append({"heal_z_mount": r.returncode, "tail": (r.stdout + r.stderr)[-200:]})
        except Exception as e:
            actions.append({"heal_z_mount_error": str(e)[:150]})
    return Path("Z:/").exists()


def run_once():
    started = utc_now()
    actions, forbidden_skipped, warnings = [], [], []
    # 两次采样确认真卡死，避免瞬时 CPU 峰值误判
    cpu1, mem1, _ = sample_system()
    time.sleep(2)
    cpu2, mem2, procs = sample_system()
    if cpu1 > CPU_HUNG_PCT and cpu2 > CPU_HUNG_PCT:
        warnings.append(f"cpu_high:{cpu1:.1f},{cpu2:.1f}")
    if mem1 > MEM_CRITICAL_PCT and mem2 > MEM_CRITICAL_PCT:
        warnings.append(f"mem_critical:{mem1:.1f},{mem2:.1f}")
    ensure_whitelist(procs, actions, forbidden_skipped)
    z_ok = heal_z_mount(actions)
    # 本机自愈状态不写回云端镜像；本机熔断闸门见 cloud_safety_gate.py
    rec = {
        "job_id": "immortal-guard-" + started.strftime("%Y%m%dT%H%M%SZ"),
        "status": "ok",
        "started_utc": started.isoformat(),
        "finished_utc": utc_now().isoformat(),
        "cpu_samples": [round(cpu1, 1), round(cpu2, 1)],
        "mem_samples": [round(mem1, 1), round(mem2, 1)],
        "z_mount_ok": z_ok,
        "warnings": warnings,
        "actions": actions,
        "forbidden_wb_processes_touched": 0,
        "forbidden_skipped_sample": forbidden_skipped[:3],
        "cloud_state_synced_to_local": False,
        "wb_credit_touched": False,
        "paid_model_touched": False,
    }
    write_receipt(rec)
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
    rec = run_once()
    print(json.dumps({"status": rec["status"], "actions": len(rec["actions"]),
                      "z_ok": rec["z_mount_ok"], "wb_touched": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
