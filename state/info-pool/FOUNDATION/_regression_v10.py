# -*- coding: utf-8 -*-
import json, sys
from pathlib import Path
WS = Path("C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
sys.path.insert(0, str(WS))
import hourly_evolution_runner as R
import self_heal_probe as P
import storage_autopilot as SA
man, gl = R.load()
m, p = Path(man["M_path"]), Path(man["P_path"])
txt = p.read_text(encoding="utf-8")
res = P.probe()
g = SA.guard()
out = {
    "at": P.dt.datetime.now().isoformat(timespec="seconds"),
    "P_version_header": R.ver(p),
    "P10_1_gate": "请求 URL 纯 ASCII 编码闸门（P10-1）" in txt,
    "P10_2_gate": "写后逐字节回读与 sha256 闸门（P10-2" in txt,
    "goal_check": R.goal_check(m, man, gl),
    "probe_PASS": res["PASS"],
    "probe_fails": [x["code"] for x in res["items"] if not x["PASS"]],
    "guard_PASS": g["PASS"],
    "guard_violations": g["violation_count"],
}
out["PASS"] = (out["P_version_header"] == 10 and out["P10_1_gate"] and
               out["P10_2_gate"] and out["goal_check"]["PASS"] and
               out["probe_PASS"] and out["guard_PASS"])
(WS / "runtime_hourly/regression_v10_2226.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
sys.exit(0 if out["PASS"] else 2)
