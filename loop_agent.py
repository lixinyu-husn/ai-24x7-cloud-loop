#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 24x7 Cloud Loop — 本机关机后仍在 GitHub Actions 上自主执行的信息工作闭环。

零凭据、纯标准库、任务驱动 + 水位线补跑（抗 GitHub Actions cron 延迟/漏跑）。
每轮真实工作：
  1. 读取 state/watermark.json 计算错过的 UTC 小时槽（watermark 补跑）
  2. 从公开开放源采集真实实时信息（HN / arXiv / GitHub API）
  3. 去重、按主题打分、生成结构化 facts.jsonl
  4. 可选 AI 归纳（仅当云端显式注入 AI_ENDPOINT + AI_API_KEY；缺省确定性规则，不假报）
  5. 产出 results/<run_id>/RESULT.md + _receipt.json，更新 watermark
  6. 由 workflow commit/push 回仓库；本机 pull 回 Z: 完成闭环
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state"
RESULTS = ROOT / "results"
WATERMARK = STATE / "watermark.json"
UA = "ai-24x7-cloud-loop/1.0 (+github-actions)"

TOPICS = [
    ("agent", 3), ("24/7", 4), ("always-on", 4), ("autonomous", 3),
    ("serverless", 3), ("cloudflare", 2), ("github actions", 3), ("cron", 2),
    ("scheduler", 2), ("llm", 2), ("openai", 2), ("anthropic", 2),
    ("claude", 2), ("openclaw", 4), ("self-hosted", 3), ("free", 2),
    ("vps", 2), ("oracle", 2), ("workflow", 2), ("automation", 3),
    ("背景", 1), ("定时", 2), ("云端", 2), ("常驻", 3), ("关机", 4),
]


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


def http_get_json(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace")), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def http_get_text(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace"), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def collect_hn():
    ids, err = http_get_json("https://hacker-news.firebaseio.com/v0/topstories.json")
    if err or not isinstance(ids, list):
        return [], err
    out = []
    for sid in ids[:40]:
        item, e = http_get_json(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json", timeout=6)
        if item and item.get("title"):
            out.append({
                "source": "hackernews",
                "id": f"hn-{sid}",
                "title": item["title"],
                "url": item.get("url") or f"https://news.ycombinator.com/item?id={sid}",
                "score": item.get("score", 0),
                "ts": dt.datetime.fromtimestamp(item.get("time", 0), dt.timezone.utc).isoformat(),
            })
    return out, None


def collect_github():
    q = "AI agent OR cloud automation OR self-hosted"
    data, err = http_get_json(
        "https://api.github.com/search/repositories?q=" + urllib.parse.quote(q)
        + "&sort=updated&order=desc&per_page=25"
    )
    if err:
        return [], err
    out = []
    for it in (data or {}).get("items", []):
        out.append({
            "source": "github_search",
            "id": f"gh-{it['id']}",
            "title": f"{it['full_name']} — {it.get('description') or ''}",
            "url": it["html_url"],
            "score": it.get("stargazers_count", 0),
            "ts": it.get("pushed_at", ""),
        })
    return out, None


def collect_arxiv():
    url = ("https://export.arxiv.org/api/query?search_query=all:autonomous+AND+all:agent"
           "&start=0&max_results=12&sortBy=submittedDate&sortOrder=descending")
    text, err = http_get_text(url, timeout=15)
    if err:
        return [], err
    entries = re.findall(r"<entry>(.*?)</entry>", text, re.S)
    out = []
    for e in entries:
        title = re.search(r"<title>(.*?)</title>", e, re.S)
        link = re.search(r"<id>(.*?)</id>", e, re.S)
        pub = re.search(r"<published>(.*?)</published>", e, re.S)
        if title and link:
            out.append({
                "source": "arxiv",
                "id": hashlib.sha1(link.group(1).encode()).hexdigest()[:14],
                "title": " ".join(title.group(1).split()),
                "url": link.group(1).strip(),
                "score": 0,
                "ts": pub.group(1).strip() if pub else "",
            })
    return out, None


def score(item):
    blob = (item["title"] + " " + item["url"]).lower()
    return sum(w for k, w in TOPICS if k in blob)


def load_watermark():
    if WATERMARK.exists():
        try:
            d = json.loads(WATERMARK.read_text(encoding="utf-8"))
            return dt.datetime.fromisoformat(d["last_slot_utc"])
        except Exception:
            pass
    return utc_now().replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=1)


def save_watermark(slot, run_id, count):
    STATE.mkdir(parents=True, exist_ok=True)
    WATERMARK.write_text(json.dumps({
        "last_slot_utc": slot.isoformat(),
        "last_run_id": run_id,
        "last_item_count": count,
        "updated_by": "AI-24x7-CloudLoop",
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def ai_digest(items, now):
    """可选 AI 归纳：仅当云端显式配置端点与 key；否则确定性规则，绝不假报 AI 推理。"""
    endpoint = os.environ.get("AI_ENDPOINT", "").strip()
    key = os.environ.get("AI_API_KEY", "").strip()
    if not (endpoint and key):
        return {"mode": "deterministic", "model": None, "summary": None}
    payload = {
        "model": os.environ.get("AI_MODEL", "gpt-4o-mini"),
        "messages": [{
            "role": "user",
            "content": "用简体中文把以下 24 小时 AI 相关情报归纳为 5 条可执行结论：\n"
                       + "\n".join(f"- {i['title']} ({i['url']})" for i in items[:20]),
        }],
    }
    req = urllib.request.Request(
        endpoint, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
        txt = body["choices"][0]["message"]["content"]
        return {"mode": "ai", "model": payload["model"], "summary": txt}
    except Exception as e:
        return {"mode": "deterministic_fallback", "model": None,
                "summary": None, "error": f"{type(e).__name__}: {e}"}


def main():
    now = utc_now()
    slot = now.replace(minute=0, second=0, microsecond=0)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    outdir = RESULTS / run_id
    outdir.mkdir(parents=True, exist_ok=True)
    reason = os.environ.get("LOOP_REASON", "manual")
    dispatch_slot = os.environ.get("LOOP_SLOT", "")

    last = load_watermark()
    missed = []
    cur = last + dt.timedelta(hours=1)
    while cur <= slot and len(missed) < 48:
        missed.append(cur.isoformat())
        cur += dt.timedelta(hours=1)
    if not missed:
        missed = [slot.isoformat()]

    raw, errors = [], []
    for name, fn in (("hackernews", collect_hn), ("github", collect_github), ("arxiv", collect_arxiv)):
        items, err = fn()
        if err:
            errors.append(f"{name}: {err}")
        raw.extend(items)

    seen, uniq = set(), []
    for it in raw:
        key = hashlib.sha1(it["url"].encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        it["relevance_score"] = score(it)
        uniq.append(it)
    uniq.sort(key=lambda x: (-x["relevance_score"], -x.get("score", 0)))
    relevant = [i for i in uniq if i["relevance_score"] > 0]

    digest = ai_digest(relevant, now)
    (outdir / "facts.jsonl").write_text(
        "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in uniq),
        encoding="utf-8")

    top_lines = "\n".join(
        f"{n}. [{i['relevance_score']}分] {i['title'][:160]} — {i['url']}"
        for n, i in enumerate(relevant[:12], 1)
    ) or "本轮无主题命中条目"
    md = f"""# AI 24x7 云端自主工作循环 · {run_id}

- 触发原因：`{reason}` | 指定槽位：`{dispatch_slot or '-'}`
- 云端 UTC：`{now.isoformat()}` | 本机是否在线：**不依赖**
- 水位线补跑槽位：{len(missed)} 个（{missed[0]} … {missed[-1]}）
- 采集源：Hacker News / GitHub Search / arXiv
- 原始条目 {len(raw)} / 去重后 {len(uniq)} / 主题命中 {len(relevant)}
- 推理模式：`{digest['mode']}`{(' / ' + digest['model']) if digest.get('model') else ''}
- 采集异常：{('; '.join(errors)) if errors else '无'}

## 本轮高相关情报
{top_lines}

## AI 归纳
{digest.get('summary') or '未配置云端 AI 推理端点，采用确定性规则引擎产出结构化情报（不假报 AI 推理）。'}
"""
    (outdir / "RESULT.md").write_text(md, encoding="utf-8")
    receipt = {
        "status": "ok",
        "job_id": "ai-24x7-loop-" + run_id,
        "run_id": run_id,
        "reason": reason,
        "slot_utc": slot.isoformat(),
        "missed_slots": missed,
        "runner": os.environ.get("GITHUB_RUNNER_NAME")
                  or ("github-hosted" if os.environ.get("GITHUB_ACTIONS") else "local-selftest"),
        "workflow": os.environ.get("GITHUB_WORKFLOW") or "unknown",
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT") or "1",
        "created_at": now.isoformat(),
        "items_raw": len(raw),
        "items_unique": len(uniq),
        "items_relevant": len(relevant),
        "digest_mode": digest["mode"],
        "errors": errors,
        "files": ["RESULT.md", "facts.jsonl", "_receipt.json"],
    }
    (outdir / "_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    save_watermark(slot, run_id, len(uniq))
    print(json.dumps(receipt, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
