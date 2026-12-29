"""全知质变改造总控：好奇心派单 → 外部真采集 → 写时门控 → 活图谱 → 三层索引 → 纠错 → KPI。
每轮确定性执行，零推理消耗；产出全部落 Z 盘并可由常驻环调度。
"""
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from omni_upgrade_core import (OUT, conflict_scan, build_graph, build_index,
                               curiosity_queue, load_clean, utc)

PY = "C:/Python315/python.exe"
EXT = OUT / "omni_external_v2_safe.py"
RECEIPT = OUT / "UPGRADE_RECEIPT.json"
KPI = OUT / "QUALITY_KPI.json"
POLICY = OUT / "WRITE_GATE_POLICY.json"


def main():
    t0 = time.time()
    print("STEP_LOAD", flush=True)
    rows = load_clean()
    q = curiosity_queue(rows, limit=50)
    (OUT / "CURIOSITY_QUEUE.json").write_text(json.dumps(q, ensure_ascii=False, indent=2), encoding="utf-8")

    # 外部真信息采集（带完整 provenance 与写时门控）
    print("STEP_EXTERNAL", flush=True)
    r = subprocess.run([PY, "-u", str(EXT)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=240)
    ext = {}
    try:
        ext = json.loads((OUT / "EXTERNAL_V2_RECEIPT.json").read_text(encoding="utf-8"))
    except Exception:
        ext = {"accepted": 0, "external_new_share": 0}

    rows2 = load_clean()
    print("STEP_GRAPH", flush=True)
    graph = build_graph(rows2, max_rows=1500)
    (OUT / "ACTIVE_GRAPH.json").write_text(json.dumps(graph, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("STEP_INDEX", flush=True)
    idx = build_index(rows2)
    (OUT / "LAYERED_INDEX.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    conflicts = conflict_scan(rows2)

    # 写时门控硬配额
    prev = {}
    try:
        prev = json.loads(POLICY.read_text(encoding="utf-8"))
    except Exception:
        pass
    policy = dict(prev)
    policy.update({
        "at": utc(), "external_new_min_share": prev.get("external_new_min_share", 0.60),
        "emergent_new_max_share": round(1.0 - prev.get("external_new_min_share", 0.60), 2),
        "mandatory_provenance_fields": ["url", "fetched_at", "sha256", "confidence"],
        "density_min": 0.30, "conflict_action": "quarantine_negative_sample",
        "kpi_shift": "条数 → 外部占比/通道可达/多跳命中/信息增益/检索P95/纠错率",
    })
    POLICY.write_text(json.dumps(policy, ensure_ascii=False, indent=2), encoding="utf-8")

    kpi = {
        "at": utc(),
        "corpus": len(rows2),
        "external_new_share": ext.get("external_new_share"),
        "external_new_count": ext.get("accepted"),
        "external_share_policy": policy["external_new_min_share"],
        "external_share_gate_pass": bool(ext.get("external_new_share", 0) >= 0.60),
        "js_divergence_vs_uniform": q["js_divergence_vs_uniform"],
        "curiosity_queries": len(q["queries"]),
        "graph_nodes": len(graph["nodes"]),
        "graph_edges": len(graph["edges"]),
        "multihop_questions": len(graph["multihop_questions"]),
        "index_L0_atoms": idx["L0"]["total_atoms"],
        "index_L1_entities": len(idx["L1"]),
        "index_query_p95_ms": idx["query_p95_ms"],
        "index_query_hit_rate": idx["query_hit_rate"],
        "conflicts_quarantined": len(conflicts),
        "build_sec": round(time.time() - t0, 2),
    }
    KPI.write_text(json.dumps(kpi, ensure_ascii=False, indent=2), encoding="utf-8")
    RECEIPT.write_text(json.dumps({"at": utc(), "rc": r.returncode, "kpi": kpi,
                                   "external_receipt": ext}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("UPGRADE_KPI", json.dumps(kpi, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
