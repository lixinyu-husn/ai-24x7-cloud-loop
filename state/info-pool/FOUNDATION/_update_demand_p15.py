# -*- coding: utf-8 -*-
import datetime, json
from pathlib import Path

WS = Path("C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
p = WS / "runtime_v5/demand_lock.json"
d = json.loads(p.read_text(encoding="utf-8"))
d["round"] = "R-P15-V15/M14-V14"
d["ts"] = datetime.datetime.now().isoformat(timespec="seconds")
d["main_object"] = "P_v+M_v(CAS对齐)"
Z = "Z:/Outputs/2027-01-02/omni-hourly/"
s2 = Z + "omni_harvest_summary_20270102_1118_b2.json"
l2 = Z + "omni_protocol_ladder_20270102_1118_b2.json"
ev = "C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40/runtime_hourly/regression_p15_m14_1119.json"
d["items"] = {
    "D1": {"status": "部分：本轮43端点K=17，U分母远未穷尽", "evidence": s2},
    "D2": {"status": "方向锁：永不宣称已达，底线 NOT_REACHED", "evidence": s2},
    "D3": {"status": "部分：按P_v15 12层目录回读，18语种/标准数据/历史切片", "evidence": s2},
    "D4": {"status": "部分：语义条目1356/出链630，因果反事实未穷尽", "evidence": s2},
    "D5": {"status": "部分：UnicodeData.txt 2,243,593B全量真解码通过，全模态未穷尽", "evidence": s2},
    "D6": {"status": "部分：B_exit19/B_site7/B_engine0逐条命名，阶梯27次恢复1项", "evidence": l2},
    "D7": {"status": "部分：出链630，单域占比批次1 0.0909/批次2 0.2857≤0.40", "evidence": s2},
    "D8": {"status": "部分：上轮产出编译本轮种子，ASCII URL闸门P10-1生效", "evidence": ev},
    "D9": {"status": "满足：每小时接力+云端10线24h+自愈闭环；P15-1/M17/R-修复37并发CAS闸门回归通过", "evidence": ev},
    "D10": {"status": "满足：P_v14→v15 与 M_v13→v14 双轨自指与四元组留痕", "evidence": "C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40/PROMPT_CHANGELOG.md"},
    "D11": {"status": "满足：8份WAL/ladder/summary sha256逐字节回读且底座写时入账，本机0条；底账126条目/1,192,435B三副本一致", "evidence": ev},
    "D12": {"status": "部分：组合全知skill/引擎，零积分优先，未穷尽", "evidence": s2},
}
d["bottom_line"] = "NOT_REACHED"
p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
log = WS / "runtime_hourly/self_heal_log.jsonl"
rows = [
    {"owner": "P", "fix": "P15-1 并发实例CAS提交闸门", "evidence": "S2 FAIL 11:14:27 + P v14 并发 commit 11:17:49", "regression": "P v15 commit PASS/S2 PASS"},
    {"owner": "M", "fix": "M17 并发实例CAS提交闸门", "evidence": "同一控制面多实例争抢 MANIFEST", "regression": "M v14 commit PASS/preflight PASS"},
    {"owner": "R", "fix": "R-修复37 _WinMutex + MANIFEST字节级CAS + 提交后回读", "evidence": "negative test REJECT CONCURRENT_MANIFEST_MUTATION return=2", "regression": "S1~S14 PASS / guard 0 violations"},
]
with open(log, "a", encoding="utf-8") as f:
    for r in rows:
        r["ts"] = datetime.datetime.now().isoformat(timespec="seconds")
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print("DEMAND_LOCK & SELF_HEAL_LOG updated")
