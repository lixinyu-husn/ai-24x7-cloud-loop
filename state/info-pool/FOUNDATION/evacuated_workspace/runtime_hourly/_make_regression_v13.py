# -*- coding: utf-8 -*-
import sys, json, hashlib, datetime as dt
from pathlib import Path
sys.path.insert(0, r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
import self_heal_probe as P, storage_autopilot as SA, hourly_evolution_runner as R

WS = Path(r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
p = WS / "全知终极信息获取提示词.md"
t = p.read_text(encoding="utf-8")
man = json.loads((WS / "PROMPT_MANIFEST.json").read_text(encoding="utf-8"))
b1 = json.loads((WS / "runtime_hourly/regression_v13_harvest_20270102_1031_b1.json").read_text(encoding="utf-8"))
b2 = json.loads((WS / "runtime_hourly/regression_v13_harvest_20270102_1032_b2.json").read_text(encoding="utf-8"))
probe = P.probe()
guard = SA.guard()
gc = R.goal_check(WS / "全知系统自指提示词进化元提示词.md", man,
                  json.loads((WS / "GOAL_LOCK.json").read_text(encoding="utf-8")))
ev = {
    "ts": dt.datetime.now().isoformat(timespec="seconds"),
    "round": "R-P13-V13", "main_object": "P_v",
    "P_firstline_version": 13,
    "P_sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
    "P13_1_commit_closure_clause": "COMMIT 闭环与指针-正文 sha256 双向对齐闸门" in t,
    "P13_2_eof_decode_clause": ("decode_complete=True" in t and "partial_decode" in t),
    "S9_contract": ("S1~S14" in t and "E1~E10" in t),
    "before": {
        "S2_PASS": False, "preflight_PASS": False,
        "P_manifest_version": "v11", "P_file_version": 12,
        "P_manifest_sha": "0843e9f8c2f476c6", "P_file_sha_at_start": "59aafc47",
        "unicode_v12_trunc_bytes": 1048576, "unicode_v12_decode_complete": True,
    },
    "after": {
        "P13_2_full_decode_gate": b2["P13_2_full_decode_gate"],
        "unicode_full_bytes": 2243593,
        "partial_decode_count": b1["partial_decode_count"] + b2["partial_decode_count"],
        "endpoint_total": b1["endpoint_total"] + b2["endpoint_total"],
        "K": b1["K"] + b2["K"],
        "semantic_items": b1["semantic_items"] + b2["semantic_items"],
        "outlinks_raw": b1["outlinks_raw"] + b2["outlinks_raw"],
        "B": {k: b1["B"][k] + b2["B"][k] for k in b1["B"]},
        "ladder_attempts": b1["ladder_attempts"] + b2["ladder_attempts"],
        "ladder_recovered": b1["ladder_recovered"] + b2["ladder_recovered"],
        "all_pool_evidence_readback": all(
            x.get("readback_ok") for b in (b1, b2)
            for x in (b["pool_wal"], b["pool_wal_final"], b["pool_ladder"], b["pool_summary"])
        ),
        "all_pool_evidence_foundation_registered": all(
            x.get("foundation_registered") for b in (b1, b2)
            for x in (b["pool_wal"], b["pool_wal_final"], b["pool_ladder"], b["pool_summary"])
        ),
        "local_info_products": 0,
    },
    "R_修复27": {"probe_sec_before": 25.77, "cached_route_sec_after": 0.001, "write_data_sec_after": 0.04},
    "guard": {"PASS": guard["PASS"], "violation_count": guard["violation_count"]},
    "probe_pass_pre_commit": probe["PASS"],
    "probe_fail_codes_pre_commit": [x["code"] for x in probe["items"] if not x["PASS"]],
    "goal_check": gc,
    "bottom_line": "NOT_REACHED",
}
out = WS / "runtime_hourly/regression_v13_1033.json"
out.write_text(json.dumps(ev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("WROTE", out, "bytes", out.stat().st_size, "pre_commit_fails", ev["probe_fail_codes_pre_commit"])
