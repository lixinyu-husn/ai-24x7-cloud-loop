# -*- coding: utf-8 -*-
import json, datetime as dt
p = "C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40/runtime_hourly/self_heal_log.jsonl"
ts = dt.datetime.now().isoformat(timespec="seconds")
rows = [
 {"ts": ts, "owner": "P", "id": "P-修复(P10-1)", "evidence": "state/info-pool/lines/line-07/STATE.json B_exit:UnicodeEncodeError",
  "fix": "P_v9->v10 §3 ASCII percent-encode gate", "regression": "中文查询端点HTTP200 P10_1=true"},
 {"ts": ts, "owner": "P", "id": "P-修复(P10-2)", "evidence": "M_v10 M12 vs P_v9 §6.2 写后回读闸门契约漂移",
  "fix": "P_v9->v10 §6.2.1 sha256 readback gate", "regression": "WAL/summary readback_ok=true P10_2=true"},
 {"ts": ts, "owner": "E", "id": "E-修复22", "evidence": "云端line-07 UnicodeEncodeError",
  "fix": "omni_cloud_evolution.fetch_url quote ASCII gate", "regression": "中文原始URL修复前UnicodeEncodeError->修复后HTTP200"},
 {"ts": ts, "owner": "E", "id": "E-修复23", "evidence": "cloud_fusion pull GOAL_LOCK 0/10对齐(INBOX空)",
  "fix": "GOAL_LOCK_SHA256 fallback in cloud engine", "regression": "constant==local GOAL_LOCK sha256 True"},
]
with open(p, "a", encoding="utf-8") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print("LOGGED", len(rows))
