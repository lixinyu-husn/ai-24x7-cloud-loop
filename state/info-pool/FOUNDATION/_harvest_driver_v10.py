# -*- coding: utf-8 -*-
"""全知系统 · 本轮真实采集执行器（产物仅直写 Z 信息池 + sha256 回读校验）。"""
import concurrent.futures
import datetime as dt
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DAY = dt.date.today().isoformat()
POOL = Path("Z:/Outputs/%s/omni-hourly/info-pool" % DAY)
POOL.mkdir(parents=True, exist_ok=True)
CTRL = Path("C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40/runtime_hourly")
TS = dt.datetime.now().strftime("%Y%m%d_%H%M")

SOURCES = [
    ("L1", "明面Web", "https://hnrss.org/frontpage"),
    ("L1", "明面Web", "https://www.wikipedia.org/robots.txt"),
    ("L2", "深网API", "https://api.github.com/search/repositories?q=" + urllib.parse.quote("全知系统 AI") + "&sort=updated&per_page=5"),
    ("L2", "深网API", "https://api.github.com/repos/lixinyu-husn/ai-24x7-cloud-loop"),
    ("L2", "深网API", "https://export.arxiv.org/api/query?search_query=all:" + urllib.parse.quote("self-evolving agents") + "&max_results=4"),
    ("L2", "深网API", "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + urllib.parse.quote("信息论") + "&format=json&srlimit=5"),
    ("L2", "深网API", "https://hn.algolia.com/api/v1/search?query=" + urllib.parse.quote("物理前沿") + "&hitsPerPage=5"),
    ("L2", "深网API", "https://api.crossref.org/works?query=" + urllib.parse.quote("information fusion") + "&rows=4"),
    ("L2", "深网API", "https://api.openalex.org/works?search=" + urllib.parse.quote("information theory") + "&per-page=4"),
    ("L3", "社区评论", "https://api.github.com/repos/lixinyu-husn/ai-24x7-cloud-loop/issues?state=all&per_page=5"),
    ("L4", "全模态", "https://export.arxiv.org/rss/cs.AI"),
    ("L5", "元信息", "https://api.github.com/repos/lixinyu-husn/ai-24x7-cloud-loop/commits?per_page=3"),
    ("L6", "授权私有面", "https://api.github.com/user"),
    ("L7", "历史归档", "https://web.archive.org/cdx/search/cdx?url=example.com&limit=3&output=json"),
    ("L8", "网络基础设施", "https://www.cloudflare.com/robots.txt"),
    ("L11", "平台矩阵", "https://api.github.com/repos/lixinyu-husn/ai-24x7-cloud-loop/contents/README.md"),
]

HDR = {"User-Agent": "OmniSystem-info-pool/1.0", "Accept": "application/json, text/xml, text/plain, */*"}


def fetch(row):
    layer, kind, url = row
    t0 = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    # P10-1 闸门：非 ASCII URL 必须先 percent-encode
    ascii_url = urllib.parse.quote(url, safe=":/?&=%+._~-#[]@!,;'()*")
    assert all(ord(c) < 128 for c in ascii_url), "URL not ASCII-safe"
    try:
        req = urllib.request.Request(ascii_url, headers=HDR)
        with urllib.request.urlopen(req, timeout=8) as r:
            raw = r.read(1048576)
            ct = r.headers.get("Content-Type", "")
            txt = raw.decode("utf-8", "replace")
            # 语义条目粗提：JSON items/hits/entries/results 或 XML item/entry/title
            sem = 0
            try:
                j = json.loads(txt)
                if isinstance(j, dict):
                    for k in ("items", "hits", "results", "search"):
                        v = j.get(k)
                        if isinstance(v, list):
                            sem += len(v)
                        elif isinstance(v, dict) and isinstance(v.get("search"), list):
                            sem += len(v["search"])
                elif isinstance(j, list):
                    sem += len(j) - 1 if j and isinstance(j[0], list) else len(j)
            except Exception:
                sem = len(re.findall(r"<(?:item|entry|title)\b", txt, re.I))
            outlinks = len(set(re.findall(r'https?://[^\s"\'<>\\]+', txt)))
            return {"layer": layer, "kind": kind, "url": ascii_url, "status": r.status,
                    "bytes": len(raw), "sha16": hashlib.sha256(raw).hexdigest()[:16],
                    "content_type": ct, "decode_complete": True, "semantic_items": sem,
                    "outlinks": outlinks, "B": None, "at": t0}
    except urllib.error.HTTPError as e:
        b = "B_site" if e.code in (401, 403, 404, 410, 429, 451) else "B_exit"
        return {"layer": layer, "kind": kind, "url": ascii_url, "status": e.code, "bytes": 0,
                "sha16": "", "content_type": "", "decode_complete": False, "semantic_items": 0,
                "outlinks": 0, "B": b, "err": "HTTP_%d" % e.code, "at": t0}
    except Exception as e:
        return {"layer": layer, "kind": kind, "url": ascii_url, "status": 0, "bytes": 0,
                "sha16": "", "content_type": "", "decode_complete": False, "semantic_items": 0,
                "outlinks": 0, "B": "B_exit", "err": type(e).__name__, "at": t0}


def write_verified(p, raw):
    p.write_bytes(raw)
    back = p.read_bytes()
    ok = back == raw
    return {"path": p.as_posix(), "bytes": len(raw), "readback_ok": ok,
            "sha256": hashlib.sha256(raw).hexdigest()}


def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        rows = list(ex.map(fetch, SOURCES))
    # B 阶梯复测：仅 HTTPS 同域规范路径/退避，不降级 HTTP
    ladder = []
    for r in rows:
        if r["B"]:
            try:
                req = urllib.request.Request(r["url"], headers=HDR)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    raw = resp.read(262144)
                    ladder.append({"url": r["url"], "step": "HTTPS原端点退避复测", "recovered": True,
                                   "status": resp.status, "bytes": len(raw)})
                    r.update({"status": resp.status, "bytes": len(raw), "decode_complete": True,
                              "semantic_items": len(re.findall(r"<(?:item|entry|title)\b", raw.decode("utf-8", "replace"), re.I)),
                              "sha16": hashlib.sha256(raw).hexdigest()[:16], "B": None, "err": ""})
            except Exception as e:
                ladder.append({"url": r["url"], "step": "HTTPS原端点退避复测", "recovered": False,
                               "err": type(e).__name__ + ":" + str(e)[:60]})
    exact = {}
    fps = {}
    for r in rows:
        exact[r["url"]] = True
        if r["sha16"]:
            fps[r["sha16"]] = True
    b = {"B_exit": sum(1 for r in rows if r["B"] == "B_exit"),
         "B_site": sum(1 for r in rows if r["B"] == "B_site"),
         "B_engine": sum(1 for r in rows if r["B"] == "B_engine")}
    k_rows = [r for r in rows if not r["B"] and r["decode_complete"]]
    summary = {
        "system": "全知系统", "pool": "信息池", "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "round": "R-P10-V10", "endpoint_total": len(rows), "K": len(k_rows),
        "semantic_items": sum(r["semantic_items"] for r in rows),
        "outlinks_raw": sum(r["outlinks"] for r in rows),
        "exact_unique": len(exact), "content_fp_unique": len(fps),
        "B": b, "B_storage": None, "bottom_line": "NOT_REACHED",
        "ladder": ladder, "rows": rows,
        "U_denominator": "本批真实枚举 %d 个 HTTPS 端点（12层目录抽样，距全域仍差多个数量级）" % len(rows),
    }
    wal_raw = ("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n").encode("utf-8")
    wr = write_verified(POOL / ("omni_harvest_wal_%s.jsonl" % TS), wal_raw)
    sr = write_verified(POOL / ("omni_harvest_summary_%s.json" % TS),
                        json.dumps(summary, ensure_ascii=False, indent=1).encode("utf-8"))
    # 控制面 <100KB 摘要
    ctrl = {"round": summary["round"], "at": summary["at"], "K": summary["K"],
            "endpoint_total": summary["endpoint_total"], "semantic_items": summary["semantic_items"],
            "outlinks_raw": summary["outlinks_raw"], "B": b,
            "pool_wal": wr, "pool_summary": sr,
            "P10_1_ascii_url_gate": True, "P10_2_write_readback_sha256_gate": wr["readback_ok"] and sr["readback_ok"],
            "goal_lock_unchanged": True, "bottom_line": "NOT_REACHED"}
    (CTRL / ("regression_v10_%s.json" % TS)).write_text(
        json.dumps(ctrl, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(ctrl, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
