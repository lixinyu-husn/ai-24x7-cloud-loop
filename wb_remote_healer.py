#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端常驻自愈决策器（GitHub Actions Ubuntu runner，免费模型，零 WB 重启）。

输入：本机上报心跳 + 本机历史问题库镜像；输出：修复计划 plan.json + 云端回执。
红线：只生成白名单动作，绝不直接触碰本机进程；模型仅允许 FREE_AI_* 免费端点。
"""
import datetime
import json
import os
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(ROOT, "state", "wb-remote")
CATALOG = os.path.join(ROOT, "wb_problem_catalog.json")
PLAN = os.path.join(STATE, "plan.json")
HEART = os.path.join(STATE, "local_heartbeat.json")
ACK = os.path.join(STATE, "ack.json")
RECEIPTS = os.path.join(STATE, "receipts")
PAID_ENV = ("WB_TOKEN", "WORKBUDDY_TOKEN", "WORKBUDDY_API_KEY", "ASTRA_TOKEN",
            "ASTRA_API_KEY", "PAID_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")

# 白名单动作：本机薄桥只执行下列确定性、可回滚动作
WHITELIST = ["concurrency_gate", "spin_telemetry", "dns_warm", "z_probe", "rclone_converge",
             "v3_relief", "rebuild_catalog", "noop"]


def now():
    return datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def assert_free_mode():
    """绝不触碰任何付费模型凭据；只允许 FREE_AI_* 免费端点。"""
    for k in PAID_ENV:
        if os.environ.get(k):
            raise RuntimeError("paid model env present: %s" % k)
    ep = (os.environ.get("FREE_AI_ENDPOINT") or "").strip()
    key = (os.environ.get("FREE_AI_KEY") or "").strip()
    model = (os.environ.get("FREE_AI_MODEL") or "").strip()
    return bool(ep and key and model), model


def free_explain(question, catalog_hits, model):
    """可选免费模型补充说明；失败一律回退确定性文本，不阻塞保活。"""
    ep = os.environ.get("FREE_AI_ENDPOINT", "").rstrip("/")
    key = os.environ.get("FREE_AI_KEY", "")
    if not ep or not key or not model:
        return "deterministic-rule"
    try:
        url = ep if ep.endswith("/chat/completions") else ep + "/chat/completions"
        body = json.dumps({
            "model": model,
            "max_tokens": 220,
            "messages": [
                {"role": "system", "content": "你是本机WB自愈决策器，只输出简短中文处置理由，不得建议重启WorkBuddy。"},
                {"role": "user", "content": question + " 命中历史问题: " + str(catalog_hits)[:600]},
            ],
        }).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=12) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return d["choices"][0]["message"]["content"].strip()[:400]
    except Exception as e:
        return "free-model-fallback:%s" % type(e).__name__


def match_catalog(catalog, text):
    hits = []
    for it in catalog.get("items", []):
        kws = [k for k in it.get("keywords", []) if k.lower() in text.lower()]
        if kws:
            hits.append({"id": it["id"], "kind": it["kind"], "title": it["title"][:90],
                         "keywords": kws[:6], "next_action": it.get("next_action", "")[:160]})
        if len(hits) >= 12:
            break
    return hits


def decide(heart, catalog):
    scan = heart.get("scan", {}) or {}
    spin = int(scan.get("spin_2min", 0) or 0)
    dns_bad = bool(scan.get("dns_alidns_critical"))
    z_bad = (not scan.get("z_probe", True)) or bool(scan.get("mount_visible_false"))
    age = heart.get("age_sec", 99999)
    actions = []
    storm = bool(scan.get("concurrency_storm"))
    # 云端必须先取回本机真实空转/多会话遥测，并下发真实错峰减压动作
    if spin >= 30 or storm or age > 120:
        actions.append("spin_telemetry")
    if spin >= 30 or storm:
        actions.append("concurrency_gate")
    if age > 600:
        actions.append("dns_warm")  # 本机心跳断流，先要求预热与探测
    if dns_bad or spin >= 20:
        actions.append("dns_warm")
    if z_bad:
        actions.extend(["rclone_converge", "z_probe"])
    if spin > 60:
        actions.append("v3_relief")
    if not actions:
        actions.append("noop")
    # 去重并保持白名单
    actions = [a for a in dict.fromkeys(actions) if a in WHITELIST]
    sig = "%s|spin=%d|dns=%s|z=%s|age=%s" % (",".join(actions), spin, dns_bad, z_bad, age)
    hits = match_catalog(catalog, sig + " " + str(heart.get("breaker", {}))[:600])
    return actions, hits, sig


def triad_lock_held():
    """三角保活持锁期间，旧 10 分钟单链修复器只做只读观测，绝不覆盖 plan.json 造成冲突。"""
    p = os.path.join(ROOT, "state", "wb-triad", "LOCK.json")
    try:
        d = load(p, {})
        return bool(d.get("owner") and float(d.get("until", 0)) > time.time())
    except Exception:
        return False


def main():
    if triad_lock_held():
        print("CLOUD_PLAN skip: WB-TRIAD lease active (conflict-free guard)")
        return
    free_ok, model = assert_free_mode()
    heart = load(HEART, {})
    catalog = load(CATALOG, {})
    ack = load(ACK, {})
    actions, hits, sig = decide(heart, catalog)
    # 若本机已回执同一计划且无新心跳变化，不发重复指令
    same = ack.get("sig") == sig and (now()[:16] == str(ack.get("cloud_ts", ""))[:16])
    plan = {
        "cloud_ts": now(),
        "sig": sig,
        "model_mode": "free-endpoint:" + model if free_ok else "deterministic",
        "actions": actions,
        "catalog_hits": hits,
        "heartbeat_age_sec": heart.get("age_sec"),
        "reason": free_explain("WB 本机症状 " + sig, hits, model) if free_ok else "deterministic historical-catalog match",
        "redline": "never kill/restart WorkBuddy-app.exe; never write sessions table",
    }
    save(PLAN, plan)
    save(os.path.join(RECEIPTS, "cloud-" + datetime.datetime.utcnow().strftime("%Y%m%d-%H%M%S") + ".json"), plan)
    print("CLOUD_PLAN", plan["model_mode"], actions, "hits", len(hits), "repeat", same)


if __name__ == "__main__":
    main()
