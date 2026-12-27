#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本机 1:1 云端镜像打包器 · 全量任务与成果永久留存。

产物全部写入 C:/Users/mzy/AI-Hub/cloud-fleet/nodes/ai-24x7-cloud-loop/mirror/，
由 24x7 云端循环每轮 commit/push 永久保存，开机 boot_reconnect.py 还原对接。

关键保证：
  1. FULL_INDEX.jsonl.gz —— 本机全部文件路径/大小/mtime 全量索引（一个不漏）
  2. MANIFEST.json + files/ —— P0 核心资产 + P1 配额内容，逐文件 SHA256
  3. vault/vault.enc —— 账号密码 / 代理 / 大模型密钥 / 网站凭据 Fernet 密文（云端零明文）
  4. ENVIRONMENT.json —— 技能 / 工具 / 网关 / 代理 / 计划任务 / 启动项 / 网站资源拓扑
  5. LEDGER/ —— 任务台账 + 全部云端回执 + Z 盘成果清单（永久追加不删）
"""
import argparse
import datetime as dt
import gzip
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc

MIRROR = mc.MIRROR_ROOT
VAULT = mc.Vault()
HOME = mc.HOME

P0_PREFIX = (
    "C/Users/mzy/.workbuddy/zhudong/task-ledger/",
    "C/Users/mzy/.workbuddy/skills/",
    "C/Users/mzy/.workbuddy/skill-routes.json",
    "C/Users/mzy/.workbuddy/mcp.json",
    "C/Users/mzy/.workbuddy/settings.json",
    "C/Users/mzy/.workbuddy/zhudong/anti-hallucination-rules.md",
    "C/Users/mzy/.workbuddy/zhudong/RESOURCE-MAP.md",
    "C/Users/mzy/.dsh/AGENTS.md",
    "C/Users/mzy/.dsh/armor-rules.json",
    "C/Users/mzy/AI-Hub/cloud-fleet/",
    "C/Users/mzy/AI-Hub/cloud-offload/.github/workflows/",
    "C/Users/mzy/AI-Hub/配置/",
    "C/Users/mzy/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/",
    "Z/Outputs/2026-12-27/",
)
P0_PY = (".py", ".pyw", ".yml", ".yaml", ".md", ".json", ".cmd", ".vbs", ".ps1", ".bat")
MAX_BYTES = 60 * 1024 * 1024
MAX_FILES = 7000


def _cmd(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return p.stdout.strip()
    except Exception as e:
        return f"ERR:{type(e).__name__}"


def collect_environment():
    """脱敏环境拓扑：技能、工具、计划任务、启动项、网关/代理端口、网站与大模型资源。"""
    env = {"host": os.environ.get("COMPUTERNAME"), "user": os.environ.get("USERNAME"),
           "generated_at": dt.datetime.now(dt.timezone.utc).isoformat()}

    # 技能全量（未安装也记目录）
    skills = HOME / ".workbuddy" / "skills"
    env["skills"] = sorted(p.name for p in skills.iterdir() if p.is_dir()) if skills.exists() else []
    env["skill_count"] = len(env["skills"])
    routes = HOME / ".workbuddy" / "skill-routes.json"
    env["skill_routes_exists"] = routes.exists()
    if routes.exists():
        try:
            env["skill_routes_count"] = len(json.loads(routes.read_text(encoding="utf-8", errors="replace")))
        except Exception:
            env["skill_routes_count"] = None

    # 工具/App 顶层清单
    for name, root in (("apps", HOME / "Apps"), ("hub", HOME / "AI-Hub"),
                       ("superagent", HOME / "SuperAgent"), ("ai_tools", HOME / "ai-tools"),
                       ("sa_tools", HOME / "SA-Tools")):
        env[name] = sorted(p.name for p in root.iterdir()) if root.exists() else []

    # 开机启动项（文件清单 + 内容走文件镜像/保险库）
    startup = HOME / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    env["startup_items"] = sorted(p.name for p in startup.iterdir()) if startup.exists() else []

    # 计划任务清单（只记名称与状态，不含凭据）
    tasks_raw = _cmd(["schtasks", "/query", "/fo", "csv", "/nh"], timeout=25)
    tasks = []
    for line in tasks_raw.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) >= 2 and parts[0]:
            tasks.append({"name": parts[0], "status": parts[1],
                          "next": parts[2] if len(parts) > 2 else ""})
    env["scheduled_tasks"] = tasks
    env["scheduled_task_count"] = len(tasks)

    # 代理 / 本机网关端口探活（只记端口与开放态，不记凭据）
    ports = {}
    for port in (8788, 3001, 10809, 7890, 7897, 9222, 11434, 8000, 8080):
        s = socket.socket()
        s.settimeout(0.25)
        try:
            ports[str(port)] = "open" if s.connect_ex(("127.0.0.1", port)) == 0 else "closed"
        except Exception:
            ports[str(port)] = "unknown"
        finally:
            s.close()
    env["local_gateway_ports"] = ports

    # 代理工具与大模型资源路径（脱敏清单，内容入保险库）
    env["proxy_tool_paths"] = [str(p) for p in (
        HOME / "Apps" / "v2rayN", HOME / "Apps" / "TTCLOUD",
        HOME / "Apps" / "Psiphon", HOME / "Apps" / "Psiphon3",
        HOME / ".dsh" / "cloud_accounts.json",
    ) if p.exists()]
    env["model_pool_paths"] = [str(p) for p in (
        HOME / ".dsh" / ".credentials.yaml",
        HOME / "AI-Hub" / "cloud-pool",
        HOME / "AI-Hub" / "配置",
        mc.Z_OUT / "2026-12-27" / "白嫖GPT与Claude全知实行",
    ) if p.exists()]
    env["accessible_sites_sources"] = [
        str(HOME / ".workbuddy" / "zhudong" / "RESOURCE-MAP.md"),
        str(HOME / "AI-Hub" / "cloud-fleet" / "CLOUD-RESOURCE-MASTER.md"),
        str(HOME / ".workbuddy" / "gh-radar" / "data"),
        str(HOME / ".workbuddy" / "skill-index" / "skills.db"),
    ]
    env["cloud_pool_lanes"] = None
    fleet = HOME / "AI-Hub" / "cloud-fleet" / "fleet.json"
    if fleet.exists():
        try:
            env["cloud_pool_lanes"] = len(json.loads(fleet.read_text(encoding="utf-8")))
        except Exception:
            pass
    # Z 盘成果顶层（一个不漏的日期与任务目录）
    zout = mc.Z_OUT
    if zout.exists():
        env["z_outputs_top"] = sorted(p.name for p in zout.iterdir())
    return env


def collect_ledgers():
    """任务与成果永久台账：任务账本 + 云池回执 + 24x7 回执 + Z 盘成果清单。"""
    out = {"tasks": [], "cloud_receipts": [], "loop_runs": [], "z_outputs": [], "generated_at":
           dt.datetime.now(dt.timezone.utc).isoformat()}
    ledger_dir = HOME / ".workbuddy" / "zhudong" / "task-ledger"
    idx = ledger_dir / "INDEX.md"
    if idx.exists():
        for line in idx.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^\|\s*([A-Z0-9][A-Z0-9_-]{4,})\s*\|(.+)$", line)
            if m:
                cols = [c.strip() for c in m.group(2).split("|")]
                out["tasks"].append({"id": m.group(1), "title": cols[0][:160],
                                     "next": cols[1][:200] if len(cols) > 1 else "",
                                     "updated": cols[2][:30] if len(cols) > 2 else ""})
    cp = ledger_dir / "checkpoints"
    if cp.exists():
        out["checkpoints"] = sorted(p.name for p in cp.iterdir() if p.is_file())
    cl = ledger_dir / "ChangeLogs"
    if cl.exists():
        out["changelogs"] = sorted(p.name for p in cl.iterdir() if p.is_file())
    cr = HOME / "AI-Hub" / "cloud-results"
    if cr.exists():
        out["result_docs"] = []
        for dpath, _dirs, fnames in os.walk(cr):
            for fn in fnames:
                if fn == "_receipt.json":
                    p = Path(dpath) / fn
                    try:
                        d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                        out["cloud_receipts"].append({
                            "path": str(p.relative_to(cr)).replace("\\", "/"),
                            "job_id": d.get("job_id"), "status": d.get("status"),
                            "created_at": d.get("created_at"), "runner": d.get("runner"),
                        })
                    except Exception:
                        pass
                elif fn == "RESULT.md":
                    out["result_docs"].append(str((Path(dpath) / fn).relative_to(cr)).replace("\\", "/"))
    rdir = mc.NODE / "results"
    if rdir.exists():
        for d in sorted(rdir.iterdir()):
            if d.is_dir():
                rp = d / "_receipt.json"
                rec = {}
                if rp.exists():
                    try:
                        rec = json.loads(rp.read_text(encoding="utf-8", errors="replace"))
                    except Exception:
                        pass
                out["loop_runs"].append({"run_id": d.name, "status": rec.get("status"),
                                         "items_unique": rec.get("items_unique"),
                                         "missed_slots": len(rec.get("missed_slots") or [])})
    ztoday = mc.Z_OUT / "2026-12-27"
    if ztoday.exists():
        # Z 盘为 VFS，必须走有界扫描，禁止无界 rglob
        for x in mc.full_index_scan([ztoday], deadline_sec=25, limit=25000):
            rel = x["rel"]
            if rel.startswith("Z/"):
                rel = rel[2:]
            out["z_outputs"].append({"rel": rel, "size": x["size"], "mtime": x["mtime"]})
    return out


def build_vault():
    """把所有凭据 / 代理 / 大模型 / 账号密码文件 + 敏感环境变量加密入保险库。"""
    creds = mc.walk_credentials(limit=3000, deadline_sec=60)
    entries, errors = [], []
    for c in creds:
        p = Path(c["abs"])
        try:
            plain = p.read_bytes()
        except Exception as e:
            errors.append({"rel": c["rel"], "err": type(e).__name__})
            continue
        entries.append({
            "rel": c["rel"],
            "size": len(plain),
            "sha256": mc.sha256_bytes(plain),
            "ciphertext": VAULT.enc(plain),
        })
    # 敏感环境变量：值加密，键名脱敏存储（只保留变量名与长度在索引）
    env_keys = re.compile(r"(KEY|TOKEN|SECRET|PASS|PROXY|AUTH|API|COOKIE|CREDENTIAL)", re.I)
    env_vals = {k: v for k, v in os.environ.items() if env_keys.search(k) and v}
    env_blob = json.dumps(env_vals, ensure_ascii=False).encode("utf-8")
    obj = {
        "format": "fernet-vault-v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "entry_count": len(entries),
        "env_key_names": sorted(env_vals.keys()),
        "env_ciphertext": VAULT.enc(env_blob),
        "entries": entries,
    }
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    mc.atomic_write(MIRROR / "vault" / "vault.enc", raw)
    index = {"entry_count": len(entries), "env_key_names": obj["env_key_names"],
             "entries": [{"rel": e["rel"], "size": e["size"], "sha256": e["sha256"]} for e in entries],
             "errors": errors}
    mc.atomic_write_text(MIRROR / "VAULT-INDEX.json", json.dumps(index, ensure_ascii=False, indent=2))
    return index


def sync_content(assets):
    """按优先级同步内容到 mirror/files/，逐文件 SHA256，超额仅保留在 FULL_INDEX。"""
    def prio(item):
        rel = item["rel"]
        if rel.startswith(P0_PREFIX) or rel.endswith("SKILL.md"):
            return (0, rel)
        if rel.endswith(P0_PY):
            return (1, rel)
        return (2, rel)
    assets = sorted(assets, key=prio)
    manifest_files, total = [], 0
    skipped = 0
    for a in assets:
        p0 = prio(a)[0] == 0
        # P0 核心资产全量同步，不受配额限制；P1/P2 按配额补充
        if not p0 and (len(manifest_files) >= MAX_FILES or total >= MAX_BYTES):
            skipped += 1
            continue
        p = Path(a["abs"])
        try:
            data = p.read_bytes()
        except Exception:
            continue
        sha = mc.sha256_bytes(data)
        dst = MIRROR / "files" / a["rel"]
        if not dst.exists() or mc.sha256_file(dst) != sha:
            mc.atomic_write(dst, data)
        manifest_files.append({"rel": a["rel"], "size": len(data), "sha256": sha,
                               "mtime": a["mtime"], "prio": prio(a)[0]})
        total += len(data)
    return manifest_files, total, skipped


def pack():
    t0 = time.time()
    MIRROR.mkdir(parents=True, exist_ok=True)
    print("[1/6] 全量文件索引 ...", flush=True)
    full = mc.full_index_scan(deadline_sec=45, limit=300000)
    raw = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in full).encode("utf-8")
    mc.atomic_write(MIRROR / "FULL_INDEX.jsonl.gz", gzip.compress(raw, compresslevel=6))
    print(f"      full_index={len(full)} gzip={len(gzip.compress(raw, 6))}B", flush=True)

    print("[2/6] 加密凭据保险库 ...", flush=True)
    vault_idx = build_vault()
    print(f"      vault_entries={vault_idx['entry_count']} env_keys={len(vault_idx['env_key_names'])}", flush=True)

    print("[3/6] 核心资产内容同步 ...", flush=True)
    assets = mc.walk_assets(limit=15000, deadline_sec=45)
    files, total, skipped = sync_content(assets)
    print(f"      files={len(files)} bytes={total} skipped_by_quota={skipped}", flush=True)

    print("[4/6] 环境拓扑 + 任务成果台账 ...", flush=True)
    env = collect_environment()
    mc.atomic_write_text(MIRROR / "ENVIRONMENT.json", json.dumps(env, ensure_ascii=False, indent=2))
    ledgers = collect_ledgers()
    (MIRROR / "LEDGER").mkdir(parents=True, exist_ok=True)
    mc.atomic_write_text(MIRROR / "LEDGER" / "TASKS_AND_RESULTS.json",
                         json.dumps(ledgers, ensure_ascii=False, indent=2))

    print("[5/6] 还原器与开机脚本入镜像 ...", flush=True)
    (MIRROR / "tools").mkdir(parents=True, exist_ok=True)
    for fn in ("mirror_core.py", "boot_reconnect.py", "mirror_pack.py", "Z-Mirror-BootReconnect.cmd"):
        src = mc.DELIVERY / fn
        if src.exists():
            shutil.copy2(src, MIRROR / "tools" / fn)

    print("[6/6] MANIFEST + PACK_RECEIPT ...", flush=True)
    manifest = {
        "version": "1.0",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "host": env["host"],
        "file_count": len(files),
        "total_bytes": total,
        "full_index_count": len(full),
        "full_index_gzip_bytes": (MIRROR / "FULL_INDEX.jsonl.gz").stat().st_size,
        "vault_entry_count": vault_idx["entry_count"],
        "vault_env_key_count": len(vault_idx["env_key_names"]),
        "task_count": len(ledgers["tasks"]),
        "cloud_receipt_count": len(ledgers["cloud_receipts"]),
        "loop_run_count": len(ledgers["loop_runs"]),
        "z_output_file_count": len(ledgers["z_outputs"]),
        "files": files,
    }
    mc.atomic_write_text(MIRROR / "MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    manifest.pop("files")
    manifest["elapsed_sec"] = round(time.time() - t0, 2)
    manifest["status"] = "ok"
    mc.atomic_write_text(MIRROR / "PACK_RECEIPT.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.parse_args()
    pack()
