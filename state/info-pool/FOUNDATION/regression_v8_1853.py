# -*- coding: utf-8 -*-
"""M_v v8 同批回归：修复前(v7备份) → 修复后(v8) 契约自检 + 目标锁 + 探针 + 零本机落盘"""
import sys, json, re, hashlib, datetime as dt
from pathlib import Path
WS = Path(r"C:/Users/mzy/WorkBuddy/2027-01-01-17-08-40")
sys.path.insert(0, str(WS))
import hourly_evolution_runner as R
import self_heal_probe as SP
import storage_autopilot as SA

bak = WS / "全知系统自指提示词进化元提示词.md.bak-v7-20270101_185101"
cur = WS / "全知系统自指提示词进化元提示词.md"
bt, ct = bak.read_text(encoding="utf-8"), cur.read_text(encoding="utf-8")

def checks(t):
    return {
        "firstline_v7": t.splitlines()[0].startswith("# 全知系统 · 自指提示词进化元提示词 v7"),
        "s_range_v7_only": ("S1~S10：入口文件" in t),
        "s12_declared_1_2": ("S12 零本机落盘" in t and "S11 每轮存储自发现" in t),
        "no_local_report_clause": ("每轮报告、JSONL、回归脚本、元执行日志" not in t),
        "info_control_split": ("信息/控制两面分列" in t),
        "no_evolution_excuse": ("宁可报 `NO_EVOLUTION`" not in t and "禁止以 `NO_EVOLUTION` 作为可交付结论" in t),
        "guard_in_step05": ("discover/route/guard" in t),
        "e7_s12": ("E7 接力器与自愈探针" in t and "**S1~S12**" in t),
    }

before, after = checks(bt), checks(ct)
probe = SP.probe()
guard = SA.guard()
pre_rc = R.preflight()
pre = json.loads((WS / "runtime_hourly/preflight.json").read_text(encoding="utf-8"))
gcheck = R.goal_check(cur, R.load()[0], R.load()[1])
res = {
 "ts": dt.datetime.now().isoformat(timespec="seconds"),
 "main_object": "M_v",
 "version": "v7 -> v8",
 "same_batch": "24端点真实采集(omni_harvest_summary_20270101_1847.json) + self_heal_probe S1~S12 + guard + preflight",
 "before_v7": before,
 "after_v8": after,
 "before_PASS_count": sum(before.values()),
 "after_PASS_count": sum(after.values()),
 "probe_PASS": probe["PASS"],
 "probe_fail_count": probe["fail_count"],
 "probe_S9": [x for x in probe["items"] if x["code"]=="S9"][0],
 "guard_PASS": guard["PASS"],
 "local_violations": guard["violation_count"],
 "preflight_PASS": pre["PASS"],
 "goal_check_PASS": gcheck["PASS"],
 "goal_lock_sha256": gcheck["goal_lock_sha256"],
 "M_sha256": hashlib.sha256(cur.read_bytes()).hexdigest(),
 "P_sha256_unchanged": hashlib.sha256(Path(R.load()[0]["P_path"]).read_bytes()).hexdigest() == R.load()[0]["P_sha256"],
 "external_evidence": [
  "Z:/Outputs/2027-01-01/omni-hourly/omni_harvest_wal_20270101_1847.jsonl",
  "Z:/Outputs/2027-01-01/omni-hourly/omni_harvest_summary_20270101_1847.json",
  "Z:/Outputs/2027-01-01/omni-hourly/omni_protocol_ladder_20270101_1847.json"],
 "P_track_audit_trace": "P_v7 §6.1 仍写 S1~S10，属 P 轨契约留痕；本轮主对象 M_v 锁定，下一轮 P_v 为主对象时按 M_v8 权威口径首修",
 "bottom_line": "NOT_REACHED"
}
(WS / "runtime_hourly/self_heal_after.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
