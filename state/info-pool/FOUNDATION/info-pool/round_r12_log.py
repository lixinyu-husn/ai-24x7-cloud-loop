# -*- coding: utf-8 -*-
import json, time
from pathlib import Path
H = Path("C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
e = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "round": "R-M12-V12", "owner": "R",
     "code": "R-修复33", "item": "S13/S14 同轮新鲜度绑定 storage_discovery.json",
     "before": "23:41 check exit=127 后 S13/S14 凭23:37旧摘要 PASS",
     "after": "round_bound=True 当前轮 PASS / 模拟旧摘要 round_bound=False",
     "regression": "S1~S14 PASS S2 PASS guard violations=0"}
with (H / "runtime_hourly/self_heal_log.jsonl").open("a", encoding="utf-8") as f:
    f.write(json.dumps(e, ensure_ascii=False) + "\n")
m = Path("C:/Users/mzy/WorkBuddy/automation-2027-01-01-18-11-12/.workbuddy/memory/automations/12071f49-a3db-4523-9e16-294b99ebf8a5/memory.md")
m.parent.mkdir(parents=True, exist_ok=True)
entry = (
    "\n## 2027-01-01 23:39–23:50（R-M12-V12）\n"
    "- 读到 M v11 / P v11，轮转建议主对象 M_v；融合 pull unique_k=0/goal_aligned=1/10/B_exit=1；A1~A3 PASS。\n"
    "- Z: WebDAV 挂载抖动致 foundation check exit=127、discover 与采集驱动各一次 exit=15；检出 S13/S14 7200s 静态窗口用陈旧摘要假阴性。\n"
    "- 真实采集 22 端点：K=11、语义 715、出链 137、B_exit=10/B_site=1/B_engine=0；WAL/summary 直写 Z: 回读一致，本机 0 条。\n"
    "- 主对象 M_v v11→v12 新增 M14 同轮新鲜度与异常退出闸门；R-修复33 绑定 S13/S14 到本轮 discover 时间戳；同批回归 S1~S14 全绿，commit --target M 成功，下一轮加载 M v12 / P v11、建议 P_v。\n"
    "- --push 13/13、--check 10/10 对齐；云端 watchdog_healthy=0、物化 K=0 留作下轮最高杠杆。GOAL_LOCK 指纹未变。\n"
)
with m.open("a", encoding="utf-8") as f:
    f.write(entry)
print("LOG_OK")
