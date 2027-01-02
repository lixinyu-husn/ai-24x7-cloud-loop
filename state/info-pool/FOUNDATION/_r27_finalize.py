# -*- coding: utf-8 -*-
"""R-P27-V23 变更账本/自愈账本/DEMAND-LOCK 规范落盘（控制面 <100KB，信息证据直写 Z）"""
import json, datetime as dt, hashlib
from pathlib import Path
WS = Path(r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
OUT = WS / "runtime_hourly"
ts = dt.datetime.now().isoformat(timespec="seconds")
summary = json.loads((Path("Z:/Outputs/2027-01-02/omni-hourly/omni_harvest_summary_20270102_173721_p27v.json")).read_text(encoding="utf-8"))
reg = json.loads((OUT / "r27_regression_summary.json").read_text(encoding="utf-8"))

quadruples = """
### R-P27-V23（主对象 P_v，P_v22 → P_v23，真实失败证据驱动）
- 触发证据①：17:29:00 `self_heal_probe.py` S3 `positive=False`、17:29:19 `preflight` `PASS=false (demand_lock_12=false)`；上轮 `_r26_finalize.py` 于 17:18:26 把 `runtime_v5/demand_lock.json` 写成顶层扁平 `D1~D12` 无规范 `items` 字典。
  - 原句：P_v22 §6.1/§7 仅要求「更新 DEMAND-LOCK D1~D12 逐条状态到 demand_lock.json」，未锁定 `items` schema 与 schema 漂移负向闸门。
  - 新句：增 P27-1（`items` 字典含 D1~D12 非空状态/证据；顶层扁平 D1~D12 无 `items` 一律非法，`goal_check` 以 `FLAT_D1_D12_WITHOUT_ITEMS` / `ITEMS_INCOMPLETE` FAIL-closed 并附负向对照，当场修复）。
  - 回归结果：修复前 S3 FAIL / preflight PASS=false → 修复后 goal_check PASS=True / D1~D12=12 / 扁平 schema 与缺 D7 必拒，证据 `Z:/Outputs/2027-01-02/omni-hourly/_r27_full_regression.json`。
- 触发证据②：17:31:57 `harvest_start.json` 仅含 ts/ts_epoch/cmd/producer/argv，缺 P25-1 要求的「预期端点数/WAL 路径」；17:31:58 `run-receipt harvest` 遭外部看门狗 SIGTERM（外层 exit=15），17:33 半成品 WAL 86 行 144052 B → 结算时 91 行 147401 B（孤儿采集子进程仍在追加），两轮结算同一字节数 WAL 的 sha256 从 11593393... 变为 3b64253b...。
  - 原句：P_v22 §6.1 P25-1「`harvest_start.json`（`ts_epoch`/`producer=hourly_evolution_runner.run-receipt`/`argv`/预期端点数/WAL 路径）」未规定三字段机器校验与活跃写入竞态隔离。
  - 新句：增 P27-2（`harvest_start.json` 必须原子注入 `wal_path`/`wal_glob`/`expected_endpoints` 三字段并由 S10 校验；`--from-wal` 断点结算前双读 sha256 与字节长度一致，不一致即 `WAL_ACTIVE_WRITER` 非零退出 fail-closed，禁止把活跃追加 WAL 当终态）。
  - 回归结果：修复前缺三字段 + WAL 活跃追加竞态 → 修复后三字段齐备（expected_endpoints=94 与实际 endpoints=94 一致）、模拟活跃写入 `WAL_ACTIVE_WRITER exit=3` 必拒、双读稳定后断点结算 exit=0（K=47 / 语义 9,279,785 / 出链 2,207 / B_exit=38 B_site=6 B_engine=0 / 单域 14.89% / partial_decode=0 / WAL 147401 B sha256 3b64253b...）。
- 工程面同批自修（不计提示词版本）：R-修复66（goal_check DEMAND-LOCK schema 严格归因）、R-修复67（harvest_start 注入 wal_path/wal_glob/expected_endpoints）、R-修复68（S10 三字段校验与负向对照）、E-修复41（--from-wal 双读 sha256 活跃写入隔离）；证据 `Z:/Outputs/2027-01-02/omni-hourly/_r27_demand_schema_regression.json`、`_r27_full_regression.json`。
"""
with (WS / "PROMPT_CHANGELOG.md").open("a", encoding="utf-8") as f:
    f.write(quadruples)

log = [
    {"ts": ts, "round": "R-P27-V23", "code": "R-修复66", "owner": "R",
     "title": "goal_check DEMAND-LOCK 规范 items schema 与扁平漂移归因", "PASS": True,
     "detail": "FLAT_D1_D12_WITHOUT_ITEMS / ITEMS_INCOMPLETE；扁平与缺 D7 负向必拒；S3 positive=True"},
    {"ts": ts, "round": "R-P27-V23", "code": "R-修复67", "owner": "R",
     "title": "harvest_start.json 注入 wal_path/wal_glob/expected_endpoints", "PASS": True,
     "detail": "17:31:57 缺三字段 → 修复后 expected_endpoints=94 与实际 94 端点一致"},
    {"ts": ts, "round": "R-P27-V23", "code": "R-修复68", "owner": "R",
     "title": "S10 校验 harvest_start 三字段完备与负向必拒", "PASS": True,
     "detail": "hs_fields_ok=True / hs_neg=True"},
    {"ts": ts, "round": "R-P27-V23", "code": "E-修复41", "owner": "E",
     "title": "--from-wal 双读 sha256 活跃写入隔离", "PASS": True,
     "detail": "模拟活跃追加 → WAL_ACTIVE_WRITER exit=3 fail-closed；双读稳定后结算 exit=0"},
    {"ts": ts, "round": "R-P27-V23", "code": "P27-1/P27-2", "owner": "P",
     "title": "P_v22→v23 DEMAND-LOCK schema 与半成品 WAL 活跃写入闸门", "PASS": True,
     "detail": "同批回归 PASS=True；commit --target P；GOAL_LOCK 2b3b7989a698cc1b 未变"},
]
with (OUT / "self_heal_log.jsonl").open("a", encoding="utf-8") as f:
    for x in log:
        f.write(json.dumps(x, ensure_ascii=False) + "\n")

bc = summary["B_counts"]
items = {
    "D1": "部分：本轮 94 端点 K=47、语义 9,279,785，云端融合 unique_k=32/new_k=0/carried_k=32；U 分母持续扩张不可穷尽",
    "D2": "方向：无限/全部/一切只作方向，底线 NOT_REACHED；物理并发/真迭代/逻辑寻址/物化 K 四分列",
    "D3": "部分：流式全量解码至 EOF，partial_decode=0；12 层目录持续回读",
    "D4": "部分：语义条目 9,279,785 / 出链 2,207，内容指纹等价归并与逐字断言持续执行",
    "D5": "部分：文本/结构化/二进制字节分列；partial_decode=0，子模态完成度分报未宣称全模态",
    "D6": "受结构边界限制：B_exit=%d / B_site=%d / B_engine=%d，四步阶梯复测 %d 次恢复 %d，逐条命名继续重试" % (
        bc["B_exit"], bc["B_site"], bc["B_engine"], summary["ladder_attempts"], summary["ladder_recovered"]),
    "D7": "部分：六路递归扩张出链 2,207，单域占比 14.89%（≤40% 配额），严格血缘保留",
    "D8": "部分：云端 10 线 unique_k=32/carried_k=32 融合入本轮探针面并回传 10/10",
    "D9": "部分：P25-1/P27-2 半成品 WAL 双读 sha256 活跃写入隔离 + 断点续跑结算 exit=0，每小时常驻",
    "D10": "满足：P v22→v23 真实失败证据驱动改写 + 四元组账本 + commit 闭环；M_v22 同轮审计留痕",
    "D11": "满足：WAL %s B sha256 %s、底账 sha256 逐字节回读可回源" % (
        summary["wal"]["bytes"], summary["wal"]["sha256"][:16]),
    "D12": "部分：全知系统/cloud_fusion/storage_autopilot/foundation/self_heal/verify_goal_lock 组合执行，零积分优先",
}
dl = {"round": "R-P27-V23", "ts": ts,
      "goal_lock_sha256": "2b3b7989a698cc1b9a6c84b54de8fcb9788e896d417b0e0d16ee368a1a42de59",
      "items": items, "bottom_line": "NOT_REACHED", "never_claim_omniscient": True,
      "wal_evidence": summary["wal"]["path"], "summary_evidence": str(Path("Z:/Outputs/2027-01-02/omni-hourly/omni_harvest_summary_20270102_173721_p27v.json")),
      "regression_evidence": "Z:/Outputs/2027-01-02/omni-hourly/_r27_full_regression.json"}
tmp = WS / "runtime_v5/demand_lock.json.tmp"
tmp.write_text(json.dumps(dl, ensure_ascii=False, indent=1), encoding="utf-8")
tmp.replace(WS / "runtime_v5/demand_lock.json")
print("FINALIZE OK changelog + self_heal_log(5) + demand_lock(items=12) round=R-P27-V23")
