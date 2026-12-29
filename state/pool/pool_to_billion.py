# -*- coding: utf-8 -*-
"""池 → 1亿集群 语义回注：从语义洁净流挑真信息，经 CAS 原子注入 GLOBAL_KB。"""
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, "D:/DiskExpander/omni-direct")
import omni_direct_driver as D

POOL = Path("Z:/Outputs/2026-12-28/全知统一信息湖自迭代/SEMANTIC_CLEAN.jsonl")
KB_PATH = "state/billion/kb/GLOBAL_KB.json"
LEDGER_PATH = "state/billion/POOL_REINJECT.json"
MAX_BATCH = 40
HAN = re.compile(r"[\u4e00-\u9fff]")
LAT = re.compile(r"[A-Za-z]")


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def meaningful(text):
    if not isinstance(text, str):
        return False
    t = text.strip()
    if not (16 <= len(t) <= 1200):
        return False
    h, l = len(HAN.findall(t)), len(LAT.findall(t))
    if h < 6 and l < 20:
        return False
    if len(set(t)) < max(6, len(t) // 12):
        return False
    return True


def candidates(kb_items):
    seen = set()
    out = []
    if not POOL.exists():
        return out
    with POOL.open(encoding="utf-8") as f:
        for line in f:
            try:
                d = json.loads(line)
            except Exception:
                continue
            uid = str(d.get("uid") or "")
            src = str(d.get("source") or "")
            if not uid or uid in seen or uid in kb_items or src.startswith("omni-1e8"):
                continue
            seen.add(uid)
            if src not in ("external_channel", "llm_emergence", "internal_pool", ""):
                continue
            if not meaningful(d.get("text")):
                continue
            out.append(d)
    return out


def run(batch=MAX_BATCH):
    for attempt in range(5):
        base, btree, blobs = D.snapshot()
        kb = json.loads(D.read_blob(blobs[KB_PATH]).decode("utf-8"))
        items = kb.setdefault("items", {})
        ledger = json.loads(D.read_blob(blobs[LEDGER_PATH]).decode("utf-8")) if LEDGER_PATH in blobs else {"total_injected": 0}
        picked = []
        for d in candidates(items):
            if d["uid"] in ledger.get("injected_uids", []):
                continue
            picked.append(d)
            if len(picked) >= batch:
                break
        if not picked:
            print("POOL_REINJECT no_new_semantic_items", flush=True)
            return {"injected": 0}
        version = kb.get("version") or "v1.0.0"
        for d in picked:
            items[d["uid"]] = {
                "uid": d["uid"], "source": "pool:" + (d.get("source") or "unified_lake"),
                "title": d.get("title", ""), "text": d["text"],
                "url": d.get("url", ""), "domain": d.get("domain", "通用"),
                "operator": d.get("operator", d.get("op", "scan")),
                "perspective": "语义洁净流", "base_version": version,
                "injected_from_pool": True, "at": utc(),
            }
        kb["updated_at"] = utc()
        ledger.update({
            "status": "alive", "at": utc(), "direction": "pool->billion",
            "total_injected": int(ledger.get("total_injected", 0)) + len(picked),
            "last_batch": len(picked), "last_version": version,
            "injected_uids": (ledger.get("injected_uids", []) + [d["uid"] for d in picked])[-4000:],
        })
        changes = [
            (KB_PATH, json.dumps(kb, ensure_ascii=False, indent=2).encode("utf-8")),
            (LEDGER_PATH, json.dumps(ledger, ensure_ascii=False, indent=2).encode("utf-8")),
        ]
        try:
            sha = D.commit_changes(base, btree, changes,
                                   "omni: pool->billion semantic reinjection %d items" % len(picked))
            ev = {"commit": sha, "injected": len(picked), "kb_items": len(items),
                  "total_injected": ledger["total_injected"]}
            print("POOL_REINJECT", json.dumps(ev, ensure_ascii=False), flush=True)
            return ev
        except RuntimeError as e:
            if ("422" in str(e) or "409" in str(e)) and attempt < 4:
                time.sleep(1.5)
                continue
            raise
    raise RuntimeError("CAS retry exhausted for pool reinjection")


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else MAX_BATCH)
