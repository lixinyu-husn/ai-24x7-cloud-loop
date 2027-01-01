# -*- coding: utf-8 -*-
"""STEP 2 扩大信息面真实采集执行器 v2（全产物直写 Z:，零本机落盘，写后回读校验）。"""
import sys, json, re, hashlib, time, datetime as dt, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse, urljoin
sys.path.insert(0, r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
import storage_autopilot as SA
_ROUTE_CACHE = SA.route()
SA.route = lambda *a, **k: _ROUTE_CACHE

UA = "OmniSelfEvolveProbe/9 (+https://example.org/omni; contact=local-operator)"
ENDPOINTS = [
    ("L1", "example_com", "https://www.example.com/"),
    ("L1", "iana_reserved", "https://www.iana.org/domains/reserved"),
    ("L1", "wikipedia_en", "https://en.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_zh", "https://zh.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_ja", "https://ja.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_de", "https://de.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_fr", "https://fr.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_ru", "https://ru.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_es", "https://es.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_ar", "https://ar.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_ko", "https://ko.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_vi", "https://vi.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L1", "wikipedia_sw", "https://sw.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
    ("L2", "dns_google", "https://dns.google/resolve?name=example.com&type=A"),
    ("L2", "rdap_org", "https://rdap.org/domain/example.com"),
    ("L2", "crt_sh", "https://crt.sh/?q=example.com&output=json"),
    ("L2", "cloudflare_doh", "https://cloudflare-dns.com/dns-query?name=example.com&type=A"),
    ("L3", "rssboard", "https://www.rssboard.org/files/sample-rss-2.xml"),
    ("L3", "hnrss", "https://hnrss.org/frontpage"),
    ("L3", "activitypub_instance", "https://mastodon.social/api/v1/instance"),
    ("L4", "arxiv", "https://export.arxiv.org/api/query?search_query=all:information&start=0&max_results=5"),
    ("L4", "openalex", "https://api.openalex.org/works?per-page=3"),
    ("L4", "crossref", "https://api.crossref.org/works?rows=3"),
    ("L4", "github_api", "https://api.github.com/repos/python/cpython"),
    ("L4", "pypi", "https://pypi.org/pypi/requests/json"),
    ("L4", "huggingface", "https://huggingface.co/api/models?limit=3"),
    ("L4", "zenodo", "https://zenodo.org/api/records?page=1&size=3"),
    ("L4", "npm_registry", "https://registry.npmjs.org/left-pad"),
    ("L4", "crates_io", "https://crates.io/api/v1/crates/serde"),
    ("L4", "common_crawl_collinfo", "https://index.commoncrawl.org/collinfo.json"),
    ("L5", "wikidata", "https://www.wikidata.org/w/api.php?action=wbgetentities&ids=Q42&format=json"),
    ("L5", "musicbrainz", "https://musicbrainz.org/ws/2/artist/?query=artist:Bach&fmt=json"),
    ("L5", "osm_nominatim", "https://nominatim.openstreetmap.org/search?q=Beijing&format=json&limit=2"),
    ("L6", "ipfs_gw", "https://ipfs.io/ipfs/QmT78zSuBmuS4z925WZfrqQ1qHaJ56DQaTfyMUF7F8ff5o"),
    ("L7", "wikimedia_png", "https://upload.wikimedia.org/wikipedia/commons/thumb/4/47/PNG_transparency_demonstration_1.png/120px-PNG_transparency_demonstration_1.png"),
    ("L7", "uic_wav", "https://www2.cs.uic.edu/~i101/SoundFiles/BabyElephantWalk60.wav"),
    ("L8", "iana_media_types", "https://www.iana.org/assignments/media-types/media-types.xhtml"),
    ("L8", "iana_tld", "https://data.iana.org/TLD/tlds-alpha-by-domain.txt"),
    ("L11", "wayback_cdx_example", "https://web.archive.org/cdx/search/cdx?url=example.com&output=json&limit=5"),
    ("L11", "wayback_cdx_iana_2020", "https://web.archive.org/cdx/search/cdx?url=iana.org/domains/reserved&from=2020&to=2021&output=json&limit=5"),
    ("L11", "wayback_cdx_w3_1998", "https://web.archive.org/cdx/search/cdx?url=w3.org&from=1998&to=1999&output=json&limit=5"),
    ("L1", "example_com_alias", "https://example.com/"),
    ("L1", "wikipedia_en_alias", "https://en.wikipedia.org/w/api.php?format=json&action=query&meta=siteinfo"),
    ("L1", "invalid_domain", "https://omni-nonexistent-probe-20270101.invalid/"),
]
STATIC = (".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".woff", ".mp4", ".wav", ".zip", ".pdf")
HREF = re.compile(r"""(?:href|src)=["']([^"']+)["']""", re.I)
TOK = re.compile(r"[a-zA-Z\u4e00-\u9fff\u3040-\u30ff\u0400-\u04ff]{3,}")


def fingerprint(tokens):
    v = [0] * 64
    for t in set(tokens[:2000]):
        h = int(hashlib.blake2b(t.encode("utf-8", "replace"), digest_size=8).hexdigest(), 16)
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    return "".join("1" if x > 0 else "0" for x in v)


def fetch(item):
    layer, name, url = item
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    rec = {"layer": layer, "name": name, "url": url, "ts": dt.datetime.now().isoformat(timespec="seconds")}
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            ct = r.headers.get("Content-Type", "")
            cl = r.headers.get("Content-Length")
            chunks, total = [], 0
            while True:
                b = r.read(65536)
                if not b:
                    break
                chunks.append(b)
                total += len(b)
                if total > 4 * 1024 * 1024:
                    rec["truncated"] = True
                    break
            raw = b"".join(chunks)
            cl_ok = True
            if cl:
                try:
                    cl_ok = int(cl) == len(raw)
                except ValueError:
                    cl_ok = True
            rec.update({"status": r.status, "content_type": ct, "content_length": cl,
                        "decoded_bytes": len(raw), "sha16": hashlib.sha256(raw).hexdigest()[:16],
                        "decode_complete": (not rec.get("truncated")) and cl_ok,
                        "encoding": "utf-8", "elapsed_sec": round(time.time() - t0, 2)})
            is_text = any(k in ct.lower() for k in ("text/", "json", "xml", "html", "rss", "atom", "javascript")) or not ct
            if is_text:
                txt = raw.decode("utf-8", "replace")
                toks = TOK.findall(txt.lower())
                rec["semantic_items"] = len(toks)
                rec["binary_bytes"] = 0
                rec["simhash"] = fingerprint(toks)
                links = []
                for m in HREF.findall(txt[:400000]):
                    if m.startswith("#") or m.startswith("javascript:") or m.startswith("data:"):
                        continue
                    low = m.lower().split("?")[0]
                    if low.endswith(STATIC):
                        continue
                    links.append(urljoin(url, m))
                rec["outlinks"] = links[:200]
                rec["outlinks_total"] = len(links)
            else:
                rec["semantic_items"] = 0
                rec["binary_bytes"] = len(raw)
                rec["modality"] = ct.split(";")[0]
                rec["outlinks"] = []
                rec["outlinks_total"] = 0
            rec["K_candidate"] = True
    except urllib.error.HTTPError as e:
        rec.update({"status": e.code, "error": "HTTP_%d" % e.code, "B": "B_site",
                    "elapsed_sec": round(time.time() - t0, 2), "K_candidate": False})
    except Exception as e:
        em = "%s:%s" % (type(e).__name__, str(e)[:100])
        b = "B_exit" if any(k in em.lower() for k in ("timed out", "timeout", "gaierror", "ssl", "connection", "urlerror", "remote disconnected")) else "B_engine"
        rec.update({"error": em, "B": b, "elapsed_sec": round(time.time() - t0, 2), "K_candidate": False})
    return rec


def ladder_step(r):
    u = urlparse(r["url"])
    alt = "https://" + u.netloc + "/"
    step2 = None
    if alt != r["url"]:
        try:
            rq = urllib.request.Request(alt, headers={"User-Agent": UA})
            with urllib.request.urlopen(rq, timeout=6) as rr:
                body = rr.read(4096)
                step2 = {"step": 2, "url": alt, "status": rr.status, "bytes_prefix": len(body),
                         "sha16_prefix": hashlib.sha256(body).hexdigest()[:16]}
        except Exception as e:
            step2 = {"step": 2, "url": alt, "error": type(e).__name__ + ":" + str(e)[:80]}
    mirrors = []
    if "wikipedia.org" in u.netloc and "/w/api.php" in r["url"]:
        mirrors.append("https://en.m.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json")
    elif "web.archive.org" in u.netloc:
        mirrors.append("https://web.archive.org/web/20200101000000id_/https://example.com/")
    step3 = []
    for mu in mirrors:
        try:
            rq = urllib.request.Request(mu, headers={"User-Agent": UA})
            with urllib.request.urlopen(rq, timeout=6) as rr:
                body = rr.read(4096)
                step3.append({"step": 3, "url": mu, "status": rr.status, "bytes_prefix": len(body)})
        except Exception as e:
            step3.append({"step": 3, "url": mu, "error": type(e).__name__ + ":" + str(e)[:80]})
    return {"name": r["name"], "original": r["url"], "orig_error": r.get("error"),
            "orig_B": r.get("B"), "step2_same_domain": step2, "step3_mirror": step3,
            "step4_cloud_exit": "LOCAL_EXIT_ONLY_NO_CLOUD_RUNNER",
            "https_downgrade_attempted": False}


def main():
    t0 = time.time()
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch, e) for e in ENDPOINTS]
        for f in as_completed(futs):
            results.append(f.result())
    results.sort(key=lambda x: (x["layer"], x["name"]))
    ladder = [ladder_step(r) for r in results if not r.get("K_candidate")]
    seen_sha, seen_sim, dedup, K = {}, {}, [], []
    for r in results:
        if not r.get("K_candidate"):
            continue
        s16, sim = r["sha16"], r.get("simhash")
        dup_reason = None
        if s16 in seen_sha:
            dup_reason = "exact_sha16:" + seen_sha[s16]
        elif sim and sim in seen_sim:
            dup_reason = "near_simhash:" + seen_sim[sim]
        if dup_reason:
            dedup.append({"url": r["url"], "sha16": s16, "reason": dup_reason})
            continue
        seen_sha[s16] = r["name"]
        if sim:
            seen_sim[sim] = r["name"]
        r["lineage_outlinks"] = r.get("outlinks", [])[:40]
        K.append(r)
    domains = {}
    for r in K:
        d = urlparse(r["url"]).netloc
        domains[d] = domains.get(d, 0) + 1
    total_k = len(K)
    single_domain_max = max(domains.values()) if domains else 0
    single_domain_ratio = round(single_domain_max / max(total_k, 1), 4)
    wal = "\n".join(json.dumps(r, ensure_ascii=False) for r in results) + "\n"
    summary = {
        "ts": dt.datetime.now().isoformat(timespec="seconds"),
        "elapsed_sec": round(time.time() - t0, 2),
        "endpoints_total": len(ENDPOINTS),
        "layers": sorted(set(x[0] for x in ENDPOINTS)),
        "languages": ["en", "zh", "ja", "de", "fr", "ru", "es", "ar", "ko", "vi", "sw"],
        "historical_slices": ["2020", "2021", "1998", "1999"],
        "U_denominator": "12 层公开可枚举目录；本批可操作分母 = 本次枚举的 %d 个跨层端点" % len(ENDPOINTS),
        "K_unique": total_k,
        "K_semantic_items": sum(r.get("semantic_items", 0) for r in K),
        "K_binary_bytes": sum(r.get("binary_bytes", 0) for r in K),
        "K_u": sum(1 for r in K if not r.get("decode_complete")),
        "decoded_complete_count": sum(1 for r in K if r.get("decode_complete")),
        "partial_decode": [{"name": r["name"], "decoded_bytes": r["decoded_bytes"], "content_length": r.get("content_length")} for r in K if not r.get("decode_complete")],
        "exact_dup": sum(1 for d in dedup if d["reason"].startswith("exact")),
        "near_dup": sum(1 for d in dedup if d["reason"].startswith("near")),
        "dedup_groups": dedup,
        "B_exit": [r["name"] + ":" + str(r.get("error")) for r in results if r.get("B") == "B_exit"],
        "B_site": [r["name"] + ":" + str(r.get("error")) for r in results if r.get("B") == "B_site"],
        "B_engine": [r["name"] + ":" + str(r.get("error")) for r in results if r.get("B") == "B_engine"],
        "domain_distribution": domains,
        "single_domain_ratio": single_domain_ratio,
        "single_domain_quota_40pct_pass": single_domain_ratio <= 0.4,
        "outlinks_total": sum(r.get("outlinks_total", 0) for r in K),
        "protocol_ladder_tested": len(ladder),
        "protocol_ladder_recovered": sum(1 for x in ladder if (isinstance(x["step2_same_domain"], dict) and x["step2_same_domain"].get("status") == 200) or any(isinstance(m, dict) and m.get("status") == 200 for m in (x["step3_mirror"] or []))),
        "storage_discovery": {"primary": _ROUTE_CACHE["primary_write_target"], "external_writable_count": _ROUTE_CACHE["external_writable_count"]},
        "bottom_line": "NOT_REACHED",
    }
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")
    out = [
        ("omni_harvest_wal_%s.jsonl" % stamp, wal),
        ("omni_harvest_summary_%s.json" % stamp, json.dumps(summary, ensure_ascii=False, indent=1)),
        ("omni_protocol_ladder_%s.json" % stamp, json.dumps(ladder, ensure_ascii=False, indent=1)),
    ]
    written = [{"name": n, "result": SA.write_data(n, p)} for n, p in out]
    print(json.dumps({"written": written, "summary": summary}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
