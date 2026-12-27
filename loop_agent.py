#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 24x7 Cloud Loop v2 — 本机关机后仍在云端自主执行的 1:1 镜像工作闭环。

v2 升级（2026-12-27）：
  - 全量任务/成果永久台账：每轮追加 state/chain.json（链式哈希）+ LEDGER/task_runs.jsonl
  - 云端待办消费：mirror/tasks/pending/*.json -> mirror/tasks/done/<id>/（关机也持续执行）
  - 1:1 镜像完整性审计：mirror/CLOUD_AUDIT.json（核验 MANIFEST/VAULT-INDEX/文件 SHA256）
  - 保留 v1 水位线补跑 + HN/GitHub/arXiv 真实采集 + 可选 AI 归纳 + _receipt.json

凭据红线：本文件运行在公开仓库的云端 runner，只读密文索引，绝不读取/输出明文凭据。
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
MIRROR = ROOT / "mirror"
WATERMARK = STATE / "watermark.json"
CHAIN = STATE / "chain.json"
UA = "ai-24x7-cloud-loop/2.0 (+github-actions)"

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


def collect_github(query=None):
    q = query or "AI agent OR cloud automation OR self-hosted"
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
        "updated_by": "AI-24x7-CloudLoop-v2",
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def ai_digest(items, now):
    import free_model_guard as fmg
    guard = fmg.assert_free_mode()
    if guard["mode"] != "free_endpoint":
        return {"mode": "deterministic", "model": None, "summary": None,
                "free_guard": guard["reasons"]}
    endpoint = (os.environ.get("FREE_AI_ENDPOINT") or os.environ.get("AI_ENDPOINT") or "").strip()
    key = (os.environ.get("FREE_AI_KEY") or os.environ.get("AI_API_KEY") or "").strip()
    if not (endpoint and key):
        return {"mode": "deterministic", "model": None, "summary": None}
    payload = {
        "model": guard["model"] or os.environ.get("FREE_AI_MODEL", "free"),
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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def mirror_audit():
    """只读审计本机镜像的云端副本：文件数量、SHA256 抽样、密文索引完整性。"""
    mpath = MIRROR / "MANIFEST.json"
    vpath = MIRROR / "VAULT-INDEX.json"
    ep = MIRROR / "vault" / "vault.enc"
    if not mpath.exists():
        return {"status": "no_mirror", "files": 0}
    try:
        m = json.loads(mpath.read_text(encoding="utf-8"))
        files = m.get("files", [])
        sample = files[::max(1, len(files) // 20)][:20]
        ok = bad = missing = 0
        for item in sample:
            p = MIRROR / "files" / item["rel"]
            if not p.exists():
                missing += 1
            elif sha256_file(p) == item.get("sha256"):
                ok += 1
            else:
                bad += 1
        v = json.loads(vpath.read_text(encoding="utf-8")) if vpath.exists() else {}
        enc_ok = False
        enc_size = ep.stat().st_size if ep.exists() else 0
        if enc_size:
            try:
                obj = json.loads(ep.read_text(encoding="utf-8"))
                enc_ok = obj.get("format") == "fernet-vault-v1" and len(obj.get("entries", [])) == v.get("entry_count")
            except Exception:
                enc_ok = False
        return {"status": "ok", "manifest_generated_at": m.get("generated_at"),
                "manifest_files": len(files), "full_index_count": m.get("full_index_count"),
                "vault_entry_count": v.get("entry_count"), "vault_ciphertext_bytes": enc_size,
                "vault_envelope_ok": enc_ok, "sample_checked": len(sample),
                "sample_sha256_ok": ok, "sample_hash_mismatch": bad, "sample_missing": missing,
                "tasks_recorded": len(json.loads((MIRROR / "LEDGER" / "TASKS_AND_RESULTS.json").read_text(encoding="utf-8")).get("tasks", []))
                if (MIRROR / "LEDGER" / "TASKS_AND_RESULTS.json").exists() else 0,
                "cloud_receipts_recorded": len(json.loads((MIRROR / "LEDGER" / "TASKS_AND_RESULTS.json").read_text(encoding="utf-8")).get("cloud_receipts", []))
                if (MIRROR / "LEDGER" / "TASKS_AND_RESULTS.json").exists() else 0}
    except Exception as e:
        return {"status": "error", "error": f"{type(e).__name__}: {str(e)[:160]}"}


def consume_pending_tasks(limit=8):
    """消费本机投放到云端的待办任务，关机期间照常完成并永久归档。"""
    pending = MIRROR / "tasks" / "pending"
    done_root = MIRROR / "tasks" / "done"
    if not pending.exists():
        return []
    processed = []
    for p in sorted(pending.glob("*.json"))[:limit]:
        tid = p.stem
        try:
            job = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            processed.append({"task_id": tid, "status": "bad_json", "error": str(e)[:120]})
            continue
        kind = job.get("type", "info_query")
        out = {"task_id": tid, "type": kind, "created_at": utc_now().isoformat()}
        if kind == "info_query":
            items, err = collect_github(str(job.get("query") or "AI automation"))
            lines = [f"{n}. {i['title'][:160]} — {i['url']}" for n, i in enumerate(items[:15], 1)]
            out.update({"status": "ok" if not err else "partial", "count": len(items),
                        "error": err, "report": "\n".join(lines) or "无结果"})
        elif kind == "probe_site":
            url = str(job.get("url") or "")
            req = urllib.request.Request(url, method="GET", headers={"User-Agent": UA})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    body = r.read(4096)
                    out.update({"status": "ok", "http_code": r.status,
                                "bytes_sample": len(body), "final_url": r.geturl()})
            except Exception as e:
                out.update({"status": "error", "error": f"{type(e).__name__}: {str(e)[:120]}"})
        else:  # mirror_check
            a = mirror_audit()
            out.update({"status": a.get("status", "ok"), "audit": a})
        d = done_root / tid
        d.mkdir(parents=True, exist_ok=True)
        (d / "RESULT.md").write_text(
            f"# 云端待办 {tid}\n\n- 类型：`{kind}` | 状态：`{out['status']}`\n\n"
            + str(out.get("report") or json.dumps(out, ensure_ascii=False, indent=2)) + "\n",
            encoding="utf-8")
        (d / "_receipt.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        (MIRROR / "LEDGER").mkdir(parents=True, exist_ok=True)
        with open(MIRROR / "LEDGER" / "task_runs.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
        try:
            os.remove(p)  # Linux runner 无 safe-delete shim
        except Exception:
            pass
        processed.append(out)
    return processed


def append_chain(run_id, receipt):
    STATE.mkdir(parents=True, exist_ok=True)
    prev = ""
    seq = 0
    if CHAIN.exists():
        try:
            d = json.loads(CHAIN.read_text(encoding="utf-8"))
            prev, seq = d.get("chain_hash", ""), int(d.get("seq", 0))
        except Exception:
            pass
    body = json.dumps({"prev": prev, "run_id": run_id, "status": receipt["status"],
                       "items_unique": receipt["items_unique"]}, ensure_ascii=False, sort_keys=True)
    h = hashlib.sha256(body.encode("utf-8")).hexdigest()
    chain = {"seq": seq + 1, "chain_hash": h, "prev_hash": prev,
             "run_id": run_id, "updated_at": utc_now().isoformat()}
    CHAIN.write_text(json.dumps(chain, ensure_ascii=False, indent=2), encoding="utf-8")
    return chain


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

    audit = mirror_audit()
    tasks = consume_pending_tasks()
    top_lines = "\n".join(
        f"{n}. [{i['relevance_score']}分] {i['title'][:160]} — {i['url']}"
        for n, i in enumerate(relevant[:12], 1)
    ) or "本轮无主题命中条目"
    md = f"""# AI 24x7 云端自主工作循环 v2 · {run_id}

- 触发原因：`{reason}` | 指定槽位：`{dispatch_slot or '-'}`
- 云端 UTC：`{now.isoformat()}` | 本机是否在线：**不依赖**
- 水位线补跑槽位：{len(missed)} 个（{missed[0]} … {missed[-1]}）
- 采集源：Hacker News / GitHub Search / arXiv
- 原始条目 {len(raw)} / 去重后 {len(uniq)} / 主题命中 {len(relevant)}
- 推理模式：`{digest['mode']}`{(' / ' + digest['model']) if digest.get('model') else ''}
- 采集异常：{('; '.join(errors)) if errors else '无'}

## 本轮高相关情报
{top_lines}

## 1:1 镜像与任务成果持久化审计
{json.dumps(audit, ensure_ascii=False, indent=2)}

## 云端待办消费
{json.dumps(tasks, ensure_ascii=False, indent=2) if tasks else '本轮无待办'}

## AI 归纳
{digest.get('summary') or '未配置云端 AI 推理端点，采用确定性规则引擎产出结构化情报（不假报 AI 推理）。'}
"""
    (outdir / "RESULT.md").write_text(md, encoding="utf-8")
    receipt = {
        "status": "ok",
        "version": "2.0",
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
        "mirror_audit": audit,
        "pending_tasks_done": len(tasks),
        "errors": errors,
        "files": ["RESULT.md", "facts.jsonl", "_receipt.json"],
    }
    (outdir / "_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    receipt["chain"] = append_chain(run_id, receipt)
    (MIRROR / "CLOUD_AUDIT.json").write_text(
        json.dumps({"last_run_id": run_id, "audit": audit, "chain": receipt["chain"]},
                   ensure_ascii=False, indent=2), encoding="utf-8") if MIRROR.exists() else None
    save_watermark(slot, run_id, len(uniq))
    print(json.dumps(receipt, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
