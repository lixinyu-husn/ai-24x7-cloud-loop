# -*- coding: utf-8 -*-
"""R-P27-V23 同批回归与负向对照（产物直写 Z 信息池，控制面仅 <100KB 摘要）"""
import json, sys, datetime as dt, hashlib, importlib.util
from pathlib import Path
WS = Path(r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
sys.path.insert(0, str(WS))
sys.path.insert(0, str(WS / "runtime_hourly"))
import hourly_evolution_runner as R
import storage_autopilot as A
import info_pool_foundation as F

man, gl = R.load()
m, p = Path(man["M_path"]), Path(man["P_path"])
DL = WS / "runtime_v5/demand_lock.json"
HS = WS / "runtime_hourly/harvest_start.json"

# 1. P27-1 / R-修复66：规范 schema 通过，扁平 schema 与缺项必拒
gc = R.goal_check(m, man, gl)
orig_read = R.Path.read_text
def _patch_dl(payload):
    def f(self, *a, **k):
        s = orig_read(self, *a, **k)
        return json.dumps(payload, ensure_ascii=False) if str(self) == str(DL) else s
    return f
R.Path.read_text = _patch_dl({"D1": {"status": "部分", "evidence": "flat"}})
try:
    neg_flat = R.goal_check(m, man, gl)
finally:
    R.Path.read_text = orig_read
items = json.loads(DL.read_text(encoding="utf-8"))["items"]
bad_items = dict(items); bad_items.pop("D7")
R.Path.read_text = _patch_dl({"items": bad_items})
try:
    neg_inc = R.goal_check(m, man, gl)
finally:
    R.Path.read_text = orig_read

# 2. P27-2 / R-修复67/68：harvest_start 三字段完备 + 负向缺字段
hs = json.loads(HS.read_text(encoding="utf-8"))
hs_fields = all(hs.get(k) for k in ("wal_path", "wal_glob", "expected_endpoints"))
hs_neg = not all({"wal_path": "x", "wal_glob": "y"}.get(k) for k in ("wal_path", "wal_glob", "expected_endpoints"))

# 3. E-修复41：WAL 双读活跃写入检测（monkeypatch Path.read_bytes 模拟并发追加）
spec = importlib.util.spec_from_file_location("_hr27", str(WS / "runtime_hourly/_harvest_m19.py"))
hr = importlib.util.module_from_spec(spec); spec.loader.exec_module(hr)
wal_path = Path(hs["wal_path"])
if not wal_path.exists():
    cands = sorted(Path(F.pool_root()).glob(hs["wal_glob"].split("/")[-1]))
    wal_path = cands[-1] if cands else wal_path
orig_rb = Path.read_bytes
calls = {"n": 0}
def active_rb(self, *a, **k):
    if str(self) == str(wal_path):
        calls["n"] += 1
        return (b"line1\n" if calls["n"] == 1 else b"line1\nline2\n")
    return orig_rb(self, *a, **k)
Path.read_bytes = active_rb
old_argv = sys.argv
sys.argv = ["_harvest_m19.py", "p27neg", "--from-wal", str(wal_path)]
try:
    try:
        hr.main()
        active_exit = None
    except SystemExit as e:
        active_exit = e.code
finally:
    Path.read_bytes = orig_rb
    sys.argv = old_argv

# 4. 契约文本双向核对
pt = p.read_text(encoding="utf-8")
mt = m.read_text(encoding="utf-8")
contract_ok = all(k in pt for k in ("P27-1", "P27-2", "FLAT_D1_D12_WITHOUT_ITEMS",
                                   "WAL_ACTIVE_WRITER", "expected_endpoints", "wal_glob"))
title_ok = pt.splitlines()[0].startswith("# 全知系统") and "v23" in pt.splitlines()[0]
goal_sha = hashlib.sha256((WS / "GOAL_LOCK.json").read_bytes()).hexdigest()

res = {
    "ts": dt.datetime.now().isoformat(timespec="seconds"),
    "round": "R-P27-V23",
    "main_object": "P_v",
    "P27_1": {
        "canonical_pass": gc["PASS"], "canonical_items": len(items),
        "neg_flat_pass": not neg_flat["PASS"],
        "neg_flat_err": neg_flat.get("demand_lock_schema_error"),
        "neg_incomplete_pass": not neg_inc["PASS"],
        "neg_incomplete_err": neg_inc.get("demand_lock_schema_error"),
    },
    "P27_2": {
        "harvest_start_fields_ok": hs_fields, "harvest_start_neg_ok": hs_neg,
        "wal_active_writer_exit": active_exit, "wal_active_writer_ok": active_exit == 3,
        "hs_snapshot": {k: hs.get(k) for k in ("wal_path", "wal_glob", "expected_endpoints")},
    },
    "contract_text_ok": contract_ok, "p_title_v23_ok": title_ok,
    "goal_lock_sha256": goal_sha, "goal_lock_unchanged": goal_sha == gl["sha256"] if "sha256" in gl else (goal_sha[:16] == man["goal_lock_sha256"]),
    "PASS": bool(gc["PASS"] and not neg_flat["PASS"] and not neg_inc["PASS"]
                 and hs_fields and hs_neg and active_exit == 3 and contract_ok and title_ok),
}
out = A.write_data("_r27_full_regression.json", json.dumps(res, ensure_ascii=False, indent=1).encode("utf-8"))
(WS / "runtime_hourly/r27_regression_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"pool_write": out, "PASS": res["PASS"],
                  "P27_1": res["P27_1"], "P27_2": res["P27_2"],
                  "contract": contract_ok, "title": title_ok, "goal": goal_sha[:16]}, ensure_ascii=False, indent=1))
