"""外部真信息采集器 v2：好奇心缺口驱动 + 多源多镜像 + 完整 provenance。
与统一池 / 语义闸门 / 活图谱共用格式；只采承载语义的真信息。
"""
import concurrent.futures
import json
import re
import socket
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from omni_upgrade_core import (CLEAN, POOL, OUT, is_external, load_clean,
                               make_unit, provenance_check, curiosity_queue)

socket.setdefaulttimeout(6)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
STREAM = POOL / "UNIFIED_LAKE" / "UNIFIED_STREAM.jsonl"
RECEIPT = OUT / "EXTERNAL_V2_RECEIPT.json"


def raw(url, timeout=7, headers=None):
    h = dict(UA)
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def getj(url, timeout=7, headers=None):
    return json.loads(raw(url, timeout, headers).decode("utf-8", "replace"))


SEED_TOPICS = [
    "knowledge graph", "information retrieval", "multi-hop reasoning", "agent memory",
    "active learning", "graph neural network", "retrieval augmented generation",
    "semantic search", "world model", "causal inference", "machine learning",
    "知识图谱", "信息检索", "人工智能", "自然语言处理", "机器学习", "量子计算", "脑科学",
]


def ascii_q(queries):
    out = [q for q in queries if re.search(r"[A-Za-z]{3,}", q)]
    return out or [q for q in SEED_TOPICS if q.isascii()]


def cn_q(queries):
    out = [q for q in queries if re.search(r"[\u4e00-\u9fff]{2,}", q)]
    return out or [q for q in SEED_TOPICS if not q.isascii()]


def arxiv_collect(queries):
    units = []
    for q in ascii_q(queries)[:3]:
        url = "https://export.arxiv.org/api/query?search_query=" + urllib.parse.quote("all:" + q) + "&max_results=6&sortBy=submittedDate&sortOrder=descending"
        try:
            root = ET.fromstring(raw(url, 12))
        except Exception:
            continue
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for e in root.findall("a:entry", ns):
            title = " ".join((e.findtext("a:title", "", ns) or "").split())
            summ = " ".join((e.findtext("a:summary", "", ns) or "").split())
            link = e.findtext("a:id", "", ns)
            if len(summ) < 60:
                continue
            units.append(make_unit("external_channel", "学术论文摘要", title,
                                   title + "。" + summ[:600], link, 0.95,
                                   {"provider": "arxiv", "query": q}))
    return units


def github_collect(queries):
    units = []
    for q in ascii_q(queries)[:3]:
        url = "https://api.github.com/search/repositories?q=" + urllib.parse.quote(q) + "&sort=stars&order=desc&per_page=8"
        try:
            d = getj(url, 12, {"Accept": "application/vnd.github+json"})
        except Exception:
            continue
        for it in d.get("items", []):
            desc = (it.get("description") or "").strip()
            if len(desc) < 25:
                continue
            title = it.get("full_name") or "repo"
            text = "%s：%s（stars=%s，语言=%s，主题=%s）" % (
                title, desc, it.get("stargazers_count"), it.get("language"),
                ",".join(it.get("topics", [])[:5]))
            units.append(make_unit("external_channel", "开源项目元数据", title, text,
                                   it.get("html_url") or url, 0.9,
                                   {"provider": "github", "stars": it.get("stargazers_count"), "query": q}))
    return units


def hn_collect():
    units = []
    try:
        ids = getj("https://hacker-news.firebaseio.com/v0/topstories.json", 7)[:12]
    except Exception:
        return units

    def one(i):
        try:
            d = getj("https://hacker-news.firebaseio.com/v0/item/%s.json" % i, 8)
            t = d.get("title") or ""
            body = (d.get("text") or "").strip()
            if len(t) < 10:
                return None
            text = t + ("。" + re.sub("<[^>]+>", "", body)[:500] if body else "")
            return make_unit("external_channel", "技术社区讨论", t, text,
                             d.get("url") or ("https://news.ycombinator.com/item?id=%s" % i),
                             0.85, {"provider": "hackernews", "score": d.get("score")})
        except Exception:
            return None
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for u in ex.map(one, ids):
            if u:
                units.append(u)
    return units


def gutendex_collect(queries):
    units = []
    for page in (1, 2):
        url = "https://gutendex.com/books/?page=%d" % page
        try:
            d = getj(url, 7)
        except Exception:
            continue
        for b in d.get("results", [])[:6]:
            title = (b.get("title") or "").strip()
            authors = ", ".join((a.get("name") or "") for a in b.get("authors", []))
            subjects = ", ".join((b.get("subjects") or [])[:6])
            if not title or len(subjects) < 10:
                continue
            text = "《%s》，作者 %s；主题分类：%s；语言：%s； Gutenberg 电子书编号 %s。" % (
                title, authors or "未知", subjects[:400], ",".join(b.get("languages") or []), b.get("id"))
            link = (b.get("formats") or {}).get("text/plain") or ("https://www.gutenberg.org/ebooks/%s" % b.get("id"))
            units.append(make_unit("external_channel", "电子书元数据", title, text, link,
                                   0.93, {"provider": "gutendex", "page": page}))
    return units


def baidu_baike_collect(queries):
    units = []
    for q in [x for x in SEED_TOPICS if not x.isascii()][:6]:
        url = "https://baike.baidu.com/api/openapi/BaikeLemmaCardApi?scope=103&format=json&appid=379020&bk_key=" + urllib.parse.quote(q)
        try:
            d = getj(url, 10)
        except Exception:
            continue
        title = d.get("key") or q
        abstract = (d.get("abstract") or "").strip()
        if len(abstract) < 40:
            continue
        units.append(make_unit("external_channel", "百科词条", title, title + "：" + abstract[:600],
                               d.get("url") or url, 0.9, {"provider": "baidu_baike"}))
    return units


def bili_collect():
    units = []
    try:
        d = getj("https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all", 12)
        vids = d.get("data", {}).get("list", [])[:20]
    except Exception:
        return units
    hdr = {"Referer": "https://www.bilibili.com/"}
    for v in vids:
        title = v.get("title") or ""
        desc = (v.get("desc") or "").strip()
        bvid = v.get("bvid") or ""
        if len(title) < 8:
            continue
        text = title + ("：" + desc[:300] if desc else "") + ("（UP主：%s，播放 %s）" % (
            v.get("owner", {}).get("name"), v.get("stat", {}).get("view")))
        units.append(make_unit("external_channel", "视频元数据", title, text,
                               "https://www.bilibili.com/video/" + bvid, 0.88,
                               {"provider": "bilibili_ranking", "aid": v.get("aid")}))
    # 真实视频评论（B站 reply/main，带 Referer 绕过 412）
    for v in vids[:3]:
        aid = v.get("aid")
        if not aid:
            continue
        try:
            r = getj("https://api.bilibili.com/x/v2/reply/main?type=1&oid=%s&mode=3&next=0&ps=20" % aid,
                     10, hdr)
            replies = (r.get("data") or {}).get("replies") or []
            for c in replies[:10]:
                msg = (c.get("content") or {}).get("message") or ""
                if len(msg) < 12:
                    continue
                units.append(make_unit("external_channel", "视频评论", (v.get("title") or "B站评论")[:60],
                                       msg[:500], "https://www.bilibili.com/video/%s/#reply%s" % (
                                           v.get("bvid"), c.get("rpid")), 0.8,
                                       {"provider": "bilibili_comments", "aid": aid}))
        except Exception:
            continue
    return units


def main():
    rows = load_clean()
    q = curiosity_queue(rows, limit=50)
    queries = [x["entity"] for x in q["queries"]] + SEED_TOPICS
    providers = [
        ("arxiv", lambda: arxiv_collect(queries)),
        ("github", lambda: github_collect(queries)),
        ("hackernews", hn_collect),
        ("gutendex", lambda: gutendex_collect(queries)),
        ("baidu_baike", lambda: baidu_baike_collect(queries)),
        ("bilibili", bili_collect),
    ]
    by_provider = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fn): name for name, fn in providers}
        done, pending = concurrent.futures.wait(futs.keys(), timeout=75)
        for f in done:
            name = futs[f]
            try:
                by_provider[name] = f.result()
                print("PROVIDER_DONE", name, len(by_provider[name]), flush=True)
            except Exception as e:
                by_provider[name] = []
                print("PROVIDER_ERR", name, str(e)[:100], flush=True)
        for f in pending:
            by_provider[futs[f]] = []
            print("PROVIDER_TIMEOUT", futs[f], flush=True)
        for f in pending:
            f.cancel()
    seen = {r.get("uid") for r in rows}
    accepted, rejected = [], []
    for name, units in by_provider.items():
        for u in units:
            ok, reason, score = provenance_check(u)
            if not ok or u["uid"] in seen:
                rejected.append({"provider": name, "reason": reason, "uid": u.get("uid")})
                continue
            seen.add(u["uid"])
            u["density_score"] = score
            accepted.append(u)
    if accepted:
        with CLEAN.open("a", encoding="utf-8") as f:
            for u in accepted:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
        with STREAM.open("a", encoding="utf-8") as f:
            for u in accepted:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
    ext = sum(1 for u in accepted if is_external(u))
    out = {
        "at": q["at"], "curiosity_entities": len(queries),
        "js_divergence": q["js_divergence_vs_uniform"],
        "provider_counts": {k: len(v) for k, v in by_provider.items()},
        "accepted": len(accepted), "external_accepted": ext,
        "external_new_share": round(ext / max(1, len(accepted)), 4),
        "rejected": len(rejected), "total_corpus": len(seen),
    }
    RECEIPT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("EXTERNAL_V2", json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
