# -*- coding: utf-8 -*-
"""STEP 2 真实跨层采集执行器（信息产物直写外部主写入点，不落本机）"""
import sys, json, re, hashlib, time, datetime as dt, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse
sys.path.insert(0, r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
import storage_autopilot as SA

UA = "OmniSelfEvolveProbe/8 (+https://example.org/omni; contact=local-operator)"
ENDPOINTS = [
 ("L1","example.com","https://www.example.com/"),
 ("L1","wikipedia_en","https://en.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
 ("L1","wikipedia_zh","https://zh.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
 ("L1","wikipedia_ja","https://ja.wikipedia.org/w/api.php?action=query&meta=siteinfo&format=json"),
 ("L1","iana_reserved","https://www.iana.org/domains/reserved"),
 ("L2","dns_google","https://dns.google/resolve?name=example.com&type=A"),
 ("L2","crt_sh","https://crt.sh/?q=example.com&output=json"),
 ("L2","rdap_org","https://rdap.org/domain/example.com"),
 ("L3","rssboard","https://www.rssboard.org/files/sample-rss-2.xml"),
 ("L3","hnrss","https://hnrss.org/frontpage"),
 ("L4","arxiv","https://export.arxiv.org/api/query?search_query=all:information&start=0&max_results=5"),
 ("L4","openalex","https://api.openalex.org/works?per-page=3"),
 ("L4","crossref","https://api.crossref.org/works?rows=3"),
 ("L4","github_api","https://api.github.com/repos/python/cpython"),
 ("L4","pypi","https://pypi.org/pypi/requests/json"),
 ("L4","huggingface","https://huggingface.co/api/models?limit=3"),
 ("L4","zenodo","https://zenodo.org/api/records?page=1&size=3"),
 ("L5","wikidata","https://www.wikidata.org/w/api.php?action=wbgetentities&ids=Q42&format=json"),
 ("L6","ipfs_gw","https://ipfs.io/ipfs/QmT78zSuBmuS4z925WZfrqQ1qHaJ56DQaTfyMUF7F8ff5o"),
 ("L7","wikimedia_png","https://upload.wikimedia.org/wikipedia/commons/thumb/4/47/PNG_transparency_demonstration_1.png/120px-PNG_transparency_demonstration_1.png"),
 ("L7","uic_wav","https://www2.cs.uic.edu/~i101/SoundFiles/BabyElephantWalk60.wav"),
 ("L8","iana_media_types","https://www.iana.org/assignments/media-types/media-types.xhtml"),
 ("L11","wayback_cdx","https://web.archive.org/cdx/search/cdx?url=example.com&output=json&limit=5"),
 ("L1","invalid_domain","https://omni-nonexistent-probe-20270101.invalid/"),
]
STATIC = (".js",".css",".png",".jpg",".jpeg",".gif",".svg",".ico",".webp",".woff",".mp4",".wav",".zip",".pdf")
HREF = re.compile(r"""(?:href|src)=["']([^"']+)["']""", re.I)
TOK = re.compile(r"[a-zA-Z\u4e00-\u9fff]{3,}")

def fingerprint(tokens):
    v = [0]*64
    for t in set(tokens[:2000]):
        h = int(hashlib.blake2b(t.encode("utf-8","replace"), digest_size=8).hexdigest(), 16)
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    return "".join("1" if x > 0 else "0" for x in v)

def fetch(item):
    layer, name, url = item
    t0 = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    rec = {"layer": layer, "name": name, "url": url, "ts": dt.datetime.now().isoformat(timespec="seconds")}
    try:
        with urllib.request.urlopen(req, timeout=9) as r:
            ct = r.headers.get("Content-Type","")
            cl = r.headers.get("Content-Length")
            chunks, total = [], 0
            while True:
                b = r.read(65536)
                if not b:
                    break
                chunks.append(b); total += len(b)
                if total > 4*1024*1024:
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
                        "elapsed_sec": round(time.time()-t0,2)})
            is_text = any(k in ct.lower() for k in ("text/","json","xml","html","rss","atom","javascript")) or not ct
            if is_text:
                txt = raw.decode("utf-8","replace")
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
                    links.append(m)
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
                    "elapsed_sec": round(time.time()-t0,2), "K_candidate": False})
    except Exception as e:
        em = "%s:%s" % (type(e).__name__, str(e)[:100])
        b = "B_exit" if any(k in em.lower() for k in ("timed out","timeout","gaierror","ssl","connection","urlerror","remote disconnected")) else "B_engine"
        rec.update({"error": em, "B": b, "elapsed_sec": round(time.time()-t0,2), "K_candidate": False})
    return rec

def main():
    t0 = time.time()
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch, e) for e in ENDPOINTS]
        for f in as_completed(futs):
            results.append(f.result())
    results.sort(key=lambda x: (x["layer"], x["name"]))

    ladder = []
    for r in results:
        if r.get("K_candidate"):
            continue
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
        ladder.append({"name": r["name"], "original": r["url"], "orig_error": r.get("error"),
                       "orig_B": r.get("B"), "step2_same_domain": step2,
                       "step3_mirror": "NOT_APPLICABLE_NO_MIRROR", "step4_cloud_exit": "LOCAL_EXIT_ONLY_NO_CLOUD_RUNNER"})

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
    single_domain_ratio = round(single_domain_max / max(total_k,1), 4)
    wal = "\n".join(json.dumps(r, ensure_ascii=False) for r in results) + "\n"
    summary = {
     "ts": dt.datetime.now().isoformat(timespec="seconds"),
     "elapsed_sec": round(time.time()-t0, 2),
     "endpoints_total": len(ENDPOINTS),
     "U_denominator": "12层公开可枚举目录；本批可操作分母=本次枚举的24个跨层端点",
     "K_unique": total_k,
     "K_semantic_items": sum(r.get("semantic_items",0) for r in K),
     "K_binary_bytes": sum(r.get("binary_bytes",0) for r in K),
     "K_u": sum(1 for r in K if not r.get("decode_complete")),
     "decoded_complete_count": sum(1 for r in K if r.get("decode_complete")),
     "partial_decode": [{"name": r["name"], "decoded_bytes": r["decoded_bytes"], "content_length": r.get("content_length")} for r in K if not r.get("decode_complete")],
     "exact_dup": sum(1 for d in dedup if d["reason"].startswith("exact")),
     "near_dup": sum(1 for d in dedup if d["reason"].startswith("near")),
     "dedup_groups": dedup,
     "B_exit": [r["name"] + ":" + str(r.get("error")) for r in results if r.get("B")=="B_exit"],
     "B_site": [r["name"] + ":" + str(r.get("error")) for r in results if r.get("B")=="B_site"],
     "B_engine": [r["name"] + ":" + str(r.get("error")) for r in results if r.get("B")=="B_engine"],
     "domain_distribution": domains,
     "single_domain_ratio": single_domain_ratio,
     "single_domain_quota_40pct_pass": single_domain_ratio <= 0.4,
     "outlinks_total": sum(r.get("outlinks_total",0) for r in K),
     "protocol_ladder_tested": len(ladder),
     "protocol_ladder_recovered": sum(1 for x in ladder if isinstance(x["step2_same_domain"],dict) and x["step2_same_domain"].get("status")==200),
     "bottom_line": "NOT_REACHED"
    }
    out = [
     ("omni_harvest_wal_20270101_1847.jsonl", wal),
     ("omni_harvest_summary_20270101_1847.json", json.dumps(summary, ensure_ascii=False, indent=1)),
     ("omni_protocol_ladder_20270101_1847.json", json.dumps(ladder, ensure_ascii=False, indent=1)),
    ]
    written = [{"name": n, "result": SA.write_data(n, p)} for n, p in out]
    print(json.dumps({"written": written, "summary": summary}, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
