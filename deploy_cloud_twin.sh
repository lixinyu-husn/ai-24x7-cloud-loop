#!/usr/bin/env bash
# 云上 1:1 电脑一键还原器（Oracle Always Free ARM / Ubuntu 22.04+ / Codespaces 可用）
# 用法：
#   1) 在本机执行：scp C:/Users/mzy/.dsh/.mirror_vault.key <user>@<host>:~/.cloud_twin_vault.key
#      （保险库密钥只走本机→云主机安全通道，绝不放进 GitHub 仓库）
#   2) 在云主机执行：bash deploy_cloud_twin.sh
# 结果：还原本机目录树 C:/ 与 Z:/ 映射、解密账号密码/代理/大模型密钥、装好工具与 24x7 cron。
set -euo pipefail
REPO="https://github.com/lixinyu-husn/ai-24x7-cloud-loop.git"
TWIN="$HOME/cloud-twin"

echo "[1/7] 安装基础运行环境"
sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-pip nodejs npm ffmpeg curl git cron unzip jq >/dev/null
python3 -m pip install -q --upgrade cryptography requests pyyaml 2>/dev/null || true

echo "[2/7] 拉取 1:1 镜像仓库"
if [ -d "$TWIN/.git" ]; then
  git -C "$TWIN" pull --rebase -X theirs origin main
else
  git clone "$REPO" "$TWIN"
fi

echo "[3/7] 还原 C:/ 与 Z:/ 目录树镜像"
python3 - "$TWIN" <<'PY'
import hashlib, json, os, sys
from pathlib import Path
mirror = Path(sys.argv[1]) / "mirror"
root = Path.home() / "cloud-twin-fs"
manifest = json.loads((mirror / "MANIFEST.json").read_text(encoding="utf-8"))
ok = bad = 0
for item in manifest.get("files", []):
    rel = item["rel"].replace(":", "").replace("\\", "/")  # C/Users/... -> C/Users/...
    src = mirror / "files" / item["rel"]
    if not src.exists():
        continue
    h = hashlib.sha256(src.read_bytes()).hexdigest()
    if h != item.get("sha256"):
        bad += 1
        continue
    dst = root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes())
    ok += 1
print(f"restored={ok} hash_mismatch={bad} root={root}")
PY

echo "[4/7] 解密还原凭据保险库（密钥来自 ~/.cloud_twin_vault.key）"
python3 - "$TWIN" <<'PY'
import json, sys
from pathlib import Path
from cryptography.fernet import Fernet
key = Path.home() / ".cloud_twin_vault.key"
enc = Path(sys.argv[1]) / "mirror" / "vault" / "vault.enc"
if not key.exists():
    print("SKIP: 未找到 ~/.cloud_twin_vault.key，请从本机安全传入；无密钥不解密任何凭据")
    sys.exit(0)
f = Fernet(key.read_bytes().strip())
obj = json.loads(enc.read_text(encoding="utf-8"))
root = Path.home() / "cloud-twin-fs"
n = err = 0
for e in obj.get("entries", []):
    try:
        plain = f.decrypt(e["ciphertext"].encode())
        dst = root / e["rel"].replace(":", "").replace("\\", "/")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(plain)
        n += 1
    except Exception:
        err += 1
print(f"vault_restored={n} errors={err}")
PY

echo "[5/7] 建立 24x7 常驻循环（每 15 分钟 + 开机自启）"
(crontab -l 2>/dev/null || true) | grep -v 'cloud-twin/loop_agent.py' > /tmp/twin.cron || true
echo "*/15 * * * * cd $TWIN && /usr/bin/python3 loop_agent.py >> $HOME/cloud-twin-loop.log 2>&1" >> /tmp/twin.cron
crontab /tmp/twin.cron

echo "[6/7] 环境自报与健康检查"
python3 - "$TWIN" <<'PY'
import datetime, json, sys
from pathlib import Path
twin = Path(sys.argv[1])
env = json.loads((twin / "mirror" / "ENVIRONMENT.json").read_text(encoding="utf-8"))
rep = {"deployed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
       "skills": env.get("skill_count"), "tools_apps": len(env.get("apps", [])),
       "scheduled_tasks": env.get("scheduled_task_count"),
       "cloud_pool_lanes": env.get("cloud_pool_lanes"),
       "full_index_count": env.get("full_index_count", 0)}
(twin / "mirror" / "CLOUD_TWIN_DEPLOY.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(rep, ensure_ascii=False))
PY

echo "[7/7] 完成。云端常驻镜像根：$HOME/cloud-twin-fs"
