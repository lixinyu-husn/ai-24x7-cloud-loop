#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云上 1:1 电脑镜像 · 核心库（全量清单 / SHA256 / 加密保险库 / 原子写）。

铁律：
- 凭据、代理配置、大模型密钥、账号密码只以 Fernet 密文上云；明文绝不入仓库、报告、对话。
- 本机密钥固定保存在 C:/Users/mzy/.dsh/.mirror_vault.key，绝不同步上云。
- 所有写操作先写临时文件再 os.replace，先备份后回读（RULE-004）。
"""
import base64
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

try:
    from cryptography.fernet import Fernet
except ImportError as e:
    raise RuntimeError("cryptography 未安装，无法建立加密保险库") from e

HOME = Path(os.path.expanduser("~"))
VAULT_KEY_PATH = HOME / ".dsh" / ".mirror_vault.key"
Z_OUT = Path("Z:/Outputs")
DELIVERY = Path("Z:/Outputs/2026-12-27/云上1比1电脑与开机对接")
NODE = Path("C:/Users/mzy/AI-Hub/cloud-fleet/nodes/ai-24x7-cloud-loop")
MIRROR_ROOT = NODE / "mirror"
BACKUP_DIR = DELIVERY / "backup"
LOCAL_STATE = NODE / "_state"
STATE_DIR = DELIVERY / "state" if DELIVERY.exists() else LOCAL_STATE

# 全量资产根：本地高速目录 + Z 盘当日成果（Z 盘为 VFS，全盘递归极慢，按日+顶层清单穷举）
ASSET_ROOTS = [
    HOME / ".workbuddy",
    HOME / ".dsh",
    HOME / "AI-Hub",
    HOME / "Apps",
    HOME / "SuperAgent",
    HOME / "ai-tools",
    HOME / "SA-Tools",
    HOME / ".ai-memory",
    HOME / ".claude",
    HOME / ".codex",
    HOME / ".config",
    Z_OUT / "2026-12-27",
]

# 镜像内容过滤：文本/配置/脚本/报告/小型数据全收；大型二进制仅登记清单与哈希
TEXT_SUFFIX = {
    ".py", ".pyw", ".js", ".ts", ".tsx", ".mjs", ".cjs", ".sh", ".bash", ".cmd",
    ".bat", ".ps1", ".vbs", ".json", ".yaml", ".yml", ".toml", ".ini",
    ".cfg", ".conf", ".env", ".md", ".txt", ".csv", ".tsv", ".xml",
    ".html", ".htm", ".css", ".sql", ".key.pub", ".pem.pub",
    ".gitignore", ".gitattributes", ".editorconfig", ".npmrc.example",
}
SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "site-packages",
    ".pytest_cache", ".mypy_cache", ".next", "dist", "build", ".cache",
    "Cache", "Code Cache", "GPUCache", "Crashpad", "Crash Reports",
    "Local Storage", "Session Storage", "Service Worker", "blob_storage",
    ".npm", ".cargo", ".rustup", ".nuget", "rebase-merge", "rebase-apply",
    "backup", "backups", ".bak", "parts", "parts_v3", "authority_v3",
}
SKIP_NAMES = {
    ".DS_Store", "desktop.ini", "Thumbs.db", ".lock", ".pull_all.lock",
    ".fleet_op.lock", ".gitkeep",
}
MAX_SYNC_BYTES = 512 * 1024  # 单文件 >512KB 仅登记全量索引，不进文本镜像

# 凭据 / 账号密码 / 代理 / 大模型 / 网站登录态 扫描源（只加密入保险库）
CREDENTIAL_ROOTS = [
    HOME / ".dsh",
    HOME / ".workbuddy",
    HOME / ".ai-memory",
    HOME / "AI-Hub" / "配置",
    HOME / "AI-Hub" / "cloud-pool",
    HOME / "AI-Hub" / "cloud-fleet" / "state",
    HOME / "AI-Hub" / "cloud-offload" / "state",
    HOME / "Apps" / "TTCLOUD",
    HOME / "Apps" / "v2rayN",
    HOME / "Apps" / "Psiphon",
    HOME / "Apps" / "Psiphon3",
    HOME / "AppData" / "Roaming" / "GitHub CLI",
    HOME / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup",
]
CREDENTIAL_NAME_RE = re.compile(
    r"(credential|secret|token|key|password|passwd|auth|cookie|session|login|"
    r"proxy|clash|v2ray|ttcloud|account|vault|oauth|apikey|api_key|\.env)",
    re.I,
)
CREDENTIAL_SUFFIX = {
    ".yaml", ".yml", ".json", ".jsonl", ".ini", ".conf", ".cfg", ".env",
    ".txt", ".toml", ".xml", ".dat", ".db", ".sqlite", ".sqlite3", ".key",
    ".pem", ".p12", ".vbs", ".cmd", ".bat", ".ps1", ".py", ".url", ".lnk",
}
# 明文密钥文件绝不进入明文镜像，只进保险库
SENSITIVE_NAME_RE = re.compile(
    r"(\.credentials|\.netrc|\.npmrc|\.pypirc|hosts\.yml|key_pool|"
    r"verified_all_keys|cloud_accounts|xingchi-key|token|secret|password|"
    r"\.env$|vault\.enc|\.mirror_vault\.key)",
    re.I,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write(path: Path, data: bytes):
    """原子写；Z 盘抖动/未挂载时自动兜底写本机 NODE/_state，开机永不中断。"""
    targets = [path]
    if path.drive.upper() == "Z:":
        targets.append(LOCAL_STATE / path.name)
    last_err = None
    for dst in targets:
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + f".tmp.{os.getpid()}.{int(time.time()*1000)}")
            try:
                with open(tmp, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, dst)
                if dst == path and path.drive.upper() == "Z:":
                    try:
                        mirror = LOCAL_STATE / path.name
                        mirror.parent.mkdir(parents=True, exist_ok=True)
                        tmp2 = mirror.with_name(mirror.name + f".tmp.{os.getpid()}")
                        tmp2.write_bytes(data)
                        os.replace(tmp2, mirror)
                    except Exception:
                        pass
                return
            finally:
                if tmp.exists():
                    try:
                        os.unlink(tmp)
                    except Exception:
                        pass
        except Exception as e:
            last_err = e
    raise last_err


def atomic_write_text(path: Path, text: str, encoding="utf-8"):
    atomic_write(path, text.encode(encoding))


def backup_existing(path: Path) -> Path | None:
    if not path.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    bak = BACKUP_DIR / f"{path.name}.{stamp}.bak"
    shutil.copy2(path, bak)
    return bak


class Vault:
    """本机密钥加密的凭据保险库：云端只见密文。"""

    def __init__(self, key_path: Path = VAULT_KEY_PATH):
        self.key_path = Path(key_path)
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        if self.key_path.exists():
            key = self.key_path.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            atomic_write(self.key_path, key + b"\n")
            try:
                os.chmod(self.key_path, 0o600)
            except Exception:
                pass
        self.fernet = Fernet(key)

    def enc(self, data: bytes) -> str:
        return self.fernet.encrypt(data).decode("ascii")

    def dec(self, token: str) -> bytes:
        return self.fernet.decrypt(token.encode("ascii"))


def is_text_asset(path: Path) -> bool:
    name = path.name
    if name in SKIP_NAMES or name.startswith(".tmp."):
        return False
    if SENSITIVE_NAME_RE.search(name):
        return False
    suf = path.suffix.lower()
    return (suf in TEXT_SUFFIX) or name in {
        "Makefile", "Dockerfile", "LICENSE", "README", "requirements.txt",
        "SKILL.md", "AGENTS.md", "SOUL.md", "IDENTITY.md", "USER.md",
    }


def _safe_walk(roots, predicate, max_bytes, limit, max_depth=6, deadline_sec=90):
    """有界遍历：限深度 / 限时间 / 限数量，防止 VFS 盘拖死。"""
    import time as _time
    t0 = _time.time()
    out, seen = [], set()
    for root in roots:
        if not root.exists() or _time.time() - t0 > deadline_sec:
            continue
        base = root.anchor
        drive = root.anchor[0].upper()
        for dpath, dirs, fnames in os.walk(root, followlinks=False):
            if _time.time() - t0 > deadline_sec:
                dirs[:] = []
                break
            depth = len(Path(dpath).relative_to(root).parts)
            if depth >= max_depth:
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".tmp")]
            for fn in fnames:
                p = Path(dpath) / fn
                try:
                    st = p.stat()
                except Exception:
                    continue
                if st.st_size == 0 or st.st_size > max_bytes:
                    continue
                if not predicate(p):
                    continue
                key = str(p).lower()
                if key in seen:
                    continue
                seen.add(key)
                rel = f"{drive}/{p.relative_to(base).as_posix()}"
                out.append({
                    "abs": str(p),
                    "rel": rel,
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                    "sha256": None,
                })
                if len(out) >= limit or _time.time() - t0 > deadline_sec:
                    return out
    return out


def walk_assets(roots=ASSET_ROOTS, max_bytes=MAX_SYNC_BYTES, limit=40000, max_depth=6, deadline_sec=90):
    """枚举可同步的本机资产，返回 list[dict]。"""
    return _safe_walk(roots, is_text_asset, max_bytes, limit, max_depth, deadline_sec)


def walk_credentials(roots=CREDENTIAL_ROOTS, max_bytes=4 * 1024 * 1024,
                     limit=5000, max_depth=6, deadline_sec=60):
    """枚举凭据/代理/大模型/账号类文件，供加密入保险库（不返回明文内容）。"""
    def pred(p):
        if not (CREDENTIAL_NAME_RE.search(p.name) or CREDENTIAL_NAME_RE.search(str(p))):
            return False
        return (p.suffix.lower() in CREDENTIAL_SUFFIX) or bool(SENSITIVE_NAME_RE.search(p.name))
    return _safe_walk(roots, pred, max_bytes, limit, max_depth, deadline_sec)


def rel_to_abs(rel: str) -> Path:
    """C/Users/mzy/... -> C:/Users/mzy/...（唯一反向映射）。"""
    drive, rest = rel.split("/", 1)
    return Path(f"{drive}:/{rest}")


def full_index_scan(roots=ASSET_ROOTS, deadline_sec=60, limit=400000):
    """全量路径索引：每个根独立时间预算，避免因单个慢盘截断全局（不读内容）。"""
    import time as _time
    out, seen = [], set()
    for root in roots:
        if not root.exists():
            continue
        t_root = _time.time()
        budget = 40 if root.anchor.upper() == "Z:\\" else deadline_sec
        base = root.anchor
        drive = root.anchor[0].upper()
        for dpath, dirs, fnames in os.walk(root, followlinks=False):
            if _time.time() - t_root > budget or len(out) >= limit:
                break
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".tmp")]
            for fn in fnames:
                p = Path(dpath) / fn
                try:
                    st = p.stat()
                except Exception:
                    continue
                key = str(p).lower()
                if key in seen:
                    continue
                seen.add(key)
                out.append({
                    "rel": f"{drive}/{p.relative_to(base).as_posix()}",
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                })
                if len(out) >= limit:
                    break
    return out
