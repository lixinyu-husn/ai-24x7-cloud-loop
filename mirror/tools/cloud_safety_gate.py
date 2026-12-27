#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本机熔断闸门：云端镜像异常/卡死状态绝不同步成卡死本机。

判定失败 → boot_reconnect 直接熔断，不还原任何文件、不解密任何凭据。
所有阈值 conservative，宁可拒同步，不让云端异常污染本机。
"""
import hashlib
import json
import re
from pathlib import Path

import mirror_core as mc

MIRROR = mc.MIRROR_ROOT
NODE = mc.NODE

MIN_FILES = 100
MAX_FILES = 5000
BASE_BYTES = 63173203          # 本轮 1:1 基线 63,173,203 B
MAX_TOTAL_BYTES = 3 * BASE_BYTES
MAX_SINGLE_BYTES = 32 * 1024 * 1024
SHA_SAMPLE = 100

# 卡死/异常态禁止入本机（仅运行时状态文件，不误伤 CHANGELOG/SKILL 等文档）
BAD_NAME_RE = re.compile(r"(^|[._/-])(hung|hang|deadlock|failed|crash[-_](dump|report|loop|state))([._/-]|$)", re.I)
BAD_STATE_SUFFIX = {".lock", ".tmp", ".part", ".log", ".json", ".txt"}
# 会令本机变卡死/破坏系统的命令特征（仅对开机入口与 Windows 可执行脚本静态筛）
DANGEROUS_SCRIPT_RE = re.compile(
    r"(taskkill\s+/f|del\s+/f\s*/q|shutdown\s+/[sfr]|format\s+[a-z]:|rmdir\s+/s\s*/q|"
    r"Stop-Process\s+-Force.*WorkBuddy|:loop\s*$)",
    re.I | re.M,
)
SCRIPT_SUFFIX = {".cmd", ".bat", ".ps1", ".vbs", ".sh"}

# 云端健康文件
CLOUD_AUDIT = MIRROR / "CLOUD_AUDIT.json"
HEAL_CHAIN = NODE / "state" / "heal_chain.jsonl"
LOOP_RESULTS = NODE / "results"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def local_health_snapshot():
    """同步前后本机健康采样（只读，不改动任何进程/启动项）。"""
    import os
    out = {}
    try:
        import psutil
        out["process_count"] = len(psutil.pids())
        out["cpu_percent"] = psutil.cpu_percent(interval=0.1)
        out["mem_percent"] = psutil.virtual_memory().percent
    except Exception:
        pass
    try:
        startup = mc.HOME / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup"
        out["startup_count"] = len(list(startup.iterdir())) if startup.exists() else 0
    except Exception:
        pass
    out["z_mounted"] = Path("Z:/").exists()
    return out


def audit():
    checks, blockers = {}, []
    mpath = MIRROR / "MANIFEST.json"
    if not mpath.exists():
        return {"ok": False, "reason": "manifest_missing", "checks": {}, "blockers": ["manifest_missing"]}
    try:
        man = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "reason": "manifest_corrupt", "checks": {}, "blockers": [str(e)[:120]]}
    files = man.get("files", [])
    total = sum(int(x.get("size", 0)) for x in files)
    checks["file_count"] = len(files)
    checks["total_bytes"] = total
    if not (MIN_FILES <= len(files) <= MAX_FILES):
        blockers.append(f"file_count_out_of_range:{len(files)}")
    if total > MAX_TOTAL_BYTES or total < BASE_BYTES // 4:
        blockers.append(f"total_bytes_abnormal:{total}")

    # 1) 精确字节抽样（含首/尾/等距 + 所有启动项与脚本）
    step = max(1, len(files) // SHA_SAMPLE)
    sample = files[::step] + [f for f in files if "Startup" in f.get("rel", "")]
    seen, bad_sha = set(), []
    for it in sample:
        rel = it.get("rel", "")
        if rel in seen:
            continue
        seen.add(rel)
        p = MIRROR / "files" / rel
        if not p.exists() or p.stat().st_size != int(it.get("size", 0)) or _sha(p) != it.get("sha256"):
            bad_sha.append(rel)
    checks["sha_sampled"] = len(seen)
    checks["sha_bad"] = len(bad_sha)
    if bad_sha:
        blockers.append(f"sha_mismatch:{len(bad_sha)}:" + ",".join(bad_sha[:3]))

    # 2) 卡死态/异常态文件不得进入镜像
    bad_names = [x["rel"] for x in files
                 if Path(x["rel"]).suffix.lower() in BAD_STATE_SUFFIX and BAD_NAME_RE.search(Path(x["rel"]).name)]
    checks["hang_state_files"] = len(bad_names)
    if bad_names:
        blockers.append("hang_state_files:" + ",".join(bad_names[:3]))

    # 3) 可执行脚本静态危险特征筛查（防云端异常把本机同步卡死）
    script_files = [x for x in files if Path(x["rel"]).suffix.lower() in SCRIPT_SUFFIX]
    dangerous = []
    for it in script_files[:MAX_FILES]:
        p = MIRROR / "files" / it["rel"]
        if not p.exists() or p.stat().st_size > 512 * 1024:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
            if DANGEROUS_SCRIPT_RE.search(txt):
                dangerous.append(it["rel"])
        except Exception:
            pass
    checks["scripts_scanned"] = len(script_files)
    checks["dangerous_scripts"] = dangerous[:5]
    if dangerous:
        blockers.append("dangerous_script:" + ",".join(dangerous[:3]))

    # 4) 单文件大小
    oversize = [x["rel"] for x in files if int(x.get("size", 0)) > MAX_SINGLE_BYTES]
    if oversize:
        blockers.append("oversize:" + ",".join(oversize[:3]))

    # 5) 云端审计回执
    try:
        audit_d = json.loads(CLOUD_AUDIT.read_text(encoding="utf-8")) if CLOUD_AUDIT.exists() else {}
        ca_status = audit_d.get("audit", {}).get("status")
    except Exception:
        ca_status = "corrupt"
    checks["cloud_audit_status"] = ca_status
    if ca_status not in (None, "ok"):
        blockers.append(f"cloud_audit_not_ok:{ca_status}")

    # 6) 最近 3 轮云端运行不得连续失败
    recent = []
    if LOOP_RESULTS.exists():
        for d in sorted([p for p in LOOP_RESULTS.iterdir() if p.is_dir()], key=lambda p: p.name)[-3:]:
            rp = d / "_receipt.json"
            try:
                recent.append(json.loads(rp.read_text(encoding="utf-8")).get("status"))
            except Exception:
                recent.append("corrupt")
    checks["recent_loop_status"] = recent
    if len(recent) >= 3 and all(s not in (None, "ok", "success") for s in recent[-3:]):
        blockers.append("cloud_continuous_failure")

    # 7) 自愈链：最新自愈记录不得 hung
    if HEAL_CHAIN.exists():
        try:
            lines = [json.loads(x) for x in HEAL_CHAIN.read_text(encoding="utf-8").splitlines() if x.strip()]
            last = lines[-1] if lines else {}
            checks["last_heal_status"] = last.get("status")
            if last.get("status") in ("hung", "timeout", "failed"):
                blockers.append(f"cloud_heal_abnormal:{last.get('status')}")
        except Exception:
            blockers.append("heal_chain_corrupt")

    # 8) 开机启动项零改动：云端镜像不得改写本机 Startup / 计划任务入口
    startup_diff = []
    for it in files:
        rel = it["rel"].replace("\\", "/")
        if "/Startup/" not in rel:
            continue
        dst = mc.rel_to_abs(it["rel"])
        if dst.exists() and _sha(dst) != it.get("sha256"):
            startup_diff.append(it["rel"])
    checks["startup_diff"] = startup_diff[:5]
    if startup_diff:
        blockers.append("startup_modification_rejected:" + ",".join(startup_diff[:3]))

    return {"ok": not blockers, "reason": "ok" if not blockers else ";".join(blockers[:5]),
            "checks": checks, "blockers": blockers}


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
