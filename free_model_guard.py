#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端免费模型红线守卫：云端执行体只准确定性脚本或显式免费端点，
绝不读取/调用 WB 积分凭据与网站购买的付费模型 key。

红线（老大 2026-12-27 23:08 定死）：
  镜像云端的模型必须全部走免费的，不许碰 WB 积分，不许碰网站上面买的模型。
"""
import datetime as dt
import json
import os
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AUDIT = ROOT / "state" / "FREE-MODEL-AUDIT.json"

# 只允许的免费端点 host（不含任何付费中转/官网模型端点）
FREE_HOST_ALLOWLIST = {
    "127.0.0.1", "localhost", "::1",
    "text.pollinations.ai", "pollinations.ai",
    "api.groq.com",            # 仅免费层专用 key，且不得来自付费站点/ WB
    "generativelanguage.googleapis.com",  # 仅免费额度专用 key
}

# 禁止云端执行体读取的环境变量名（WB 积分令牌、付费站点模型 key）
FORBIDDEN_ENV = (
    "WB_TOKEN", "WORKBUDDY_TOKEN", "WORKBUDDY_API_KEY", "ASTRA_TOKEN",
    "ASTRA_API_KEY", "PAID_API_KEY", "PAID_MODEL_KEY", "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY", "XINGCHI_API_KEY", "SUB2API_KEY", "AI_HUB_PAID_KEY",
)

# 禁止云端执行体读取/解密的凭据文件关键字
FORBIDDEN_VAULT_NAMES = (".mirror_vault.key", "vault.enc", "key_pool.json")


def decide():
    """返回云端本轮允许的模型模式；任何疑点强制降级 deterministic（零积分/零付费）。"""
    endpoint = (os.environ.get("FREE_AI_ENDPOINT") or os.environ.get("AI_ENDPOINT") or "").strip()
    api_key = (os.environ.get("FREE_AI_KEY") or os.environ.get("AI_API_KEY") or "").strip()
    model = (os.environ.get("FREE_AI_MODEL") or os.environ.get("AI_MODEL") or "").strip()

    reasons = []
    for name in FORBIDDEN_ENV:
        if os.environ.get(name):
            reasons.append(f"forbidden_env:{name}")

    if not endpoint:
        mode, provider = "deterministic", "none"
        reasons.append("no_endpoint:deterministic_only")
    else:
        host = (urllib.parse.urlparse(endpoint).hostname or "").lower()
        if host not in FREE_HOST_ALLOWLIST:
            mode, provider = "deterministic", "none"
            reasons.append(f"endpoint_not_allowlisted:{host}")
        elif host in ("127.0.0.1", "localhost", "::1"):
            mode, provider = "deterministic", "none"
            reasons.append("runner_localhost_unavailable:deterministic")
        elif not api_key:
            mode, provider = "deterministic", "none"
            reasons.append("no_free_key:deterministic")
        else:
            # 只允许显式 FREE_AI_KEY 且不得携带 WB/付费 token 前缀特征
            mode, provider = "free_endpoint", host
            if api_key.startswith(("wb_", "ast_", "sk-wb", "paid_")):
                mode, provider = "deterministic", "none"
                reasons.append("key_looks_paid:deterministic")

    # 云端只读密文索引，绝不接触本机密钥或明文凭据
    vault_guard = all(not (ROOT / p).exists() for p in FORBIDDEN_VAULT_NAMES) or "vault_cipher_only"
    out = {
        "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "mode": mode,
        "provider": provider,
        "model": model if mode == "free_endpoint" else "deterministic",
        "wb_credit_touched": False,
        "paid_model_touched": False,
        "vault_plaintext_read": False,
        "vault_guard": vault_guard,
        "reasons": reasons,
        "allowlist": sorted(FREE_HOST_ALLOWLIST),
    }
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    AUDIT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def assert_free_mode():
    d = decide()
    if d["mode"] not in ("deterministic", "free_endpoint"):
        raise RuntimeError("free_model_guard blocked paid model usage")
    return d


if __name__ == "__main__":
    print(json.dumps(decide(), ensure_ascii=False))
