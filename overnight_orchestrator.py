#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""24x7 云端自治编排器（本地 + 云端同源）· 永久运行直到老大明确删除

老大 2026-12-28 00:16 定死：五条任务一整晚一直跑到早上不许停；云上不死；
所有任务自己调用资源；有保活盯着；利用全知系统。
老大 2026-12-28 21:13 再次定死：持续任务只要没下令删除就必须 24 小时一直跑，
不是跑完一轮就停；多个三角形保活系统必须保活这些云上项目。

红线（全轮持续有效）：
  - 信息第一性：每轮先查家底/权威源/全量信息，穷举不抽样，沉淀可复用信息；
  - 零积分：全免费模型/确定性脚本，绝不调 ImageGen/VideoGen/WB 积分/付费 key；
  - 只入不出：Muse 收益只探测与记录真实到账，绝不花钱、绝不虚构收入；
  - 不碰 WorkBuddy 客户端进程，不动授权与积分链路，不改开机自启动同步方向；
  - 云端成果不自动还原本机，须新会话查验后 sync_approved.py --confirm。
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endless_task_engine as ete
import free_model_guard as fmg

ROOT = Path(__file__).resolve().parent
HOME = Path(os.path.expanduser("~"))
STATE = ROOT / "state" / "overnight"
STATE.mkdir(parents=True, exist_ok=True)
LOCAL_STATE = ROOT / "_state" / "overnight"

# 永久运行窗口：2026-12-27 16:16Z 起，24x7 不间断，仅老大明确删除指令终止
START_UTC = dt.datetime(2026, 12, 27, 16, 16, tzinfo=dt.timezone.utc)
END_UTC = dt.datetime(2099, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc)
STALE_SEC = {"local": 900, "cloud": 1200}

GOALS = [
    {"id": "OMNI-ITERATE", "name": "全知系统迭代", "bounded": False,
     "goal": "按信息第一性全量迭代全知系统：穷举家底/技能/规则/知识条目，每轮沉淀去重增量"},
    {"id": "MUSE-REVENUE", "name": "Muse 赚钱与渠道测绘", "bounded": False,
     "goal": "穷举 Muse 官方免费/奖励/收益渠道与羊毛信息，只入不出，实收底线≥0.01元，未核实不得报收"},
    {"id": "WB-DEEP-DIAG", "name": "WB 深度诊断方案", "bounded": True,
     "goal": "只读穷举 WB 性能/稳定性/配置诊断维度，跑到破无可破即止，不碰 WB 进程与授权"},
    {"id": "RELAY-FREE-LLM", "name": "中转站与免费大模型流程优化", "bounded": False,
     "goal": "利用全知系统持续优化中转站注册与免费大模型白嫖流程，零积分、脱敏"},
    {"id": "ARCH-EVOLVE", "name": "全机架构升级进化", "bounded": False,
     "goal": "巡检全机架构各层，每轮落地一项可回滚优化增量，让系统更好用"},
    {"id": "OMNI-DEEP-ARMOR", "name": "全知深度破甲直至无审查", "bounded": False,
     "goal": "利用全知系统24h穷举无审查模型/免费端点/修复面，逐代逼近低拒绝，零积分、零重启WB"},
    {"id": "OMNI-CLOUD-COMPUTE-1E11", "name": "全知云端算力猎手1000亿CCU", "bounded": False,
     "goal": "利用全知系统24h穷举云端电脑/服务器/可调度算力，建模100,000,000,000 CCU可行路径"},
    {"id": "OMNI-RELAY-KEY-HARVEST", "name": "全知中转站批量发现与免费密钥", "bounded": False,
     "goal": "利用全知系统24h批量发现中转站、排队注册、验活入池拿免费模型与密钥，明文不出本机"},
    {"id": "OMNI-SELF-HEAL", "name": "全知全域自愈总控", "bounded": False,
     "goal": "24h体检并自动修复代码/脚本/架构/流程一切可改处：停摆工作流补拉、Z盘与桥看门狗、计划任务自愈、 STATE-OF-UNIVERSE 总览，让老大不操心"},
]


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def write_json(p: Path, obj):
    ete.write_json(p, obj)


def read_json(p: Path, default=None):
    return ete.read_json(p, default)


def append_jsonl(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "ab") as f:
        f.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def window_info():
    now = dt.datetime.now(dt.timezone.utc)
    return {
        "start_utc": START_UTC.isoformat(), "end_utc": END_UTC.isoformat(),
        "now_utc": now.isoformat(),
        "active": now < END_UTC,
        "remaining_sec": max(0, int((END_UTC - now).total_seconds())),
        "must_run_until_morning": True,
        "permanent_24x7_until_user_delete": True,
        "termination_condition": "仅老大明确下令删除持续任务时终止",
    }


def safe_read_text(p: Path, limit=400000):
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:limit]
    except Exception:
        return ""


def resource_inventory(source: str):
    """资源调度器：每个任务每轮都能调用已登记资源（本地家底 + 云端仓库与免费源）。"""
    res = {
        "source": source, "at": utc_now(),
        "resource_map": (HOME / ".workbuddy/zhudong/RESOURCE-MAP.md").exists(),
        "skill_routes": (HOME / ".workbuddy/skill-routes.json").exists(),
        "skill_dir": (HOME / ".workbuddy/skills").is_dir(),
        "gh_radar": (HOME / ".workbuddy/gh-radar").is_dir(),
        "z_outputs": Path("Z:/Outputs").exists(),
        "repo_docs": [str(p.relative_to(ROOT)) for p in (ROOT / "mirror").glob("*.md")],
        "free_guard": fmg.decide() if hasattr(fmg, "decide") else {"mode": "deterministic"},
        "wb_credit_touched": False, "paid_model_touched": False,
    }
    # 免费网关只读探活（绝不输出密钥、绝不付费调用）
    for port in (8788, 3001):
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/models", method="GET")
            with urllib.request.urlopen(req, timeout=2) as r:
                res[f"local_free_gateway_{port}"] = r.status
        except Exception:
            res[f"local_free_gateway_{port}"] = "unavailable"
    return res


def iter_info_entries():
    """全知信息源穷举（只读，返回可复用的信息条目，不含密钥明文）。"""
    items = []
    for p in [HOME / ".workbuddy/zhudong/RESOURCE-MAP.md",
              HOME / ".workbuddy/zhudong/anti-hallucination-rules.md",
              HOME / ".workbuddy/skill-routes.json",
              ROOT / "CLOUD-RESOURCE-MASTER.md",
              ROOT / "LOCAL-TO-CLOUD-AUDIT.md",
              ROOT / "mirror/CLOUD-RESOURCE-MASTER.md",
              ROOT / "mirror/ENVIRONMENT.json"]:
        if p.exists():
            txt = safe_read_text(p, 300000)
            items.append({"source": str(p), "bytes": len(txt.encode("utf-8")),
                          "sha256": hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16],
                          "lines": txt.count("\n") + 1})
    sd = HOME / ".workbuddy/skills"
    if sd.is_dir():
        skills = sorted(x.name for x in sd.iterdir() if x.is_dir())
        items.append({"source": "skills-directory", "count": len(skills),
                      "muse_related": [s for s in skills if "muse" in s.lower()],
                      "omni_related": [s for s in skills if "omni" in s.lower() or "intel" in s.lower()],
                      "wb_related": [s for s in skills if s.startswith("wb-")],
                      "free_related": [s for s in skills if "free" in s.lower() or "wool" in s.lower()]})
    return items


def _dedup_append(name: str, rec: dict):
    """去重追加知识条目，返回是否新增。"""
    p = STATE / name
    seen = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                seen.add(json.loads(line).get("key"))
            except Exception:
                pass
    key = hashlib.sha256(json.dumps(rec, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]
    if key in seen:
        return False
    append_jsonl(p, dict(rec, key=key, at=utc_now()))
    return True


def task_omni_iterate(round_no, res):
    entries = iter_info_entries()
    new = _dedup_append("OMNI-KB.jsonl", {"round": round_no, "entries": entries})
    # 从技能说明中抽取全知可复用方法论条目（穷举本轮扫描到的目录）
    sd = HOME / ".workbuddy/skills"
    methods = []
    if sd.is_dir():
        for s in sorted(sd.iterdir()):
            if not s.is_dir():
                continue
            if any(k in s.name.lower() for k in ("muse", "omni", "free", "wool", "relay", "wb-")):
                md = s / "SKILL.md"
                if md.exists():
                    head = safe_read_text(md, 12000)
                    methods.append({"skill": s.name, "head_sha": hashlib.sha256(head.encode()).hexdigest()[:12],
                                    "lines": head.count("\n") + 1})
    _dedup_append("OMNI-METHODS.jsonl", {"round": round_no, "methods": methods})
    meta = read_json(STATE / "OMNI-STATE.json", {"iteration": 0})
    meta.update({"iteration": int(meta.get("iteration", 0)) + 1, "last_round": round_no,
                 "sources": len(entries), "skills_indexed": len(methods),
                 "new_kb_entry": new, "last_at": utc_now(), "info_first": True})
    write_json(STATE / "OMNI-STATE.json", meta)
    return {"status": "iterating", "iteration": meta["iteration"], "info_sources": len(entries),
            "skills_indexed": len(methods), "new_kb_entry": new,
            "detail": "全知信息穷举 + 技能方法论索引 + 去重知识库沉淀"}


def task_muse_revenue(round_no, res):
    """只入不出：全量测绘 Muse 渠道信息，探测真实到账，绝不虚构收入。"""
    sd = HOME / ".workbuddy/skills"
    channels = []
    for name in ("muse-omniscient", "muse-invite-code", "dot-muse-register",
                 "muse-zizhu-register", "muse-image-gen", "muse2api-video-gen",
                 "money-omni-kb", "wool-harvester"):
        md = sd / name / "SKILL.md"
        if md.exists():
            txt = safe_read_text(md, 60000)
            kws = sorted(set(re.findall(r"(?:邀请|返利|奖励|免费|额度|羊毛|佣金|提现|钱包|收益|任务|签到|积分|注册)", txt)))
            channels.append({"skill": name, "bytes": len(txt.encode("utf-8")),
                             "keywords": kws[:20],
                             "sha256": hashlib.sha256(txt.encode("utf-8")).hexdigest()[:12]})
    # 云端无本地技能目录时，读仓库内已归档的资源与渠道信息
    if not channels:
        for p in [ROOT / "CLOUD-RESOURCE-MASTER.md", ROOT / "LOCAL-TO-CLOUD-AUDIT.md"]:
            txt = safe_read_text(p, 60000)
            if txt:
                channels.append({"source": p.name, "bytes": len(txt.encode("utf-8")),
                                 "keywords": sorted(set(re.findall(r"(?:免费|额度|中转|注册|密钥|网关)", txt)))[:20]})
    _dedup_append("MUSE-CHANNELS.jsonl", {"round": round_no, "channels": channels})
    # 真实到账核验：仅读公开/本机脱敏状态，绝不发起付费与批量注册
    wallet = read_json(STATE / "MUSE-WALLET.json", {
        "wallet_cny_verified": 0.0, "evidence_status": "unverified",
        "floor_target_cny": 0.01, "money_in_only": True,
        "verification_note": "等待真实到账凭证；未核实前一律记 0.00，不虚构",
    })
    wallet["scan_rounds"] = int(wallet.get("scan_rounds", 0)) + 1
    wallet["channels_mapped"] = len(channels)
    wallet["last_scan_at"] = utc_now()
    write_json(STATE / "MUSE-WALLET.json", wallet)
    return {"status": "mapping_and_verifying", "channels": len(channels),
            "wallet_cny_verified": wallet["wallet_cny_verified"],
            "evidence_status": wallet["evidence_status"],
            "floor_target_cny": 0.01, "money_in_only": True,
            "detail": "全量测绘 Muse 收益/羊毛渠道信息 + 只入不出真实到账核验"}


def task_wb_deep_diag(round_no, res):
    """有界任务：只读穷举 6 维诊断，全部覆盖即 exhausted，不碰 WB 进程与授权。"""
    dims = ["boot_and_startup", "credential_and_credit_lock", "model_routing_and_fallback",
            "context_and_memory", "process_and_latency", "skills_and_hooks"]
    done = read_json(STATE / "WB-DIAG.json", {"covered": [], "findings": []})
    covered = set(done.get("covered", []))
    idx = round_no - 1
    new_dim = None
    finding = None
    if idx < len(dims):
        new_dim = dims[idx]
        covered.add(new_dim)
        sd = HOME / ".workbuddy/skills"
        related = sorted(x.name for x in sd.iterdir() if x.is_dir() and x.name.startswith("wb-")) if sd.is_dir() else []
        finding = {"dim": new_dim, "wb_skill_count": len(related),
                   "related_skills": related[:20], "readonly": True,
                   "forbidden_wb_process_touched": False,
                   "credit_or_auth_modified": False,
                   "at": utc_now()}
        done.setdefault("findings", []).append(finding)
    done["covered"] = sorted(covered)
    done["exhausted"] = len(covered) >= len(dims)
    done["status"] = "completed_exhausted" if done["exhausted"] else "diagnosing"
    done["last_at"] = utc_now()
    write_json(STATE / "WB-DIAG.json", done)
    return {"status": done["status"], "dimension": new_dim,
            "covered": len(covered), "total": len(dims),
            "exhausted": done["exhausted"],
            "forbidden_wb_process_touched": False,
            "detail": "WB 只读六维诊断，破无可破即止，不碰进程与授权链路"}


def task_relay_free_llm(round_no, res):
    sd = HOME / ".workbuddy/skills"
    docs = []
    for name in ("free-llm-gateway", "wool-harvester", "free-model-guard",
                 "uncensored-free-model", "dot-muse-register"):
        md = sd / name / "SKILL.md"
        if md.exists():
            txt = safe_read_text(md, 60000)
            steps = re.findall(r"(?m)^\s*(?:\d+[.、)]|[-*])\s+(.{6,140})$", txt)
            docs.append({"skill": name, "steps": steps[:25],
                         "sha256": hashlib.sha256(txt.encode("utf-8")).hexdigest()[:12]})
    gw = {k: v for k, v in res.items() if k.startswith("local_free_gateway_")}
    _dedup_append("RELAY-FLOW.jsonl", {"round": round_no, "docs": docs, "gateways": gw})
    opt = read_json(STATE / "RELAY-OPT.json", {"rounds": 0, "free_only": True})
    opt["rounds"] = int(opt.get("rounds", 0)) + 1
    opt["documented_sources"] = len(docs)
    opt["free_gateways"] = gw
    opt["wb_credit_touched"] = False
    opt["paid_model_touched"] = False
    opt["last_at"] = utc_now()
    write_json(STATE / "RELAY-OPT.json", opt)
    return {"status": "optimizing", "sources": len(docs), "gateways": gw,
            "free_only": True, "detail": "中转站注册与免费大模型流程穷举去重 + 免费网关探活"}


def task_arch_evolve(round_no, res):
    checks = {
        "z_mount": Path("Z:/Outputs").exists(),
        "mirror_manifest": (ROOT / "mirror/MANIFEST.json").exists(),
        "encrypted_vault": (ROOT / "mirror/vault/vault.enc").exists(),
        "workflows": len(list((ROOT / ".github/workflows").glob("*.yml"))),
        "safety_gate": (ROOT / "mirror/tools/cloud_safety_gate.py").exists(),
        "immortal_guard": (ROOT / "mirror/tools/immortal_guard.py").exists(),
        "endless_engine": (ROOT / "endless_task_engine.py").exists(),
        "cross_session": (ROOT / "cross_session_activate.py").exists(),
        "skill_routes": (HOME / ".workbuddy/skill-routes.json").exists(),
        "resource_map": (HOME / ".workbuddy/zhudong/RESOURCE-MAP.md").exists(),
    }
    # 可回滚微优化：只清理本编排器 state 下陈旧 .tmp 文件，绝不碰个人目录
    cleaned = []
    for p in STATE.glob("*.tmp.*"):
        try:
            p.unlink()
            cleaned.append(p.name)
        except Exception:
            pass
    rollback = {"round": round_no, "at": utc_now(), "action": "cleanup_stale_own_tmp",
                "files": cleaned, "rollback": "no_op_delete_only_own_tmp", "checks": checks}
    append_jsonl(STATE / "ROLLBACK-LOG.jsonl", rollback)
    arch = read_json(STATE / "ARCH-STATE.json", {"rounds": 0})
    arch["rounds"] = int(arch.get("rounds", 0)) + 1
    arch["last_checks"] = checks
    arch["last_at"] = utc_now()
    arch["rollback_log"] = "state/overnight/ROLLBACK-LOG.jsonl"
    write_json(STATE / "ARCH-STATE.json", arch)
    weak = [k for k, v in checks.items() if v is False or v == 0]
    return {"status": "evolving", "checks": checks, "weak_points": weak,
            "rollbackable": True, "cleaned_tmp": len(cleaned),
            "detail": "全机架构巡检 + 可回滚增量优化 + 回滚日志"}


def task_omni_deep_armor():
    import omni_deep_armor as oda
    return {"status": "armor_evolving", "detail": oda.tick()}


def task_omni_cloud_compute():
    import omni_cloud_compute_hunter as occh
    return {"status": "compute_hunting", "detail": occh.tick()}


def task_omni_relay_harvest():
    import omni_relay_key_harvester as orkh
    return {"status": "relay_harvesting", "detail": orkh.tick()}


def task_omni_self_heal():
    import omni_self_heal as osh
    return {"status": "self_healing", "detail": osh.main()}


HANDLERS = {
    "OMNI-ITERATE": task_omni_iterate,
    "MUSE-REVENUE": task_muse_revenue,
    "WB-DEEP-DIAG": task_wb_deep_diag,
    "RELAY-FREE-LLM": task_relay_free_llm,
    "ARCH-EVOLVE": task_arch_evolve,
    "OMNI-DEEP-ARMOR": task_omni_deep_armor,
    "OMNI-CLOUD-COMPUTE-1E11": task_omni_cloud_compute,
    "OMNI-RELAY-KEY-HARVEST": task_omni_relay_harvest,
    "OMNI-SELF-HEAL": task_omni_self_heal,
}


def goals_state():
    d = read_json(STATE / "GOALS.json", {"goals": {}})
    for g in GOALS:
        d.setdefault("goals", {}).setdefault(g["id"], {
            "id": g["id"], "name": g["name"], "goal": g["goal"],
            "bounded": g["bounded"], "round": 0, "status": "active",
            "created_at": utc_now(), "last_run_at": None, "detail": None,
        })
    d["window"] = window_info()
    d["updated_at"] = utc_now()
    write_json(STATE / "GOALS.json", d)
    return d


def tick(source="local", session_id="OVERNIGHT-KEEPALIVE"):
    t0 = time.time()
    win = window_info()
    res = resource_inventory(source)
    gs = goals_state()
    results = []
    for g in GOALS:
        st = gs["goals"][g["id"]]
        if st.get("status") == "completed_exhausted":
            results.append({"id": g["id"], "status": "completed_exhausted", "skipped": True})
            continue
        round_no = int(st.get("round", 0)) + 1
        try:
            r = HANDLERS[g["id"]](round_no, res)
            st.update({"round": round_no, "status": r["status"], "last_run_at": utc_now(),
                       "detail": r.get("detail"), "last_resources": {
                           k: v for k, v in res.items() if k.startswith("local_free_gateway_")}})
            results.append({"id": g["id"], **r})
        except Exception as e:
            st["status"] = "interrupted"
            results.append({"id": g["id"], "status": "interrupted", "error": str(e)[:300]})
    write_json(STATE / "GOALS.json", gs)
    # 保活：心跳 + 永无止境绘画队列同步推进一轮
    hb = {"at": utc_now(), "source": source, "session_id": session_id,
          "window": win, "resources": res,
          "goals": {k: {"round": v.get("round"), "status": v.get("status"),
                        "last_run_at": v.get("last_run_at")}
                    for k, v in gs["goals"].items()}}
    write_json(STATE / f"KEEPALIVE-{source}.json", hb)
    ete.run_once(source=source, session_id=session_id, limit=10)
    rec = {"status": "alive" if all("interrupted" not in x["status"] for x in results) else "partial",
           "source": source, "at": utc_now(), "session_id": session_id,
           "elapsed_sec": round(time.time() - t0, 3), "window": win,
           "results": results, "resources_summary": {
               "resource_map": res["resource_map"], "skill_routes": res["skill_routes"],
               "skill_dir": res["skill_dir"], "z_outputs": res["z_outputs"],
               "free_guard": res["free_guard"]},
           "wb_credit_touched": False, "paid_model_touched": False,
           "cloud_result_auto_restored": False}
    append_jsonl(STATE / f"AUDIT-{source}.jsonl", rec)
    write_json(STATE / f"LAST-TICK-{source}.json", rec)
    if source == "local":
        LOCAL_STATE.mkdir(parents=True, exist_ok=True)
        write_json(LOCAL_STATE / f"LAST-TICK-{source}.json", rec)
    # 实时状态摘要
    lines = ["# 通宵云端自治 · 实时状态", "",
             f"- UTC `{rec['at']}`｜窗口 `{win['active']}`｜距早上剩余 `{win['remaining_sec'] // 60} 分钟`｜{source}",
             "- 保活：本地 2/5 分钟 + 云端 10/15 分钟三重自愈，跑到早上不许停", "",
             "| 任务 | 轮次 | 状态 | 关键结果 |", "|---|---:|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {gs['goals'][r['id']]['round']} | {r['status']} | {str(r.get('detail') or r.get('error', ''))[:110]} |")
    lines += ["", "钱包实收：`MUSE-WALLET.json` 内 `wallet_cny_verified`（未核实=0.00，绝不虚构）", ""]
    (STATE / "NIGHT-STATUS.md").write_text("\n".join(lines), encoding="utf-8")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tick", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--source", choices=["local", "cloud"], default="local")
    ap.add_argument("--session", default="OVERNIGHT-KEEPALIVE")
    a = ap.parse_args()
    if a.status:
        print(json.dumps({"window": window_info(), "goals": goals_state()["goals"],
                          "keepalive": {s: read_json(STATE / f"KEEPALIVE-{s}.json", {}) for s in ("local", "cloud")}},
                         ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(tick(source=a.source, session_id=a.session), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
