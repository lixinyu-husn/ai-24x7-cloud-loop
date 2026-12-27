#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨会话激活（Cross-Session Activation）· 本地 + 云端同源

老大 2026-12-27 23:29 定死：
  - 某个会话运行失败/出问题导致中断时，可以直接新开一个会话；
  - 新会话激活那一个或者多个因问题而中断的对话，续跑其永无止境任务。

用法（新会话第一句即可执行）：
  python cross_session_activate.py --new-session WB-NEW-001 --activate-all
  python cross_session_activate.py --new-session WB-NEW-002 --activate S-1 S-2
  python cross_session_activate.py --report
  python cross_session_activate.py --simulate-failure S-TEST-1 --reason "runtime crash" --tasks ENDLESS-XXX
  python cross_session_activate.py --auto-heal            # 本地/云端守护自动续命，不还原云端成果

红线：零积分、不调用付费模型、不碰 WB 进程、不自动同步云成果回本机。
"""
import argparse
import datetime as dt
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endless_task_engine as ete

ROOT = Path(__file__).resolve().parent
SSESS = ROOT / "state" / "sessions"
SSESS.mkdir(parents=True, exist_ok=True)
SOURCES = ete.SOURCES


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def sess_path(source):
    return SSESS / f"SESSIONS-{source}.json"


def load_sessions(source):
    return ete.read_json(sess_path(source), {"sessions": {}}).setdefault("sessions", {})


def save_sessions(source, data):
    ete.write_json(sess_path(source), {"sessions": data, "updated_at": utc_now()})


def register_session(sid, source="local", status="active", task_ids=None, note=None):
    d = load_sessions(source)
    d[sid] = {
        "session_id": sid, "source": source, "status": status,
        "created_at": d.get(sid, {}).get("created_at", utc_now()),
        "last_heartbeat": utc_now(), "task_ids": task_ids or [],
        "note": note, "interrupt_reason": None, "activated_by": None,
        "activations": int(d.get(sid, {}).get("activations", 0)),
    }
    save_sessions(source, d)
    return d[sid]


def mark_failure(sid, reason, task_ids=None, source="local"):
    """会话失败登记：写入中断会话台账 + 关联任务中断记录，等待跨会话激活。"""
    d = load_sessions(source)
    rec = d.get(sid, {})
    rec.update({
        "session_id": sid, "source": source, "status": "interrupted",
        "interrupt_reason": reason, "last_heartbeat": utc_now(),
        "task_ids": task_ids or rec.get("task_ids", []),
        "activated_by": None, "activations": int(rec.get("activations", 0)),
    })
    d[sid] = rec
    save_sessions(source, d)
    tasks = ete.load_tasks()
    hb = ete.load_heartbeat(source)
    for tid in rec["task_ids"]:
        t = tasks.get(tid)
        if t:
            t["status"] = "interrupted"
            ete.save_task(t.get("effective_source", source), t)
            hb[tid] = {"status": "interrupted", "round": t.get("round", 0),
                       "last_beat": utc_now(), "source": source, "error": reason[:300]}
            ete.mark_interrupted(source, tid, "session_failure:" + reason[:150], t, sid)
    ete.save_heartbeat(source, hb)
    return rec


def interrupted_sessions():
    out = {}
    for s in SOURCES:
        for sid, rec in load_sessions(s).items():
            if rec.get("status") == "interrupted":
                out[sid] = dict(rec, effective_source=s)
    # 合并任务级中断孤儿（没有会话记录但有任务中断）
    for tid, rec in ete.all_interrupted().items():
        sid = rec.get("session_id")
        sess_active = any(load_sessions(s).get(sid, {}).get("status") == "active" for s in SOURCES)
        if sid and sid not in out and not sess_active:
            out[sid] = {"session_id": sid, "status": "interrupted",
                        "effective_source": rec["source"], "task_ids": [tid],
                        "interrupt_reason": rec.get("reason"), "orphan_task": True}
    return out


def activate(targets, new_session_id, scope="all", run_round=True):
    """激活一个或者多个中断会话与关联任务，重建心跳并续跑。"""
    all_int = interrupted_sessions()
    if targets == ["ALL"]:
        picked = list(all_int.keys())
    else:
        picked = [t for t in targets if t in all_int]
    unknown = [t for t in targets if t != "ALL" and t not in all_int]
    activated = []
    touched_tasks = set()
    for sid in picked:
        rec = all_int[sid]
        srcs = [rec.get("effective_source", "local")] if scope != "all" else list(SOURCES)
        for s in srcs:
            d = load_sessions(s)
            if sid in d and d[sid].get("status") == "interrupted":
                d[sid].update({
                    "status": "active", "activated_by": new_session_id,
                    "activations": int(d[sid].get("activations", 0)) + 1,
                    "last_heartbeat": utc_now(), "interrupt_reason": None,
                })
                save_sessions(s, d)
            hb = ete.load_heartbeat(s)
            changed = False
            for tid in rec.get("task_ids", []):
                tasks = ete.load_tasks()
                t = tasks.get(tid)
                if t:
                    owner = t.get("effective_source", s)
                    t["status"] = "active"
                    ete.save_task(owner, t)
                    # 中断登记可能来自另一 source，双清避免孤儿残留
                    ete.clear_interrupted("local", tid)
                    ete.clear_interrupted("cloud", tid)
                    hb[tid] = {"status": "active", "round": t.get("round", 0),
                               "last_beat": utc_now(), "last_ok": utc_now(),
                               "source": s, "error": None,
                               "owner_session": new_session_id}
                    touched_tasks.add(tid)
                    changed = True
            if changed:
                ete.save_heartbeat(s, hb)
        activated.append({
            "session_id": sid, "reason": rec.get("interrupt_reason"),
            "task_ids": rec.get("task_ids", []), "source": rec.get("effective_source"),
            "activated_by": new_session_id, "at": utc_now(),
        })
    run_result = None
    if run_round and activated:
        run_result = ete.run_once(source="local", session_id=new_session_id)
        # 云端中断任务由云端 workflow 每 10 分钟续跑；本地实时上云会把恢复状态推云端
    receipt = {
        "status": "ok" if activated and not unknown else ("noop" if not activated else "partial"),
        "new_session_id": new_session_id, "at": utc_now(),
        "requested": targets, "activated_sessions": activated,
        "unknown_sessions": unknown, "touched_tasks": sorted(touched_tasks),
        "run_after_activation": run_result,
        "remaining_interrupted": interrupted_sessions(),
        "wb_credit_touched": False, "paid_model_touched": False,
        "cloud_result_auto_restored": False,
    }
    ete.write_json(SSESS / "ACTIVATION-RECEIPT.json", receipt)
    ete.write_json(ROOT / "_state" / "ACTIVATION-RECEIPT.json", receipt)
    tasks = ete.load_tasks()
    lines = [
        "# 跨会话激活回执", "",
        f"- 新会话：`{new_session_id}`｜时间：{receipt['at']}",
        f"- 激活中断会话：{len(activated)} 个｜关联任务：{len(touched_tasks)} 个｜未知：{len(unknown)}",
        "", "## 续跑目标（永无止境，不直接交付）", "",
    ]
    for tid in sorted(touched_tasks):
        t = tasks.get(tid, {})
        lines.append(f"- `{tid}`｜round={t.get('round')}｜max_rounds=0｜goal: {t.get('goal')}")
    lines += ["", "## 已激活中断会话", ""]
    for a in activated:
        lines.append(f"- `{a['session_id']}` ← 原因 `{a['reason']}`｜任务 {a['task_ids']}｜由 `{new_session_id}` 激活")
    (SSESS / "ACTIVATION-PACK.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return receipt


def report():
    return {
        "at": utc_now(),
        "sessions": {s: load_sessions(s) for s in SOURCES},
        "interrupted_sessions": interrupted_sessions(),
        "interrupted_tasks": ete.all_interrupted(),
        "endless_tasks": ete.load_tasks(),
        "last_runs": {s: ete.read_json(ete.STATE / f"LAST-RUN-{s}.json", {}) for s in SOURCES},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new-session", help="新会话 ID（不填自动生成）")
    ap.add_argument("--activate", nargs="*", help="要激活的一个或多个中断会话 ID；ALL 表示全部")
    ap.add_argument("--activate-all", action="store_true")
    ap.add_argument("--scope", choices=["local", "cloud", "all"], default="all")
    ap.add_argument("--no-run", action="store_true", help="激活后不立即跑一轮")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--auto-heal", action="store_true", help="守护自动续命中断任务")
    ap.add_argument("--simulate-failure", help="登记一个中断会话用于实测")
    ap.add_argument("--reason", default="simulated runtime failure")
    ap.add_argument("--tasks", nargs="*", default=[])
    a = ap.parse_args()
    if a.simulate_failure:
        r = mark_failure(a.simulate_failure, a.reason, a.tasks, source="local")
        print(json.dumps({"failure_registered": r}, ensure_ascii=False))
        return 0
    if a.report:
        print(json.dumps(report(), ensure_ascii=False, indent=2))
        return 0
    if a.auto_heal:
        int_tasks = ete.all_interrupted()
        r = activate(list(int_tasks.keys()), "AUTO-HEAL-GUARD", scope="all", run_round=True) if int_tasks else {
            "status": "noop", "interrupted": 0, "at": utc_now()}
        print(json.dumps(r, ensure_ascii=False))
        return 0
    sid = a.new_session or ("WB-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                            + "-" + uuid.uuid4().hex[:4].upper())
    register_session(sid, source="local", status="active")
    targets = ["ALL"] if a.activate_all else (a.activate or [])
    if targets:
        r = activate(targets, sid, scope=a.scope, run_round=not a.no_run)
    else:
        r = {"status": "registered_only", "new_session_id": sid,
             "interrupted_sessions": interrupted_sessions(), "at": utc_now()}
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
