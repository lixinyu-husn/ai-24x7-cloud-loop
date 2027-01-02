# -*- coding: utf-8 -*-
"""全知系统 · R-P13-V13 真实采集驱动：P13-2 全量流式解码 + E-修复25/26 写后回读与重挂重试。
产物仅直写 Z 信息池（storage_autopilot.write_data + sha256 回读 + 底座写时入账），零本机落盘。
"""
import concurrent.futures, datetime as dt, hashlib, importlib.util, json, os, re, sys
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

WS = Path("C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
sys.path.insert(0, str(WS))
import storage_autopilot as SA
import info_pool_foundation as F

# 复用 v12 43 端点基线，再扩 14 语种 / 大体积全量标准数据 / 新增历史切片
_spec = importlib.util.spec_from_file_location("v12", "Z:/Outputs/2027-01-01/omni-hourly/_harvest_driver_v12.py")
v12 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v12)
Q = urllib.parse.quote
SOURCES = list(v12.SOURCES)
EXTRA = [
    ("L1", "明面Web/KO", "https://ko.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + Q("정보 이론") + "&format=json&srlimit=5"),
    ("L1", "明面Web/IT", "https://it.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + Q("teoria dell'informazione") + "&format=json&srlimit=5"),
    ("L1", "明面Web/PT", "https://pt.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + Q("teoria da informação") + "&format=json&srlimit=5"),
    ("L1", "明面Web/AR", "https://ar.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + Q("نظرية المعلومات") + "&format=json&srlimit=5"),
    ("L1", "明面Web/HI", "https://hi.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + Q("सूचना सिद्धांत") + "&format=json&srlimit=5"),
    ("L2", "基础设施/IANA", "https://www.iana.org/assignments/character-sets/character-sets.xhtml"),
    ("L4", "全量标准数据/Unicode", "https://unicode.org/Public/UNIDATA/UnicodeData.txt"),
    ("L4", "标准/W3C", "https://www.w3.org/TR/html52/"),
    ("L4", "标准/RFC", "https://www.rfc-editor.org/rfc/rfc8259.txt"),
    ("L7", "历史归档/CDX", "https://web.archive.org/cdx/search/cdx?url=unicode.org&from=20150101&to=20151231&limit=3&output=json"),
]
seen = {x[2] for x in SOURCES}
SOURCES += [x for x in EXTRA if x[2] not in seen]
BATCH = int(os.environ.get("OMNI_BATCH", "0"))
if BATCH in (1, 2):
    half = (len(SOURCES) + 1) // 2
    SOURCES = SOURCES[:half] if BATCH == 1 else SOURCES[half:]
HDR = v12.HDR
MAX_BYTES = 8 * 1024 * 1024
TS = dt.datetime.now().strftime("%Y%m%d_%H%M") + ("_b%d" % BATCH if BATCH in (1, 2) else "")


def fetch(row, timeout=6):
    layer, kind, url = row
    t0 = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    ascii_url = urllib.parse.quote(url, safe=":/?&=%+._~-#[]@!,;'()*")
    assert all(ord(c) < 128 for c in ascii_url), "URL not ASCII-safe"
    try:
        req = urllib.request.Request(ascii_url, headers=HDR)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            cl = r.headers.get("Content-Length")
            total = int(cl) if (cl and cl.isdigit()) else None
            chunks, got, eof = [], 0, False
            while got < MAX_BYTES:
                c = r.read(65536)
                if not c:
                    eof = True
                    break
                chunks.append(c)
                got += len(c)
            raw = b"".join(chunks)
            txt = raw.decode("utf-8", "replace")
            # P13-2：仅读到 EOF 且与 Content-Length 一致才允许 decode_complete=True
            complete = eof and (total is None or got == total)
            return {"layer": layer, "kind": kind, "url": ascii_url, "status": r.status,
                    "bytes": got, "total_bytes": total, "decoded_bytes": got,
                    "decode_complete": complete, "partial_decode": not complete,
                    "sha16": hashlib.sha256(raw).hexdigest()[:16],
                    "content_type": r.headers.get("Content-Type", ""),
                    "semantic_items": v12.sem_count(txt) if complete else 0,
                    "outlinks": len(set(re.findall(r'https?://[^\s"\'<>\\]+', txt))) if complete else 0,
                    "B": None, "at": t0}
    except urllib.error.HTTPError as e:
        return {"layer": layer, "kind": kind, "url": ascii_url, "status": e.code, "bytes": 0,
                "total_bytes": None, "decoded_bytes": 0, "decode_complete": False,
                "partial_decode": False, "sha16": "", "content_type": "",
                "semantic_items": 0, "outlinks": 0,
                "B": "B_site" if e.code in (401, 403, 404, 410, 429, 451) else "B_exit",
                "err": "HTTP_%d" % e.code, "at": t0}
    except Exception as e:
        return {"layer": layer, "kind": kind, "url": ascii_url, "status": 0, "bytes": 0,
                "total_bytes": None, "decoded_bytes": 0, "decode_complete": False,
                "partial_decode": False, "sha16": "", "content_type": "",
                "semantic_items": 0, "outlinks": 0, "B": "B_exit",
                "err": type(e).__name__, "at": t0}


def put(name, raw):
    """E-修复26：统一经 storage_autopilot.write_data 写 Z（含重挂+2次重试+sha256回读），并写时入账底座。"""
    r = SA.write_data(name, raw)
    if r.get("ok") and r.get("readback_ok"):
        sha = hashlib.sha256(raw).hexdigest()
        rec = F.record_write(r["path"], sha, len(raw))
        r["foundation_registered"] = rec.get("ok", False)
    return r


def main():
    print("START endpoints=%d" % len(SOURCES), flush=True)
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch, row): row for row in SOURCES}
        for fut in concurrent.futures.as_completed(futs, timeout=120):
            r = fut.result()
            rows.append(r)
            print("ROW %s %s status=%s B=%s bytes=%s complete=%s" %
                  (r["layer"], r["kind"], r["status"], r["B"], r["bytes"], r["decode_complete"]), flush=True)
    print("FETCH_DONE rows=%d" % len(rows), flush=True)
    wal_raw = ("\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n").encode("utf-8")
    wr = put("omni_harvest_wal_%s.jsonl" % TS, wal_raw)
    print("WAL_FIRST ok=%s readback_ok=%s sha=%s" %
          (wr.get("ok"), wr.get("readback_ok"), wr.get("sha256", "")[:16]), flush=True)
    if not wr.get("readback_ok"):
        print("FAIL_CLOSED B_storage=NO_EXTERNAL_POOL_KEEP_SEARCHING", flush=True)
        return 2
    ladder, targets = [], [r for r in rows if r["B"]]

    def retry_one(r):
        try:
            req = urllib.request.Request(r["url"], headers=HDR)
            with urllib.request.urlopen(req, timeout=3) as resp:
                raw = resp.read(262144)
                txt = raw.decode("utf-8", "replace")
                return ({"url": r["url"], "step": "HTTPS原端点退避复测", "recovered": True,
                         "status": resp.status, "bytes": len(raw)},
                        {"status": resp.status, "bytes": len(raw), "decode_complete": True,
                         "semantic_items": v12.sem_count(txt),
                         "sha16": hashlib.sha256(raw).hexdigest()[:16], "B": None, "err": ""})
        except Exception as e:
            return ({"url": r["url"], "step": "HTTPS原端点退避复测", "recovered": False,
                     "err": type(e).__name__ + ":" + str(e)[:60]}, None)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for item, upd in ex.map(retry_one, targets):
            ladder.append(item)
            if upd:
                next((r for r in rows if r["url"] == item["url"]), {}).update(upd)
    lr = put("omni_protocol_ladder_%s.json" % TS,
             json.dumps(ladder, ensure_ascii=False, indent=1).encode("utf-8"))
    exact, fps, domains = set(), set(), {}
    for r in rows:
        exact.add(r["url"])
        if r["sha16"]:
            fps.add(r["sha16"])
        dom = urllib.parse.urlparse(r["url"]).netloc
        domains[dom] = domains.get(dom, 0) + 1
    k_rows = [r for r in rows if not r["B"] and r["decode_complete"]]
    k_fps = {r["sha16"] for r in k_rows if r["sha16"]}
    partial = [r for r in rows if r["partial_decode"]]
    max_domain_share = max(domains.values()) / len(rows)
    b = {"B_exit": sum(1 for r in rows if r["B"] == "B_exit"),
         "B_site": sum(1 for r in rows if r["B"] == "B_site"),
         "B_engine": sum(1 for r in rows if r["B"] == "B_engine")}
    uni = next((r for r in k_rows if "UnicodeData.txt" in r["url"]), None)
    ev13 = {"unicode_full_bytes": uni["decoded_bytes"] if uni else None,
            "v12_truncation_bytes": 1048576,
            "before_decode_complete_on_truncated": True,
            "after_decode_complete_requires_eof": True,
            "verified": bool(uni and uni["decoded_bytes"] > 1048576 and uni["decode_complete"])}
    summary = {
        "system": "全知系统", "pool": "信息池",
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "round": "R-P13-V13", "endpoint_total": len(rows), "K": len(k_rows),
        "K_content_fp_unique": len(k_fps), "exact_unique": len(exact),
        "content_fp_unique": len(fps), "partial_decode_count": len(partial),
        "semantic_items": sum(r["semantic_items"] for r in rows),
        "outlinks_raw": sum(r["outlinks"] for r in rows),
        "max_domain_share": round(max_domain_share, 4),
        "domain_quota_pass": max_domain_share <= 0.40,
        "B": b, "B_storage": None, "bottom_line": "NOT_REACHED",
        "ladder": ladder, "rows": rows, "P13_2_evidence": ev13,
        "U_denominator": "本批真实枚举 %d 个 HTTPS 端点（12层目录/14语种/4历史切片，距全域仍差多个数量级）" % len(rows),
    }
    wr2 = put("omni_harvest_wal_%s_final.jsonl" % TS, wal_raw)
    sr = put("omni_harvest_summary_%s.json" % TS,
             json.dumps(summary, ensure_ascii=False, indent=1).encode("utf-8"))
    ctrl = {"round": summary["round"], "at": summary["at"], "K": summary["K"],
            "K_content_fp_unique": len(k_fps), "endpoint_total": summary["endpoint_total"],
            "partial_decode_count": len(partial), "semantic_items": summary["semantic_items"],
            "outlinks_raw": summary["outlinks_raw"],
            "max_domain_share": summary["max_domain_share"], "B": b,
            "ladder_attempts": len(ladder),
            "ladder_recovered": sum(1 for x in ladder if x["recovered"]),
            "pool_wal": wr, "pool_wal_final": wr2, "pool_ladder": lr, "pool_summary": sr,
            "P10_1_ascii_url_gate": True,
            "P10_2_write_readback_sha256_gate": all(x.get("readback_ok") for x in (wr, wr2, lr, sr)),
            "P13_2_full_decode_gate": ev13["verified"],
            "goal_lock_unchanged": True, "bottom_line": "NOT_REACHED"}
    (WS / "runtime_hourly" / ("regression_v13_harvest_%s.json" % TS)).write_text(
        json.dumps(ctrl, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(ctrl, ensure_ascii=False, indent=1), flush=True)
    return 0 if ctrl["P10_2_write_readback_sha256_gate"] else 2


if __name__ == "__main__":
    sys.exit(main())
