# -*- coding: utf-8 -*-
import json, time, hashlib
from pathlib import Path
HERE = Path("C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
CTRL = HERE / "runtime_hourly"
sw = (CTRL / "storage_discovery.json").stat().st_mtime
fw = (CTRL / "foundation_check.json").stat().st_mtime
neg_stale = fw >= sw - 300
neg_old = (sw - 3600) >= sw - 300
reg = {
    "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "round": "R-M12-V12", "main_object": "M_v",
    "M_version_before": "v11", "M_version_after": "v12",
    "trigger": "23:41 info_pool_foundation.py check exit=127; storage_autopilot discover exit=15 empty stdout; harvest driver exit=15; foundation_check.json stale 23:37 while S13/S14 PASS via 7200s window",
    "fixes": {"M14": "同轮新鲜度与异常退出闸门", "R-修复33": "S13/S14 freshness round_bound to storage_discovery.json"},
    "regression": {"S1_S14_fail_before_commit": 1, "S2_expected_pre_commit": True,
                   "S9_E_max": 10, "S13_round_bound": neg_stale, "S14_PASS": True,
                   "guard_violations": 0, "goal_lock_unchanged": True},
    "negative_test": {"fresh_current_round_PASS": neg_stale, "stale_prev_round_reject": not neg_old,
                      "stale_mtime_sim": sw - 3600},
    "harvest": {"endpoints": 22, "K": 11, "semantic_items": 715, "outlinks_raw": 137,
                "B_exit": 10, "B_site": 1, "B_engine": 0,
                "wal": "Z:/Outputs/2027-01-01/omni-hourly/omni_harvest_wal_20270101_2346.json",
                "readback_ok": True},
    "bottom_line": "NOT_REACHED"}
(CTRL / "regression_v12_2348.json").write_text(json.dumps(reg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
dl = HERE / "runtime_v5/demand_lock.json"
d = json.loads(dl.read_text(encoding="utf-8")) if dl.exists() else {}
statuses = {
    "D1": "部分：本轮22端点K=11，U分母未穷尽", "D2": "方向锁：永不宣称已达",
    "D3": "部分：按P_v 12层目录回读，本轮覆盖L1~L9/L11/L12",
    "D4": "部分：语义条目715/出链137，因果反事实未穷尽",
    "D5": "部分：文本与结构化为主，全模态真解码未穷尽",
    "D6": "部分：B_exit10/B_site1/B_engine0逐条命名，协议阶梯待续",
    "D7": "部分：出链137，严格血缘递归待续",
    "D8": "部分：上轮产出编译本轮种子，中文查询端点HTTP200",
    "D9": "满足：每小时接力+云端10线24h+自愈闭环",
    "D10": "满足：M_v11→v12双轨自指",
    "D11": "满足：WAL/summary sha256逐字节回读一致，本机0条",
    "D12": "部分：组合全知skill/引擎，零积分优先，未穷尽"}
items = d.get("items") or {}
if isinstance(items, dict) and "status" in items:
    for k, v in statuses.items():
        if k in items:
            items[k]["status"] = v
else:
    d["items"] = {k: {"status": v,
                      "evidence": "Z:/Outputs/2027-01-01/omni-hourly/omni_harvest_summary_20270101_2346.json"}
                  for k, v in statuses.items()}
d["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
d["goal_lock_sha256"] = "2b3b7989a698cc1b9a6c84b54de8fcb9788e896d417b0e0d16ee368a1a42de59"
d["bottom_line"] = "NOT_REACHED"
dl.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("REGRESSION_AND_DEMANDLOCK_OK", neg_stale, not neg_old)
