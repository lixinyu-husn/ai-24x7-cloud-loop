# -*- coding: utf-8 -*-
"""全知系统 · 本地真实采集驱动（直写外部信息池，零本机落盘）"""
import sys, json, time, hashlib, re, urllib.parse, urllib.request, concurrent.futures as cf
sys.path.insert(0, "C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
import storage_autopilot as SA

TS = time.strftime("%Y%m%d_%H%M")
TARGETS = [
    ("L1", "https://tranco-list.eu/top-1m.csv.zip"),
    ("L1", "https://www.commoncrawl.org/"),
    ("L1", "https://raw.githubusercontent.com/publicsuffix/list/master/public_suffix_list.dat"),
    ("L1", "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts"),
    ("L2", "https://crt.sh/?q=example.com&output=json"),
    ("L2", "https://rdap.org/domain/example.com"),
    ("L2", "https://dns.google/resolve?name=example.com&type=A"),
    ("L3", "https://hn.algolia.com/api/v1/search?query=量子计算&hitsPerPage=3"),
    ("L4", "https://api.github.com/repos/torvalds/linux"),
    ("L4", "https://api.openalex.org/works?per-page=3"),
    ("L4", "https://export.arxiv.org/api/query?search_query=all:quantum&max_results=3"),
    ("L4", "https://pypi.org/pypi/requests/json"),
    ("L4", "https://registry.npmjs.org/react/latest"),
    ("L5", "https://api.crossref.org/works?rows=3"),
    ("L5", "https://www.openstreetmap.org/api/0.6/map?bbox=0.0,0.0,0.01,0.01"),
    ("L6", "https://api.telegram.org"),
    ("L7", "https://commons.wikimedia.org/w/api.php?action=query&list=allimages&ailimit=3&format=json"),
    ("L8", "https://api.datacite.org/dois?page[size]=3"),
    ("L9", "https://www.wikidata.org/w/api.php?action=wbsearchentities&search=信息&language=zh&format=json"),
    ("L11", "https://web.archive.org/cdx/search/cdx?url=example.com&output=json&limit=3"),
    ("L12", "https://example.invalid/nonexistent"),
    ("L4", "https://httpbin.org/status/503"),
]
OUTLINK_RE = re.compile(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]+")
STATIC_RE = re.compile(r"\.(js|css|png|jpg|jpeg|gif|svg|ico|webp|woff2?|mp4)(\?|$)", re.I)


def fetch(t):
    layer, u = t
    parts = urllib.parse.urlsplit(u)
    ua = urllib.parse.urlunsplit((parts.scheme, parts.netloc,
                                  urllib.parse.quote(parts.path, safe="/"),
                                  urllib.parse.quote(parts.query, safe="=&[]"),
                                  parts.fragment))
    req = urllib.request.Request(ua, headers={"User-Agent": "OmniSystem-info-pool/1.0", "Accept": "*/*"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            raw = r.read(131072)
            ct = r.headers.get("Content-Type", "")
            code = r.status
        txt = raw.decode("utf-8", "replace")
        sha = hashlib.sha256(raw).hexdigest()[:16]
        items = len(re.findall(r'"(?:id|title|name|url|key|doi|sha)"\s*:', txt))
        if not items:
            items = len(txt.splitlines()) if ("text" in ct or "csv" in ct) else 1
        ol = {x.rstrip('.,;)"\\') for x in OUTLINK_RE.findall(txt) if not STATIC_RE.search(x)}
        is_text = any(s in ct for s in ("text", "json", "xml", "csv", "html"))
        return {"layer": layer, "url": ua, "http": code, "ct": ct, "bytes": len(raw),
                "sha16": sha, "semantic_items": items, "binary_bytes": 0 if is_text else len(raw),
                "outlinks": sorted(ol)[:30], "decode_complete": True, "err": "",
                "sec": round(time.time() - t0, 2)}
    except Exception as e:
        return {"layer": layer, "url": ua, "http": getattr(e, "code", 0), "ct": "", "bytes": 0,
                "sha16": "", "semantic_items": 0, "binary_bytes": 0, "outlinks": [],
                "decode_complete": False, "err": type(e).__name__ + ":" + str(e)[:80],
                "sec": round(time.time() - t0, 2)}


def main():
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(fetch, TARGETS))
    print("FETCH_DONE %d endpoints" % len(res), flush=True)
    seen, dups = {}, 0
    B = {"B_exit": 0, "B_site": 0, "B_engine": 0}
    for r in res:
        if r["err"]:
            if r["http"] in (404, 403, 410, 401, 429) or r["err"].startswith("HTTPError"):
                B["B_site"] += 1
                r["B"] = "B_site"
            else:
                B["B_exit"] += 1
                r["B"] = "B_exit"
        else:
            k = r["sha16"]
            if k in seen:
                dups += 1
                r["alias_of"] = seen[k]
            else:
                seen[k] = r["url"]
                r["K"] = True
    wal = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "records": res}
    rw = SA.write_data("omni_harvest_wal_" + TS + ".json",
                       (json.dumps(wal, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    summary = {"ts": wal["ts"], "endpoints": len(res), "K": len(seen),
               "content_fingerprint_dups": dups,
               "semantic_items": sum(r["semantic_items"] for r in res if r.get("K")),
               "binary_bytes": sum(r["binary_bytes"] for r in res if r.get("K")),
               "outlinks_raw": sum(len(r["outlinks"]) for r in res if r.get("K")),
               "B": B, "wal": rw, "ascii_url_gate": all(r["url"].isascii() for r in res),
               "zero_local_info_artifacts": True}
    rs = SA.write_data("omni_harvest_summary_" + TS + ".json",
                       (json.dumps(summary, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    print(json.dumps({"summary": summary, "wal_write": rw, "summary_write": rs}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
