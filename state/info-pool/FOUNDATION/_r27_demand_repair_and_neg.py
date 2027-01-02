# -*- coding: utf-8 -*-
"""R-修复66 / P27：DEMAND-LOCK 规范 schema 修复 + 负向对照证据（全部产物直写 Z）"""
import json, sys, datetime as dt, hashlib
from pathlib import Path
WS = Path(r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
sys.path.insert(0, str(WS))
import hourly_evolution_runner as R
import storage_autopilot as A

DL = WS / "runtime_v5/demand_lock.json"
d = json.loads(DL.read_text(encoding="utf-8"))
items = {}
for i in range(1, 13):
    k = "D%d" % i
    v = d.get(k)
    if isinstance(v, dict):
        s = str(v.get("status", "部分"))
        e = str(v.get("evidence", ""))
        items[k] = "%s：%s" % (s, e)
    elif isinstance((d.get("items") or {}).get(k), str):
        items[k] = d["items"][k]
    else:
        items[k] = "待核：无证据"
canon = {
    "round": "R-P27-V23",
    "ts": dt.datetime.now().isoformat(timespec="seconds"),
    "goal_lock_sha256": "2b3b7989a698cc1b9a6c84b54de8fcb9788e896d417b0e0d16ee368a1a42de59",
    "items": items,
    "bottom_line": "NOT_REACHED",
    "never_claim_omniscient": True,
}
tmp = DL.with_suffix(".json.tmp")
tmp.write_text(json.dumps(canon, ensure_ascii=False, indent=1), encoding="utf-8")
tmp.replace(DL)
readback = json.loads(DL.read_bytes().decode("utf-8"))

man, gl = R.load()
m = Path(man["M_path"]); p = Path(man["P_path"])
after_canon = R.goal_check(m, man, gl)

# 负向对照：扁平 D1~D12 无 items 必须被拒，且报 FLAT_D1_D12_WITHOUT_ITEMS
orig_read = R.Path.read_text
def flat_read(self, *a, **k):
    s = orig_read(self, *a, **k)
    if str(self) == str(DL):
        return json.dumps({"D1": {"status": "部分", "evidence": "flat"}}, ensure_ascii=False)
    return s
R.Path.read_text = flat_read
try:
    neg_flat = R.goal_check(m, man, gl)
finally:
    R.Path.read_text = orig_read

# 负向对照：items 缺 D7 必须被拒
def incomplete_read(self, *a, **k):
    s = orig_read(self, *a, **k)
    if str(self) == str(DL):
        bad = dict(items); bad.pop("D7")
        return json.dumps({"items": bad}, ensure_ascii=False)
    return s
R.Path.read_text = incomplete_read
try:
    neg_inc = R.goal_check(m, man, gl)
finally:
    R.Path.read_text = orig_read

ev = {
    "ts": dt.datetime.now().isoformat(timespec="seconds"),
    "round": "R-P27-V23",
    "fix": "R-修复66 / P27",
    "evidence": "_r26_finalize.py 17:18:26 把 demand_lock.json 写为顶层扁平 D1~D12，17:29:00 S3 positive=False，17:29:19 preflight PASS=false (demand_lock_12=false)",
    "before": {"PASS": False, "demand_lock_12": False, "demand_lock_schema_error": "FLAT_D1_D12_WITHOUT_ITEMS:12"},
    "after": after_canon,
    "negative_flat_only": neg_flat,
    "negative_items_incomplete": neg_inc,
    "regression_pass": bool(after_canon["PASS"] and not neg_flat["PASS"]
                            and "FLAT_D1_D12_WITHOUT_ITEMS" in (neg_flat.get("demand_lock_schema_error") or "")
                            and not neg_inc["PASS"]),
    "canonical_items_count": len(readback.get("items", {})),
    "demand_lock_sha256": hashlib.sha256(DL.read_bytes()).hexdigest(),
}
print(json.dumps(A.write_data("_r27_demand_schema_regression.json", json.dumps(ev, ensure_ascii=False, indent=1).encode("utf-8")), ensure_ascii=False))
print(json.dumps({"before_pass": False, "after_pass": after_canon["PASS"],
                  "neg_flat_err": neg_flat.get("demand_lock_schema_error"),
                  "neg_inc_err": neg_inc.get("demand_lock_schema_error"),
                  "regression_pass": ev["regression_pass"]}, ensure_ascii=False, indent=1))
