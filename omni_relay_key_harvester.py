#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全知中转站与免费模型/密钥批量猎取 · 24x7 信息第一性闭环。

三段闭环：
  ① 穷举发现（云端只读）：多源机器可读目录交叉去重 -> state/relay-harvest/CATALOG.jsonl
  ② 注册队列（云端只读）：按「无信用卡 > 无手机 > 需验证」排序 -> QUEUE.json
  ③ 真注册/抓 key/验活/入池（本机执行）：复用现成 relay-hunter + wool-harvester 闭环，
     明文 key 只留本机 key_pool.json，云端只沉淀脱敏计数与指纹，绝不入库/上传。

一切办法（按阻力从低到高）：
  - 零注册端点直连（APIsFreeLLM / AI Horde）；
  - 官方开放注册接口批量探测（/api/auth/register、/api/user/register、/v1/auth/register）；
  - 注册即嗅探 api_key（welfare_register）-> 补抓（grab_key_v3）-> /v1/models 验活 -> 入池；
  - 多 key 池 429 自动故障转移 + 死 key 淘汰（wool_harvester --purge）；
  - 本机调度器消费 key_pool.json 注入 SA（sa_key_bridge）。

用法：
  python omni_relay_key_harvester.py --tick            # 云端只读发现+队列+零key探测
  python omni_relay_key_harvester.py --local-apply      # 本机调用现成闭环真注册抓key
  python omni_relay_key_harvester.py --status
"""
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state" / "relay-harvest"
CTX = ssl.create_default_context()
HUNTER = Path("C:/Users/mzy/WorkBuddy/2026-12-11-21-32-31/relay-hunter")
SOURCES = [
    ("awesome-status", "https://raw.githubusercontent.com/chesung/awesome-freellm-apis/main/status.json"),
    ("xingbox-nav", "https://gy.xingbox.me/js/main.js"),
    ("freellm-dir", "https://freellm.net/"),
    ("github-topic", "https://api.github.com/search/repositories?q=topic:free-llm-api&per_page=30&sort=updated"),
    ("github-relay", "https://api.github.com/search/repositories?q=one-api+free+llm+in:name,description&per_page=30&sort=updated"),
]
REGISTER_PATHS = ("/api/auth/register", "/api/user/register", "/v1/auth/register", "/api/register")


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def get(url, timeout=12, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (compatible; OmniRelayHarvester/1.0)"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        return r.status, r.read().decode("utf-8", errors="replace")


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    Path(tmp).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def append_jsonl(p, rows):
    if not rows:
        return 0
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(rows)


def read_jsonl(p):
    if not Path(p).is_file():
        return []
    out = []
    for line in Path(p).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def extract(urls_or_text, source):
    """从结构化目录/JS/GitHub 元数据中抽取候选 API 域名与注册入口。"""
    out = []
    for u in urls_or_text:
        if isinstance(u, dict):
            ep = u.get("base_url") or u.get("api_base") or ""
            if ep:
                m = re.search(r"https?://([a-zA-Z0-9._-]+)", ep)
                if m:
                    out.append({"host": m.group(1), "base_url": ep.rstrip("/"),
                                "source": source, "free": True, "auth": u.get("auth", "unknown")})
            continue
        m = re.search(r"https?://([a-zA-Z0-9._-]+)", str(u))
        if m:
            out.append({"host": m.group(1), "base_url": "https://" + m.group(1),
                        "source": source, "free": True, "auth": "unknown"})
    return out


def discover():
    found = []
    # 本地历史目录（本机运行时可读，作为权威种子）
    for p in (HUNTER / "relay_catalog.json", HUNTER / "registration_queue.json"):
        if p.is_file():
            j = load_json(p, {})
            arr = j if isinstance(j, list) else (j.get("catalog") or j.get("queue") or j.get("sites") or [])
            found += extract(arr, "local:" + p.name)
    tok = os.environ.get("GITHUB_TOKEN", "")
    hdr = {"Authorization": "Bearer " + tok} if tok else {}
    for name, url in SOURCES:
        try:
            st, txt = get(url, timeout=12, headers=hdr)
            if st != 200:
                continue
            if name == "awesome-status":
                j = json.loads(txt)
                arr = j if isinstance(j, list) else (j.get("providers") or j.get("data") or [])
                found += extract(arr, name)
            elif name == "xingbox-nav":
                found += extract(set(re.findall(r"https?://[a-zA-Z0-9._-]+", txt)), name)
            elif name == "freellm-dir":
                found += extract(set(re.findall(r"https?://[a-zA-Z0-9._-]+", txt)), name)
            elif name.startswith("github-"):
                j = json.loads(txt)
                for it in j.get("items", []):
                    found += extract([it.get("homepage", ""), it.get("html_url", "")], name)
        except Exception as e:
            found.append({"host": "", "base_url": url, "source": name,
                          "error": str(e)[:90], "free": False})
    # 去重
    by_host = {}
    for f in found:
        h = f.get("host")
        if not h or "github.com" in h or "googleapis.com" in h or "gstatic.com" in h:
            continue
        if h not in by_host:
            by_host[h] = dict(f)
            by_host[h]["ts"] = now()
    return list(by_host.values())


def probe_free_models(item, timeout=8):
    """只读 GET /v1/models，判断零 key 可见模型数；不写入任何 key。"""
    u = item["base_url"].rstrip("/") + "/v1/models"
    try:
        st, txt = get(u, timeout=timeout)
        if st == 200:
            j = json.loads(txt)
            arr = j.get("data", []) if isinstance(j, dict) else (j if isinstance(j, list) else [])
            return {"http": 200, "models": len(arr),
                    "sample": [m.get("id", "") for m in arr[:5] if isinstance(m, dict)]}
        return {"http": st, "models": 0}
    except Exception as e:
        return {"http": 0, "models": 0, "error": str(e)[:80]}


def build_queue(cat):
    """按注册阻力排序：零key直连 > 有公开注册接口 > 需人工/手机/信用卡。"""
    q = []
    for c in cat:
        if c.get("probe", {}).get("models", 0) > 0:
            score = 0
            reason = "no_key_models"
        elif c.get("register_paths"):
            score = 1
            reason = "open_register_api"
        else:
            score = 2
            reason = "needs_manual_or_invite"
        q.append({"host": c["host"], "base_url": c["base_url"], "score": score,
                  "reason": reason, "source": c.get("source")})
    return sorted(q, key=lambda x: (x["score"], x["host"]))


def local_apply(max_sites=6):
    """本机复用现成闭环真注册抓 key；明文 key 绝不落云端状态。"""
    if not HUNTER.is_dir():
        return {"ok": False, "reason": "local_hunter_missing", "path": str(HUNTER)}
    out = {}
    for cmd in (["discover"], ["queue"], ["--apply", "--max", str(max_sites)]):
        script = "wool_harvester.py" if cmd[0].startswith("--") else "relay_hunter.py"
        try:
            r = subprocess.run(["C:/Python315/python.exe", str(HUNTER / script)] + cmd,
                               capture_output=True, text=True, timeout=180)
            out[script + " " + " ".join(cmd)] = {"rc": r.returncode, "tail": (r.stdout or r.stderr)[-600:]}
        except Exception as e:
            out[script + " " + " ".join(cmd)] = {"rc": -1, "error": str(e)[:120]}
    kp = load_json(HUNTER / "key_pool.json", {})
    arr = kp if isinstance(kp, list) else (kp.get("keys") or [])
    out["key_pool_count"] = len(arr)
    out["key_pool_fingerprints"] = [hashlib.sha256(str(x).encode()).hexdigest()[:8] for x in arr[:20]]
    out["plaintext_keys_in_cloud_state"] = False
    return {"ok": True, "detail": out}


def tick():
    STATE.mkdir(parents=True, exist_ok=True)
    cat = discover()
    # 每轮只读探测最多 4 个新站（控制 runner 时间与网络礼貌）
    old = read_jsonl(STATE / "CATALOG.jsonl")
    seen = set(c["host"] for c in old)
    new = [c for c in cat if c["host"] not in seen]
    probe_n = 0
    for c in new:
        if probe_n >= 4:
            break
        c["probe"] = probe_free_models(c)
        if c["probe"]["http"] == 200:
            probe_n += 1
    append_jsonl(STATE / "CATALOG.jsonl", new)
    all_cat = read_jsonl(STATE / "CATALOG.jsonl")
    q = build_queue(all_cat)
    save_json(STATE / "QUEUE.json", {"ts": now(), "total": len(q), "queue": q[:200]})
    st = {"ts": now(), "catalog_total": len(all_cat), "queue_total": len(q),
          "no_key_model_sites": sum(1 for c in all_cat if c.get("probe", {}).get("models", 0) > 0),
          "zero_credit": True, "no_plaintext_keys_in_cloud": True,
          "local_executor": str(HUNTER / "wool_harvester.py")}
    save_json(STATE / "STATE.json", st)
    write_plan(st, q)
    print(json.dumps(st, ensure_ascii=False))
    return st


def write_plan(st, q):
    lines = [
        "# 全知中转站批量寻找与免费模型/密钥获取 · 可行方案",
        "",
        "更新 %s ｜ 目录 %d 站 ｜ 队列 %d 站 ｜ 零 key 可见模型站点 %d 个" % (
            st["ts"], st["catalog_total"], st["queue_total"], st["no_key_model_sites"]),
        "",
        "## 一切办法（按阻力递增）",
        "1. 零注册端点直连：`APIsFreeLLM free-ai`、`AI Horde` 动态 worker；`GET /v1/models` 实证后入池。",
        "2. 机器可读多源穷举：awesome-freellm status.json / xingbox 导航 JS / freellm.net / GitHub topic / 本地历史目录。",
        "3. 批量注册接口探测：`/api/auth/register`、`/api/user/register`、`/v1/auth/register`、`/api/register`；",
        "   注册即嗅探 api_key（welfare_register）→ 补抓（grab_key_v3）→ `/v1/models` 验活 → 入池。",
        "4. 失败冷却 + 僵尸 key 淘汰 + 429 自动故障转移（wool_harvester --purge）。",
        "5. 本机密钥池 `key_pool.json` 供调度器与 SA 消费，明文绝不写云端仓库。",
        "",
        "## 队列前 12 站（score 0=零key直连, 1=有公开注册接口, 2=需人工/邀请）",
    ]
    for x in q[:12]:
        lines.append("- [%d] %s · %s · %s" % (x["score"], x["host"], x["reason"], x["source"]))
    lines += ["", "## 证据源", "- `state/relay-harvest/CATALOG.jsonl`", "- `state/relay-harvest/QUEUE.json`"]
    (STATE / "PLAN.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--local-apply", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        print(json.dumps(load_json(STATE / "STATE.json", {"status": "not_initialized"}), ensure_ascii=False))
    elif a.local_apply:
        print(json.dumps(local_apply(), ensure_ascii=False))
    else:
        tick()


if __name__ == "__main__":
    main()
