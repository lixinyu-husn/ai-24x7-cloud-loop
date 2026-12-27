#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安装开机成果对接回本机：Startup 静默启动 + 登录计划任务双保险（幂等，不重启任何 WB 进程）。"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc

DELIVERY = mc.DELIVERY
ENTRY = Path("C:/Users/mzy/AI-Hub/cloud-fleet/boot_reconnect_entry.py")
STARTUP = mc.HOME / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
CMD = STARTUP / "Z-Mirror-BootReconnect.cmd"
TASK = "Hub-CloudMirror-BootReconnect"
PYW = "C:\\Python315\\pythonw.exe"


def main():
    shutil.copy2(DELIVERY / "boot_reconnect_entry.py", ENTRY)
    shutil.copy2(DELIVERY / "Z-Mirror-BootReconnect.cmd", CMD)
    # 计划任务：登录时延迟 1 分钟静默执行（与 Startup 双保险，单实例锁保证只跑一次）
    p = subprocess.run([
        "schtasks", "/Create", "/TN", TASK, "/SC", "ONLOGON",
        "/DELAY", "0001:00", "/RL", "LIMITED", "/F",
        "/TR", f'"{PYW}" "{ENTRY}"'
    ], capture_output=True, text=True, errors="replace")
    # 计划任务权限受限时降级到 HKCU Run 键（普通用户可写，开机静默生效）
    run_key_ok = False
    if p.returncode != 0:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run",
                                0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "Z-Mirror-BootReconnect", 0, winreg.REG_SZ,
                                  f'"{PYW}" "{ENTRY}"')
            run_key_ok = True
        except Exception as e:
            run_key_ok = f"ERR:{type(e).__name__}"
    receipt = {
        "status": "ok" if (p.returncode == 0 or run_key_ok is True) else "partial",
        "entry": str(ENTRY),
        "startup_cmd": str(CMD),
        "scheduled_task": TASK,
        "schtasks_rc": p.returncode,
        "schtasks_out": (p.stdout + p.stderr).strip()[-400:],
        "hkcu_run_fallback": run_key_ok,
    }
    mc.atomic_write_text(mc.STATE_DIR / "INSTALL-BOOT-RECONNECT.json",
                         json.dumps(receipt, ensure_ascii=False, indent=2))
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if p.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
