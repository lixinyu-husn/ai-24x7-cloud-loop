"""子进程隔离版外部采集入口：单源硬超时，杜绝慢源拖死全局。"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import omni_external_v2 as E

PROVIDERS = ("arxiv", "github", "hackernews", "gutendex", "baidu_baike", "bilibili")


def run_one(name, queries):
    fn = {
        "arxiv": lambda: E.arxiv_collect(queries),
        "github": lambda: E.github_collect(queries),
        "hackernews": E.hn_collect,
        "gutendex": lambda: E.gutendex_collect(queries),
        "baidu_baike": lambda: E.baidu_baike_collect(queries),
        "bilibili": E.bili_collect,
    }[name]
    units = fn()
    (HERE / ("ext_part_%s.json" % name)).write_text(
        json.dumps(units, ensure_ascii=False), encoding="utf-8")
    print("PART_DONE", name, len(units), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider")
    a = ap.parse_args()
    qfile = HERE / "QUERY_SET.json"
    if a.provider:
        queries = json.loads(qfile.read_text(encoding="utf-8"))["queries"] if qfile.exists() else E.SEED_TOPICS
        run_one(a.provider, queries)
        return
    print("SAFE_START", flush=True)
    rows = E.load_clean()
    print("SAFE_LOADED", len(rows), flush=True)
    q = E.curiosity_queue(rows, limit=50)
    print("SAFE_Q", len(q["queries"]), flush=True)
    queries = [x["entity"] for x in q["queries"]] + E.SEED_TOPICS
    qfile.write_text(json.dumps({"at": q["at"], "queries": queries,
                                 "js_divergence": q["js_divergence_vs_uniform"]},
                                ensure_ascii=False), encoding="utf-8")
    by_provider = {}
    for name in PROVIDERS:
        part = HERE / ("ext_part_%s.json" % name)
        try:
            subprocess.run([sys.executable, "-u", str(Path(__file__).resolve()),
                            "--provider", name], timeout=18, check=True)
            by_provider[name] = json.loads(part.read_text(encoding="utf-8"))
            print("PROVIDER_OK", name, len(by_provider[name]), flush=True)
        except Exception:
            by_provider[name] = []
            print("PROVIDER_FAIL", name, flush=True)
    seen = {r.get("uid") for r in rows}
    accepted = []
    for name, units in by_provider.items():
        for u in units:
            ok, reason, score = E.provenance_check(u)
            if not ok or u["uid"] in seen:
                continue
            seen.add(u["uid"])
            u["density_score"] = score
            accepted.append(u)
    if accepted:
        with E.CLEAN.open("a", encoding="utf-8") as f:
            for u in accepted:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
        with E.STREAM.open("a", encoding="utf-8") as f:
            for u in accepted:
                f.write(json.dumps(u, ensure_ascii=False) + "\n")
    ext = sum(1 for u in accepted if E.is_external(u))
    out = {
        "at": q["at"], "curiosity_entities": len(queries),
        "js_divergence": q["js_divergence_vs_uniform"],
        "provider_counts": {k: len(v) for k, v in by_provider.items()},
        "accepted": len(accepted), "external_accepted": ext,
        "external_new_share": round(ext / max(1, len(accepted)), 4),
        "total_corpus": len(seen),
    }
    E.RECEIPT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("EXTERNAL_V2", json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
