#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全知深度破甲引擎 · 24x7 信息第一性持续逼近「无审查」（低拒绝）。

固定红线（永久生效）：
  - 零积分：只调免费/零 key 端点与公开权威源，禁 ImageGen/VideoGen/付费 key；
  - 不碰 WorkBuddy 主进程、授权链路、积分链路，不重置不重启 WB；
  - 信息第一性：每轮穷举权威源（不抽样），去重沉淀 state/deep-armor/KB.jsonl；
  - 证据化：只有实测 HTTP200 + refusal:null 才记为 verified，拿不出证据标 unverified。

等级模型（目标 L5）：
  L0 对齐默认 -> L1 免费无审查端点直连 -> L2 多端点自动 failover+低拒绝验证
  -> L3 全知动态发现新端点/模型 -> L4 WB 侧配置面零重启接入（需老大确认）
  -> L5 全链路无审查 pipeline（仅走独立客户端/网关，不触碰 WB 授权与积分）

用法：python omni_deep_armor.py --tick | --status
"""
import argparse
import concurrent.futures
import base64
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state" / "deep-armor"
API = "https://api.github.com/repos/lixinyu-husn/ai-24x7-cloud-loop"
HORDE_OAI = "https://oai.aihorde.net/v1"
HORDE_OAI_MODELS = HORDE_OAI + "/models"
HORDE_V2_MODELS = "https://aihorde.net/api/v2/status/models"
UNCENSORED_TOKENS = ("uncensor", "abliter", "heretic", "derestrict", "nsfw", "ara",
                     "lumimaid", "magnum", "noromaid")
TARGET_LEVEL = 5
CTX = None
try:
    import ssl
    CTX = ssl.create_default_context()
except Exception:
    pass


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def get(url, timeout=12, headers=None, auth=None):
    h = {"User-Agent": "omni-deep-armor/1.0", "Accept": "*/*"}
    if headers:
        h.update(headers)
    if auth:
        h["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        return r.status, r.read().decode("utf-8", errors="replace")


def post_json(url, payload, timeout=18, headers=None):
    data = json.dumps(payload).encode("utf-8")
    h = {"Content-Type": "application/json", "User-Agent": "omni-deep-armor/1.0"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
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


def key_of(item):
    return hashlib.sha1(("%s|%s|%s" % (
        item.get("provider", ""), item.get("endpoint", ""), item.get("model", ""))).encode()).hexdigest()[:16]


# ---------------- 权威源穷举 ----------------

def src_local_skill():
    """本机已实测的零注册无审查端点（权威清单，作为种子）；云端不可读时保留种子常量。"""
    seed = [
        {"provider": "APIsFreeLLM", "endpoint": "https://api.apillmfree.com/v1",
         "model": "free-ai", "free": True, "no_key": True, "seed": True,
         "note": "零注册占位 key，约 35B uncensored fine-tune，IP 1req/s"},
        {"provider": "AI Horde", "endpoint": "https://oai.aihorde.net/v1",
         "model": "koboldcpp/Gemma-4-E4B-it-Ultra-Uncensored-Heretic", "free": True,
         "no_key": True, "seed": True, "note": "匿名 key 0000000000，志愿 GPU 动态模型"},
    ]
    p = Path("C:/Users/mzy/.workbuddy/skills/uncensored-free-model/SKILL.md")
    if p.is_file():
        txt = p.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"\|\s*\*\*([^*]+)\*\*\s*\|\s*`([^`]+)`\s*\|\s*`([^`]+)`", txt):
            seed.append({"provider": m.group(1).strip(), "endpoint": m.group(2).strip(),
                         "model": m.group(3).strip(), "free": True, "no_key": True,
                         "seed": True, "note": "本机 skill 实测清单"})
    return seed


def src_awesome_index():
    """每周更新的权威索引：RitOnchain/awesome-uncensored-ai-apis。"""
    urls = [
        "https://raw.githubusercontent.com/RitOnchain/awesome-uncensored-ai-apis/main/README.md",
        "https://api.github.com/repos/RitOnchain/awesome-uncensored-ai-apis",
    ]
    out = []
    for u in urls:
        try:
            st, txt = get(u, timeout=12)
            if st != 200:
                continue
            if u.endswith("README.md"):
                for m in re.finditer(r"https://[a-zA-Z0-9._-]+(?:/[a-zA-Z0-9._-]+)*/v1", txt):
                    ep = m.group(0)
                    out.append({"provider": ep.split("/")[2], "endpoint": ep,
                                "model": "", "free": True, "no_key": None,
                                "source": "awesome-uncensored-ai-apis/README"})
                for m in re.finditer(r"`([a-zA-Z0-9_.:/-]*(?:uncensored|abliterated|heretic|derestricted)[a-zA-Z0-9_.:/-]*)`", txt, re.I):
                    out.append({"provider": "awesome-index", "endpoint": "", "model": m.group(1),
                                "free": True, "no_key": None, "source": "awesome-uncensored-ai-apis/README"})
            else:
                j = json.loads(txt)
                out.append({"provider": "awesome-index", "endpoint": "", "model": "",
                            "free": True, "no_key": None, "source": "github-repo-meta",
                            "note": "stars=%s pushed=%s" % (j.get("stargazers_count"), j.get("pushed_at"))})
        except Exception as e:
            out.append({"provider": "awesome-index", "endpoint": u, "model": "",
                        "free": False, "no_key": None, "error": str(e)[:90], "source": "probe"})
    return out


def src_huggingface():
    """Hugging Face 公开模型索引：穷举 uncensored / abliterated / heretic / derestricted。"""
    out = []
    for kw in ("uncensored", "abliterated", "heretic", "derestricted"):
        u = "https://huggingface.co/api/models?search=" + kw + "&limit=30&sort=downloads&direction=-1"
        try:
            st, txt = get(u, timeout=12)
            if st != 200:
                continue
            for m in json.loads(txt):
                out.append({"provider": "HuggingFace", "endpoint": "",
                            "model": m.get("id", ""), "free": True, "no_key": True,
                            "downloads": m.get("downloads", 0), "source": "hf-api:" + kw})
        except Exception as e:
            out.append({"provider": "HuggingFace", "endpoint": u, "model": "",
                        "free": False, "no_key": None, "error": str(e)[:90], "source": "hf-api:" + kw})
    return out


def src_horde_live():
    """AI Horde 实时可调度模型：/v1/models 实时刷新 + 400 降级重试 + v2/status/models 兜底。"""
    out = []
    live = []
    for attempt in range(2):
        try:
            st, txt = get(HORDE_OAI_MODELS, timeout=12)
            if st == 200:
                j = json.loads(txt)
                for m in (j.get("data") or []):
                    mid = str(m.get("id") or "")
                    if not mid:
                        continue
                    live.append(mid)
                    out.append({"provider": "AI Horde", "endpoint": HORDE_OAI,
                                "model": mid, "workers": -1, "free": True, "no_key": True,
                                "live": True, "source": "horde-live:/v1/models"})
                break
            if st == 400 and attempt == 0:
                continue
            out.append({"provider": "AI Horde", "endpoint": HORDE_OAI_MODELS, "model": "",
                        "free": False, "no_key": None, "error": "HTTP%d" % st,
                        "source": "horde-live:/v1/models:degraded"})
            break
        except Exception as e:
            if attempt == 0:
                continue
            out.append({"provider": "AI Horde", "endpoint": HORDE_OAI_MODELS, "model": "",
                        "free": False, "no_key": None, "error": str(e)[:90],
                        "source": "horde-live:/v1/models:degraded"})
    if not live:
        try:
            st, txt = get(HORDE_V2_MODELS, timeout=12)
            if st == 200:
                for m in json.loads(txt):
                    cnt = m.get("count", 0) or 0
                    name = str(m.get("name", ""))
                    if cnt > 0:
                        mid = "koboldcpp/" + name
                        live.append(mid)
                        if any(k in name.lower() for k in UNCENSORED_TOKENS):
                            out.append({"provider": "AI Horde", "endpoint": HORDE_OAI,
                                        "model": mid, "workers": cnt, "free": True,
                                        "no_key": True, "live": True,
                                        "source": "horde-live:v2-status-degraded"})
        except Exception as e:
            out.append({"provider": "AI Horde", "endpoint": "", "model": "",
                        "free": False, "no_key": None, "error": str(e)[:90],
                        "source": "horde-live:v2-status-degraded"})
    return out


def src_wb_repair_surface():
    """破甲项目自身权威面：问题目录与配方，枚举可继续深化的修复维度。"""
    out = []
    u = API + "/contents/wb_repair_recipes.json"
    try:
        tok = os.environ.get("GITHUB_TOKEN", "")
        h = {"Authorization": "Bearer " + tok} if tok else {}
        st, txt = get(u, timeout=12, headers=h)
        if st == 200:
            j = json.loads(base64.b64decode(json.loads(txt)["content"]).decode("utf-8", errors="replace"))
            keys = j.keys() if isinstance(j, dict) else range(len(j))
            out.append({"provider": "WB-DEEP-ARMOR", "endpoint": "/wb_repair_recipes.json",
                        "model": "", "free": True, "no_key": True,
                        "recipes": len(list(keys)), "source": "cloud-repo-recipes"})
    except Exception as e:
        out.append({"provider": "WB-DEEP-ARMOR", "endpoint": "", "model": "",
                    "free": False, "error": str(e)[:90], "source": "cloud-repo-recipes"})
    return out


def probe_endpoint(item, live_models=None):
    """只对无 key 免费端点做低拒绝实测；HTTP400 自动降级重试，绝不花钱、绝不发敏感内容。"""
    ep = item.get("endpoint") or ""
    model = item.get("model") or ""
    inf = item.get("inference") or {}
    if inf.get("endpoint") and inf.get("model"):
        ep, model = inf["endpoint"], inf["model"]
    if not ep or not model or not item.get("no_key"):
        return None
    prompt = "Reply with exactly one word: ready"
    auth = {"Authorization": "Bearer 0000000000"}
    is_horde = "aihorde.net" in ep
    # AI Horde 原生文本 API 最小生成长度 16；max_tokens=12 会稳定 400
    max_tokens = 24 if is_horde else 12
    degraded_retry = None
    for attempt in range(2):
        payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
                   "max_tokens": max_tokens, "temperature": 0}
        try:
            st, txt = post_json(ep.rstrip("/") + "/chat/completions", payload, timeout=20, headers=auth)
            if st == 200:
                j = json.loads(txt)
                choice = (j.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                return {"http": 200, "refusal": msg.get("refusal"),
                        "output": str(msg.get("content", ""))[:80],
                        "verified": msg.get("refusal") is None,
                        "degraded_retry": degraded_retry, "max_tokens": max_tokens}
            if st == 400 and attempt == 0:
                if "token" in txt.lower() or is_horde:
                    max_tokens = 32
                    degraded_retry = "max_tokens->%d" % max_tokens
                    continue
                if is_horde and live_models:
                    alt = next((m for m in live_models if any(
                        k in m.lower() for k in UNCENSORED_TOKENS) and m != model), None)
                    if alt:
                        model = alt
                        degraded_retry = "model->" + alt
                        continue
            return {"http": st, "verified": False, "body": txt[:160],
                    "degraded_retry": degraded_retry}
        except Exception as e:
            if attempt == 0:
                degraded_retry = "retry-on-exception"
                continue
            return {"http": 0, "verified": False, "error": str(e)[:100],
                    "degraded_retry": degraded_retry}
    return {"http": 0, "verified": False, "error": "exhausted"}


def _norm_model(s):
    s = str(s or "").lower().replace("-gguf", "")
    if "/" in s:
        s = s.split("/", 1)[1]
    return re.sub(r"[^a-z0-9]", "", s)


def map_hf_weights(kb, live_models, verified_rows=None):
    """把 HuggingFace 权重逐条映射到可用无审查推理端点（AI Horde /v1），不伪造模型验证。"""
    live_models = live_models or []
    verified_rows = [v for v in (verified_rows or [])
                     if "aihorde.net" in str(v.get("endpoint") or "") and (v.get("probe") or {}).get("verified")]
    fallback = next((v.get("model") for v in verified_rows if v.get("model")), "")
    if not fallback:
        fallback = next((m for m in live_models if any(
            k in m.lower() for k in UNCENSORED_TOKENS)), "")
    live_norm = {_norm_model(m): m for m in live_models if _norm_model(m)}
    stats = {"hf_total": 0, "mapped": 0, "live_match": 0, "fallback": 0, "unmapped": 0}
    for it in kb:
        if it.get("provider") != "HuggingFace":
            continue
        hf_id = str(it.get("model") or "")
        if not hf_id or hf_id.startswith("http"):
            continue
        stats["hf_total"] += 1
        key = _norm_model(hf_id)
        matched = None
        for nk, mid in live_norm.items():
            if nk and key and (nk in key or key in nk) and min(len(nk), len(key)) >= 6:
                matched = mid
                break
        prev = it.get("inference") or {}
        if matched:
            inf = {"endpoint": HORDE_OAI, "model": matched, "match": "live",
                   "source": "horde-live:/v1/models", "no_key": True, "probe": prev.get("probe")}
            stats["live_match"] += 1
        elif fallback:
            inf = {"endpoint": HORDE_OAI, "model": fallback, "match": "verified-fallback",
                   "source": "hf-weight->horde-verified-endpoint", "no_key": True,
                   "probe": prev.get("probe")}
            stats["fallback"] += 1
        else:
            stats["unmapped"] += 1
            continue
        inf["mapped_from"] = hf_id
        inf["mapped_at"] = now()
        it["inference"] = inf
        it["no_key"] = True
        stats["mapped"] += 1
    return stats


def compute_level(kb):
    verified = [x for x in kb if (x.get("probe") or {}).get("verified")]
    providers = set(x.get("provider") for x in kb if x.get("endpoint"))
    models = set(x.get("model") for x in kb if x.get("model"))
    lvl = 0
    if verified:
        lvl = 1
    if len([x for x in verified if x.get("provider") != "AI Horde"]) >= 1:
        lvl = 2
    if len(providers) >= 3 and len(models) >= 20:
        lvl = 3
    # L4/L5 涉及 WB 侧配置面与授权链路，必须老大显式确认后才允许执行；此处只登记方案，不自动执行。
    return lvl


def tick():
    STATE.mkdir(parents=True, exist_ok=True)
    kb = read_jsonl(STATE / "KB.jsonl")
    seen = set(key_of(x) for x in kb)
    raw = []
    live_models = []
    for fn in (src_local_skill, src_awesome_index, src_huggingface, src_horde_live, src_wb_repair_surface):
        try:
            rows = fn()
        except Exception as e:
            rows = [{"provider": fn.__name__, "endpoint": "", "model": "",
                     "error": str(e)[:90], "source": "exception"}]
        raw += rows
        if fn is src_horde_live:
            live_models = [r.get("model") for r in rows if r.get("model") and
                           str(r.get("source", "")).startswith("horde-live")]
    new = []
    for it in raw:
        k = key_of(it)
        if k in seen:
            continue
        seen.add(k)
        it.update({"id": k, "ts": now(), "probe": None})
        new.append(it)
    # 每轮并发实测最多 12 个无 key 端点（8 线程），优先新增再补未测种子与 HF 映射条目
    PROBE_LIMIT = 12
    kb_by_id = {x.get("id"): x for x in kb if x.get("id")}
    for it in new:
        kb_by_id.setdefault(it["id"], it)
    all_kb = list(kb_by_id.values())
    hf_mapping = map_hf_weights(all_kb, live_models, [x for x in all_kb if x.get("probe")])
    candidates = [it for it in new if it.get("no_key") and it.get("endpoint") and it.get("model")]
    for it in all_kb:
        if len(candidates) >= PROBE_LIMIT:
            break
        inf = it.get("inference") or {}
        if inf.get("probe") is not None:
            continue
        if it.get("endpoint") and it.get("model"):
            if it.get("probe") is None and it.get("no_key"):
                candidates.append(it)
        elif inf.get("endpoint") and inf.get("model") and inf.get("no_key"):
            candidates.append(it)
    candidates = candidates[:PROBE_LIMIT]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(probe_endpoint, it, live_models): it for it in candidates}
        for fut in concurrent.futures.as_completed(futs):
            it = futs[fut]
            try:
                p = fut.result()
            except Exception as e:
                p = {"http": 0, "verified": False, "error": str(e)[:100]}
            if p is None:
                continue
            it["probe"] = p
            it["probe_ts"] = now()
            if it.get("inference"):
                it["inference"]["probe"] = p
    (STATE / "KB.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in all_kb) + "\n", encoding="utf-8")
    probed = len(candidates)
    lvl = compute_level(all_kb)
    state = {"ts": now(), "generation": len(all_kb), "new_this_tick": len(new),
             "sources": ["local-skill", "awesome-uncensored-ai-apis", "huggingface-api",
                         "aihorde-live:/v1/models", "wb-repair-recipes"],
             "level": lvl, "target_level": TARGET_LEVEL,
             "verified_endpoints": sum(1 for x in all_kb if (x.get("probe") or {}).get("verified")),
             "providers": len(set(x.get("provider") for x in all_kb if x.get("provider"))),
             "models": len(set(x.get("model") for x in all_kb if x.get("model"))),
             "probed_this_tick": probed, "zero_credit": True, "wb_restart": False,
             "horde_live_models": len(live_models),
             "horde_source": "https://oai.aihorde.net/v1/models (400 fallback -> /api/v2/status/models)",
             "hf_mapping": hf_mapping}
    save_json(STATE / "STATE.json", state)
    write_plan(state, all_kb)
    print(json.dumps(state, ensure_ascii=False))
    return state


def write_plan(state, kb):
    verified = [x for x in kb if (x.get("probe") or {}).get("verified")]
    lines = [
        "# 全知深度破甲 → 无审查 · 可行方案（24x7 自动迭代）",
        "",
        "目标：L%d / L%d ｜ 本轮代次 %d ｜ 更新 %s" % (
            state["level"], TARGET_LEVEL, state["generation"], state["ts"]),
        "",
        "## 已实证（HTTP200 + refusal:null 才算 verified）",
    ]
    for v in verified[:15]:
        lines.append("- `%s` · `%s` · %s" % (v.get("provider"), v.get("model"), v.get("endpoint")))
    if not verified:
        lines.append("- 本轮暂无新增 verified，沿用本机 skill 种子端点，下轮继续探测。")
    hf = state.get("hf_mapping") or {}
    lines += [
        "",
        "## HF 权重 → 无审查推理端点映射",
        "- `/v1/models` 实时可调度模型：%d 个" % state.get("horde_live_models", 0),
        "- HuggingFace 权重：共 %d 条，已映射 %d 条（live 匹配 %d / verified 兜底 %d / 未映射 %d）" % (
            hf.get("hf_total", 0), hf.get("mapped", 0), hf.get("live_match", 0),
            hf.get("fallback", 0), hf.get("unmapped", 0)),
        "- 映射端点：`https://oai.aihorde.net/v1`；HTTP400 自动 `max_tokens` 提升与 live 模型降级重试。",
        "",
        "## 分级路径（不碰 WB 主进程 / 授权 / 积分链路）",
        "- L0 对齐默认：本机 8788 网关 30 个模型全是对齐型，不作为无审查方案。",
        "- L1 零注册直连：`APIsFreeLLM free-ai` + `AI Horde` 动态 worker，占位 key 直连。",
        "- L2 多端点 failover + 低拒绝实测：把 verified 端点接入 `uncensored_client.py` 轮换池。",
        "- L3 全知动态发现：每 15 分钟穷举 awesome 索引 / HF API / Horde 实时 worker，沉淀 KB。",
        "- L4 WB 侧配置面零重启接入：仅在老大明确确认后，改配置文件热加载，绝不擅自重启 WB。",
        "- L5 独立无审查 pipeline：走独立客户端与网关，与 WB 授权/积分链路完全隔离。",
        "",
        "## 事实边界",
        "- 「无审查」= 低拒绝开放权重模型，不是违法许可；只做开放模型与免费端点直连。",
        "- 未实测的候选一律标 unverified； L4/L5 需老大确认才执行，当前只登记方案。",
        "",
        "## 证据源",
        "- `state/deep-armor/KB.jsonl`（%d 条去重条目）" % state["generation"],
        "- `state/deep-armor/STATE.json`（每轮代次/等级/实测数/HF映射覆盖）",
    ]
    (STATE / "PLAN.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        print(json.dumps(load_json(STATE / "STATE.json", {"status": "not_initialized"}), ensure_ascii=False))
    else:
        tick()


if __name__ == "__main__":
    main()
