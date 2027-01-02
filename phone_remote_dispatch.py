#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitHub Actions 云端派发器 v2：电脑关机 + 手机关机都能继续执行。

两类任务：
1. phone_cloud_tasks.json  -> 云端 runner 直接执行（手机断电也照跑），结果回私密 Gist cloud_results.jsonl
2. phone_tasks.json        -> 手机 Termux 代理执行；按 phone_status.json 心跳判活，手机关机则保留队列不丢，
                             开机心跳恢复后由下一轮 cron/手动派发补跑

隐私铁律：命令正文、输出正文、验证码、短信只留私密 Gist；
公开仓库与 Actions 日志只出现脱敏回执（id / ok / rc / ms / bytes / sha12）。
零 VPN、零公网 IP、零本机依赖。
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.request

GID = os.environ.get("PHONE_GIST_ID", "").strip()
TOK = os.environ.get("PHONE_GIST_TOKEN", "").strip()
API = "https://api.github.com/gists/" + GID
MAX_WAIT = int(os.environ.get("PHONE_WAIT", "100"))
ALIVE_WINDOW = 900  # 心跳 15 分钟内视为手机在线
CLOUD_MAX = 3       # 单轮最多执行云端任务数


def req(url, data=None, method=None, raw=False, timeout=25):
    h = {
        "Authorization": "Bearer " + TOK,
        "Accept": "application/vnd.github+json",
        "User-Agent": "phone-hands-cloud/2.0",
    }
    if data is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(data, ensure_ascii=False).encode("utf-8")
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        return body if raw else json.loads(body)


def patch(files):
    return req(API, {"files": files}, "PATCH")


def content_of(g, name, default=""):
    return (g.get("files", {}).get(name, {}) or {}).get("content", "") or default


def load_json(g, name, default):
    try:
        v = json.loads(content_of(g, name, json.dumps(default)))
        return v if isinstance(v, type(default)) else default
    except Exception:
        return default


def raw_url_of(g, name):
    return ((g.get("files", {}).get(name, {}) or {}).get("raw_url", "") or "")


def run_cloud_task(t):
    """在 GitHub Actions runner 上执行任务；手机关机也照跑。"""
    cmd = str(t.get("cmd", "")).strip()
    tid = str(t.get("id", "ctask"))[:40]
    kind = t.get("kind", "shell")
    t0 = time.time()
    rc, out = 0, ""
    if kind == "http":
        url = t.get("url", "")
        method = str(t.get("method", "GET")).upper()
        body = t.get("body")
        data = None
        if body is not None:
            data = (json.dumps(body, ensure_ascii=False) if isinstance(body, (dict, list))
                    else str(body)).encode("utf-8")
        r = urllib.request.Request(url, data=data, method=method,
                                   headers=t.get("headers") or {"User-Agent": "phone-hands-cloud/2.0"})
        try:
            with urllib.request.urlopen(r, timeout=25) as resp:
                rc = resp.status
                out = resp.read().decode("utf-8", errors="replace")[:8000]
        except Exception as e:
            rc = -1
            out = "%s: %s" % (type(e).__name__, e)
    else:
        try:
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                               timeout=int(t.get("timeout", 90)), errors="replace")
            rc = p.returncode
            out = ((p.stdout or "") + (p.stderr or ""))[:8000]
        except subprocess.TimeoutExpired as e:
            rc = -2
            out = "TIMEOUT: %s" % e
        except Exception as e:
            rc = -1
            out = "%s: %s" % (type(e).__name__, e)
    ms = round((time.time() - t0) * 1000, 1)
    return {"id": tid, "ts": int(time.time()), "rc": rc, "ms": ms,
            "bytes": len(out.encode("utf-8")),
            "out_sha12": hashlib.sha256(out.encode("utf-8")).hexdigest()[:12],
            "out": out}


def main():
    if not GID or not TOK:
        print("PHONE_REMOTE_SKIP missing_secrets")
        return 0
    g = req(API)
    now = int(time.time())

    # 1) 云端原生任务：手机关机也执行
    ctasks = load_json(g, "phone_cloud_tasks.json", [])
    done_cloud = []
    if ctasks:
        batch, rest = ctasks[:CLOUD_MAX], ctasks[CLOUD_MAX:]
        for t in batch:
            if not isinstance(t, dict) or not (t.get("cmd") or t.get("url")):
                continue
            res = run_cloud_task(t)
            done_cloud.append(res)
            print("CLOUD_EXEC_RECEIPT", json.dumps(
                {k: res[k] for k in ("id", "rc", "ms", "bytes", "out_sha12")}, ensure_ascii=False))
        hist = load_json(g, "cloud_results.jsonl", [])
        for res in done_cloud:
            hist.append({"id": res["id"], "task_id": res["id"], "ts": res["ts"],
                         "rc": res["rc"], "out": res["out"]})
        patch({"cloud_results.jsonl": {"content": json.dumps(hist[-40:], ensure_ascii=False)},
               "phone_cloud_tasks.json": {"content": json.dumps(rest, ensure_ascii=False)}})

    # 2) 手机心跳判活：关机时保留手机任务，不盲等
    hb = load_json(g, "phone_status.json", {})
    hb_ts = int(hb.get("ts") or 0)
    phone_alive = (now - hb_ts) <= ALIVE_WINDOW
    phone_power = "on" if phone_alive else "off_or_unreachable"
    tasks = load_json(g, "phone_tasks.json", [])

    if not phone_alive:
        print("PHONE_OFFLINE_DEFER", json.dumps(
            {"phone_power": phone_power, "last_hb_age_s": now - hb_ts if hb_ts else -1,
             "queued": len(tasks), "cloud_executed": len(done_cloud)}, ensure_ascii=False))
        patch({"cloud_status.json": {"content": json.dumps(
            {"ts": now, "phone_power": phone_power, "last_hb_ts": hb_ts,
             "queued_phone": len(tasks), "cloud_executed": len(done_cloud),
             "vpn_used": False}, ensure_ascii=False)}})
        return 0

    # 2.5) 手机开机第一轮已通过 phone_tasks_plain 秒补跑队首：去重出队，避免云端重复下发
    try:
        bp = content_of(g, "phone_boot_last", "").strip().split("|", 3)
        if len(bp) == 4 and bp[0] and bp[2].isdigit():
            cur = load_json(g, "phone_tasks.json", [])
            bts = int(cur[0].get("ts") or 0) if cur and isinstance(cur[0], dict) else 0
            if cur and str(cur[0].get("id")) == bp[0] and int(bp[2]) >= bts:
                out_b = base64.b64decode(bp[3]).decode("utf-8", errors="replace")
                hist = load_json(g, "phone_results.jsonl", [])
                hist.append({"id": "boot-" + bp[0], "task_id": bp[0], "ts": int(bp[2]),
                             "rc": int(bp[1]) if bp[1].isdigit() else -1,
                             "out": out_b[:8000]})
                patch({"phone_results.jsonl": {"content": json.dumps(hist[-40:], ensure_ascii=False)},
                       "phone_tasks.json": {"content": json.dumps(cur[1:], ensure_ascii=False)}})
                print("BOOT_DRAIN_RECEIPT", json.dumps(
                    {"id": bp[0], "rc": int(bp[1]) if bp[1].isdigit() else -1,
                     "bytes": len(out_b.encode("utf-8"))}, ensure_ascii=False))
    except Exception:
        pass

    # 3) 手机在线：派发队首任务，等待回执
    g = req(API)  # 重新读取，避免与手机侧并发修改冲突
    tasks = load_json(g, "phone_tasks.json", [])
    has_task = bool(tasks) and isinstance(tasks[0], dict) and tasks[0].get("cmd")
    if has_task:
        task = tasks[0]
        rest = tasks[1:]
        cmd = task["cmd"]
        tid = str(task.get("id", "task"))[:40]
        nonce = hashlib.sha256(("%s|%d" % (tid, now)).encode()).hexdigest()[:12]
    else:
        tid, rest = "heartbeat", tasks
        nonce = "hb" + hashlib.sha256(str(now // 60).encode()).hexdigest()[:10]
        cmd = "echo PHONE_HB_OK"

    patch({"phone_cmd.json": {"content": "%s\n%d\n%s" % (nonce, now, cmd)}})

    t0 = time.time()
    receipt = None
    out = ""
    while time.time() - t0 < MAX_WAIT:
        time.sleep(4)
        try:
            fg = req(API)
            parts = content_of(fg, "phone_result.json", "").strip().split("|", 3)
            if len(parts) == 4 and parts[0] == nonce:
                out = base64.b64decode(parts[3]).decode("utf-8", errors="replace")
                receipt = {
                    "ts": int(time.time()),
                    "task_id": tid,
                    "ok": True,
                    "rc": int(parts[1]) if parts[1].isdigit() else -1,
                    "ms": round((time.time() - t0) * 1000, 1),
                    "bytes": len(out.encode("utf-8")),
                    "out_sha12": hashlib.sha256(out.encode("utf-8")).hexdigest()[:12],
                }
                hist = load_json(fg, "phone_results.jsonl", [])
                hist.append({"id": nonce, "task_id": tid, "ts": receipt["ts"],
                             "rc": receipt["rc"], "out": out[:8000]})
                patch({"phone_results.jsonl": {"content": json.dumps(hist[-40:], ensure_ascii=False)}})
                if has_task:
                    # 出队前再核一次，防止手机侧或并发 dispatch 已消费
                    cur = load_json(req(API), "phone_tasks.json", [])
                    if cur and str(cur[0].get("id")) == str(task.get("id")):
                        patch({"phone_tasks.json": {"content": json.dumps(cur[1:], ensure_ascii=False)}})
                break
        except Exception:
            continue

    if receipt is None:
        receipt = {"ts": int(time.time()), "task_id": tid,
                   "ok": False, "reason": "phone_agent_timeout"}
    print("PHONE_REMOTE_RECEIPT", json.dumps(receipt, ensure_ascii=False))
    # Gist 写限流 100 次/小时：只在有实际任务或状态变化时写 cloud_status
    if done_cloud or has_task:
        patch({"cloud_status.json": {"content": json.dumps(
            {"ts": int(time.time()), "phone_power": "on", "last_hb_ts": hb_ts,
             "queued_phone": len(rest), "cloud_executed": len(done_cloud),
             "last_dispatch": receipt, "vpn_used": False}, ensure_ascii=False)}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
