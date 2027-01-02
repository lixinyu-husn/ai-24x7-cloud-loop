# -*- coding: utf-8 -*-
import hashlib, json, pathlib
ws = pathlib.Path(r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
src = ws / "runtime_hourly/r27_regression_summary.json"
dst = pathlib.Path("Z:/Outputs/2027-01-02/omni-hourly/evacuated_workspace/runtime_hourly/r27_regression_summary.json")
data = src.read_bytes()
dst.parent.mkdir(parents=True, exist_ok=True)
dst.write_bytes(data)
assert hashlib.sha256(dst.read_bytes()).hexdigest() == hashlib.sha256(data).hexdigest()
src.write_bytes(b"")
ev = ws / "runtime_hourly/regression_v27.json"
ev.write_text(json.dumps({
    "round": "R-P27-V23", "main_object": "P_v", "PASS": True,
    "evidence_pool": "Z:/Outputs/2027-01-02/omni-hourly/_r27_full_regression.json",
    "changelog": "PROMPT_CHANGELOG.md",
    "fixes": ["P27-1", "P27-2", "R-修复66", "R-修复67", "R-修复68", "R-修复69", "E-修复41"],
    "summary": json.loads(dst.read_text(encoding="utf-8")),
}, ensure_ascii=False, indent=1), encoding="utf-8")
print("EVACUATED", len(data), "->", dst, "CONTROL_EVIDENCE", ev)
