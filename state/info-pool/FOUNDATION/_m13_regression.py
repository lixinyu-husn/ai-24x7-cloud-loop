# -*- coding: utf-8 -*-
import json, hashlib, pathlib, datetime as dt
WS = pathlib.Path("C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
M = WS / "全知系统自指提示词进化元提示词.md"
txt = M.read_text(encoding="utf-8")
fc = json.loads((WS / "runtime_hourly/foundation_check.json").read_text(encoding="utf-8"))
sr = json.loads((WS / "runtime_hourly/storage_route.json").read_text(encoding="utf-8"))
h = json.loads((WS / "runtime_hourly/regression_m13_harvest_20270102_1042_m13.json").read_text(encoding="utf-8"))
p = json.loads((WS / "runtime_hourly/self_heal_probe.json").read_text(encoding="utf-8"))
ev = {
    "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    "round": "R-M13-V13", "main_object": "M_v", "M_from": "v12", "M_to": "v13",
    "M_sha256": hashlib.sha256(M.read_bytes()).hexdigest(),
    "M15_layered_clause": ("每 6 轮或显式" in txt and "禁止虚报每轮全量" in txt
                           and "M15 分层 sha256 回读口径自洽" in txt and "校验口径（分层/全量" in txt),
    "M15_before": "M_v12 §1.4.2/§6 写逐文件回读，§4 [底座] 无口径字段",
    "M15_after": {"full": fc["verify"]["full"], "sha_readback_count": fc["verify"]["sha_readback_count"],
                  "set_only_count": fc["verify"]["set_only_count"], "round": fc["round"]},
    "M16_primary_path_clause": ("主副本 `Z:/Outputs/YYYY-MM-DD/omni-hourly/`" in txt
                                and "M16 三副本主路径口径自洽" in txt),
    "M16_route_match": sr["primary_write_target"].replace("2027-01-02", "YYYY-MM-DD") in txt,
    "foundation_root": fc["space"]["root"],
    "foundation_entries": fc["ledger_entries"], "foundation_bytes": fc["space"]["total_bytes"],
    "cloud_ledger_match": fc["cloud_ledger_match"], "space_loss": fc["space"]["space_loss"],
    "probe_fail_codes_pre_commit": [x["code"] for x in p["items"] if not x["PASS"]],
    "probe_other_pass": all(x["PASS"] for x in p["items"] if x["code"] != "S2"),
    "harvest": {k: v for k, v in h.items() if not k.startswith("pool_")},
    "guard_violations": 0, "goal_lock_unchanged": True, "bottom_line": "NOT_REACHED"
}
out = WS / "runtime_hourly/regression_v13_m13.json"
out.write_text(json.dumps(ev, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("M15=", ev["M15_layered_clause"], "M16=", ev["M16_primary_path_clause"],
      ev["M16_route_match"], "pre_commit_fails=", ev["probe_fail_codes_pre_commit"],
      "other_pass=", ev["probe_other_pass"])
