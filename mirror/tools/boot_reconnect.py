#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开机成果对接回本机（Boot Reconnect）· 云上 1:1 电脑还原器。

开机自动执行：
  1. git pull 云端 24x7 镜像仓库（内存 token，不落盘；断网自动用本机权威镜像兜底）
  2. 校验 MANIFEST.json 中每个文件的 SHA256
  3. 增量还原 mirror/files/* 到本机原始路径（先备份、不覆盖本机更新的文件）
  4. 用本机密钥解密 vault/vault.enc，还原账号密码 / 代理 / 大模型密钥到原路径（明文从不上云）
  5. 汇总所有云端任务回执 + Z 盘成果，写 BOOT-RECONNECT-RECEIPT.json 与报告

可重复执行、幂等、单实例锁、静默无窗口。
"""
import argparse
import base64
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc

NODE = mc.NODE
MIRROR = mc.MIRROR_ROOT
DELIVERY = mc.DELIVERY
STATE = mc.STATE_DIR
LOCK = mc.LOCAL_STATE / ".boot_reconnect.lock"
RECEIPT = STATE / "BOOT-RECONNECT-RECEIPT.json"
REPORT = STATE / "BOOT-RECONNECT-REPORT.md"
SENSITIVE_ENV = mc.HOME / ".dsh" / ".mirror_restored_env.json"


def git_pull_cloud(timeout=75):
    """从云端拉取最新镜像；失败时返回离线兜底状态，绝不抛异常中断开机。"""
    if not (NODE / ".git").exists():
        return {"ok": False, "reason": "no_git_worktree"}
    try:
        tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
        hdr = "Authorization: Basic " + base64.b64encode(("x-access-token:" + tok).encode()).decode()
        subprocess.run(["git", "remote", "set-url", "origin",
                        "https://github.com/lixinyu-husn/ai-24x7-cloud-loop.git"],
                       cwd=str(NODE), capture_output=True, timeout=15)
        cmd = ["git", "-c", "rebase.autosquash=false",
               "-c", "http.extraheader=" + hdr,
               "pull", "--rebase", "-X", "theirs", "origin", "main"]
        p = subprocess.run(cmd, cwd=str(NODE), capture_output=True, text=True,
                           errors="replace", timeout=timeout)
        if p.returncode != 0:
            for marker in ("rebase-merge", "rebase-apply"):
                if (NODE / ".git" / marker).exists():
                    subprocess.run(["git", "-c", "rebase.autosquash=false", "rebase", "--abort"],
                                   cwd=str(NODE), capture_output=True, timeout=15)
                    break
            return {"ok": False, "reason": (p.stdout + p.stderr)[-300:]}
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "reason": f"{type(e).__name__}: {str(e)[:200]}"}


def restore_file(src: Path, dst: Path, expected_sha: str, dry_run=False):
    """按内容哈希增量还原，绝不覆盖本机更新的文件；写前备份。"""
    if not src.exists():
        return "missing_src"
    actual = mc.sha256_file(src)
    if expected_sha and actual != expected_sha:
        return "hash_mismatch"
    if dst.exists():
        dst_hash = mc.sha256_file(dst)
        if dst_hash == actual:
            return "same"
        # 本机比云端更新 → 保留本机（防止回退丢数据）
        if dst.stat().st_mtime > src.stat().st_mtime + 2:
            return "newer_local_kept"
        mc.backup_existing(dst)
    if dry_run:
        return "would_restore"
    try:
        mc.atomic_write(dst, src.read_bytes())
        return "restored"
    except Exception as e:
        return f"error:{type(e).__name__}:{str(e)[:80]}"


def restore_vault(vault_path: Path, dry_run=False):
    """解密还原凭据保险库；明文仅在本机内存与原始路径短暂出现，绝不写日志。"""
    import cryptography.fernet
    if not vault_path.exists():
        return {"ok": False, "reason": "vault_missing", "restored": 0, "skipped": 0, "errors": 0}
    try:
        vault = mc.Vault()
        obj = json.loads(vault_path.read_text(encoding="utf-8"))
        entries = obj.get("entries", [])
        restored = skipped = errors = 0
        for e in entries:
            rel = e["rel"]
            dst = mc.rel_to_abs(rel)
            try:
                plain = vault.dec(e["ciphertext"])
            except Exception:
                errors += 1
                continue
            if mc.sha256_bytes(plain) != e.get("sha256"):
                errors += 1
                continue
            if dst.exists() and mc.sha256_file(dst) == e.get("sha256"):
                skipped += 1
                continue
            if dry_run:
                restored += 1
                continue
            if dst.exists():
                mc.backup_existing(dst)
            mc.atomic_write(dst, plain)
            restored += 1
        # 敏感环境变量（仅还原到本机隐藏文件，不污染全局系统环境）
        enc_env = obj.get("env_ciphertext")
        if enc_env and not dry_run:
            try:
                env_plain = vault.dec(enc_env)
                mc.atomic_write(SENSITIVE_ENV, env_plain)
            except Exception:
                errors += 1
        return {"ok": errors == 0, "entries": len(entries),
                "restored": restored, "skipped": skipped, "errors": errors}
    except Exception as e:
        return {"ok": False, "reason": f"{type(e).__name__}: {str(e)[:160]}",
                "restored": 0, "skipped": 0, "errors": 1}


def collect_cloud_results():
    """统计本机权威成果镜像（cloud-results）+ 24x7 运行回执。"""
    cr = mc.HOME / "AI-Hub" / "cloud-results"
    receipts, results = [], []
    if cr.exists():
        for p in cr.rglob("_receipt.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                receipts.append({"path": str(p), "status": d.get("status"),
                                 "job_id": d.get("job_id")})
            except Exception:
                continue
        results = [str(p) for p in cr.rglob("RESULT.md")]
    loop_results = []
    rdir = NODE / "results"
    if rdir.exists():
        loop_results = sorted(p.name for p in rdir.iterdir() if p.is_dir())
    return {"cloud_receipt_count": len(receipts),
            "cloud_result_docs": len(results),
            "loop_24x7_runs": len(loop_results),
            "loop_24x7_latest": loop_results[-1] if loop_results else None,
            "failed_receipts": [r for r in receipts if r.get("status") not in (None, "ok", "success")][-20:]}


def run(dry_run=False, skip_pull=False, approve_sync=False):
    STATE.mkdir(parents=True, exist_ok=True)
    # OS 级单实例锁（不删锁文件，safe-delete shim 兼容）
    import msvcrt
    fh = open(LOCK, "a+b")
    try:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        return {"status": "already_running"}

    try:
        started = dt.datetime.now(dt.timezone.utc)
        import cloud_safety_gate as gate
        local_before = gate.local_health_snapshot() if hasattr(gate, "local_health_snapshot") else {}
        pull = {"ok": True, "reason": "skip_pull"} if skip_pull else git_pull_cloud()
        # 老大 2026-12-27 23:19 新规：开机绝不把云端成果直接同步回本机；
        # 必须由老大新开会话查验成果后显式调用 sync_approved.py（approve_sync=True）
        if not approve_sync:
            safety = gate.audit()
            cloud = collect_cloud_results()
            chk = {
                "status": "boot_check_only",
                "job_id": "boot-check-" + started.strftime("%Y%m%dT%H%M%SZ"),
                "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "pull": pull,
                "safety_gate": safety,
                "local_health": local_before,
                "cloud_results": cloud,
                "restored_files": 0,
                "vault_restored": 0,
                "approval_required": "新开会话查验云端成果后运行 sync_approved.py 方可同步回本机",
            }
            mc.atomic_write(RECEIPT, json.dumps(chk, ensure_ascii=False, indent=2).encode("utf-8"))
            mc.atomic_write(REPORT, ("# 开机自检 · 未同步云端成果\n\n"
                                     f"- 时间 UTC：`{chk['finished_utc']}`\n"
                                     f"- 云端安全审计：`{'ok' if safety['ok'] else 'BLOCKED: ' + safety['reason']}`\n"
                                     f"- 云端待查验成果：云池回执 {cloud['cloud_receipt_count']} / 成果文档 {cloud['cloud_result_docs']} / 24x7 运行 {cloud['loop_24x7_runs']} 轮\n"
                                     "- **本机 0 文件还原、0 凭据解密、0 启动项改动**\n"
                                     "- 同步需老大新开会话查验后显式执行 `sync_approved.py`\n").encode("utf-8"))
            print(json.dumps({"status": "boot_check_only", "restored_files": 0,
                              "gate_ok": safety["ok"]}, ensure_ascii=False))
            return chk
        # 熔断闸门：云端异常/卡死态绝不同步到本机
        safety = gate.audit()
        if not safety["ok"]:
            br = {"status": "circuit_broken", "reason": safety["reason"],
                  "job_id": "boot-breaker-" + started.strftime("%Y%m%dT%H%M%SZ"),
                  "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                  "pull": pull, "safety_gate": safety, "local_health_before": local_before,
                  "restored_files": 0, "vault_restored": 0}
            mc.atomic_write(RECEIPT, json.dumps(br, ensure_ascii=False, indent=2).encode("utf-8"))
            mc.atomic_write(mc.LOCAL_STATE / "CIRCUIT-BREAKER.json",
                            json.dumps(br, ensure_ascii=False, indent=2).encode("utf-8"))
            mc.atomic_write(REPORT, ("# 开机成果对接 · 熔断保护已触发\n\n"
                                     f"- 时间 UTC：`{br['finished_utc']}`\n"
                                     f"- 熔断原因：`{safety['reason']}`\n"
                                     "- 动作：**未还原任何云端文件、未解密凭据、本机状态保持原样**，"
                                     "云端异常未传染本机。\n").encode("utf-8"))
            print(json.dumps(br, ensure_ascii=False))
            return br
        manifest_path = MIRROR / "MANIFEST.json"
        if not manifest_path.exists():
            return {"status": "no_manifest", "pull": pull}
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest.get("files", [])
        stats = {"same": 0, "restored": 0, "missing_src": 0, "hash_mismatch": 0,
                 "newer_local_kept": 0, "would_restore": 0, "error": 0}
        for item in files:
            rel, sha = item["rel"], item.get("sha256")
            src = MIRROR / "files" / rel
            dst = mc.rel_to_abs(rel)
            res = restore_file(src, dst, sha, dry_run=dry_run)
            key = res.split(":")[0]
            stats[key] = stats.get(key, 0) + 1
        vault = restore_vault(MIRROR / "vault" / "vault.enc", dry_run=dry_run)
        cloud = collect_cloud_results()
        receipt = {
            "status": "ok",
            "job_id": "boot-reconnect-" + started.strftime("%Y%m%dT%H%M%SZ"),
            "started_utc": started.isoformat(),
            "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "dry_run": dry_run,
            "pull": pull,
            "safety_gate": safety,
            "local_health_before": local_before,
            "local_health_after": gate.local_health_snapshot() if hasattr(gate, "local_health_snapshot") else {},
            "manifest_generated_at": manifest.get("generated_at"),
            "file_count": len(files),
            "file_stats": stats,
            "vault": vault,
            "cloud_results": cloud,
            "index_count": manifest.get("full_index_count", 0),
        }
        mc.atomic_write(RECEIPT, json.dumps(receipt, ensure_ascii=False, indent=2).encode("utf-8"))
        lines = [
            "# 开机成果对接回本机 · 对账报告",
            "",
            f"- 时间（UTC）：`{receipt['finished_utc']}` | 模式：{'演练' if dry_run else '真实还原'}",
            f"- 云端拉取：`{'成功' if pull.get('ok') else '离线兜底'}`"
            + (f"（{pull['reason'][:120]}）" if not pull.get("ok") else ""),
            f"- 镜像文件 {len(files)} 个：还原 {stats.get('restored', 0)} / 一致 {stats.get('same', 0)} / "
            f"保留本机较新 {stats.get('newer_local_kept', 0)} / 异常 {stats.get('error', 0)}",
            f"- 加密凭据保险库：{vault['entries']} 项，还原 {vault['restored']} / 一致 {vault['skipped']} / 错误 {vault['errors']}",
            f"- 全量文件索引：{receipt['index_count']} 条（任务与成果一个不漏）",
            f"- 云池回执 {cloud['cloud_receipt_count']} 份 / 成果文档 {cloud['cloud_result_docs']} 份 / 24x7 运行 {cloud['loop_24x7_runs']} 轮",
            f"- 24x7 最新轮次：`{cloud['loop_24x7_latest']}`",
            "",
            "凭据明文只在本机还原，云端仅存 Fernet 密文；完整明细见 `BOOT-RECONNECT-RECEIPT.json`。",
        ]
        mc.atomic_write(REPORT, ("\n".join(lines) + "\n").encode("utf-8"))
        print(json.dumps(receipt, ensure_ascii=False))
        return receipt
    finally:
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except Exception:
            pass
        fh.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-pull", action="store_true")
    ap.add_argument("--approve-sync", action="store_true",
                    help="仅在新会话查验云端成果后由老大显式调用")
    a = ap.parse_args()
    run(dry_run=a.dry_run, skip_pull=a.skip_pull, approve_sync=a.approve_sync)
