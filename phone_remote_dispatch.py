#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitHub Actions 云端派发器：电脑关机时把私密 Gist 任务队列下发到手机 Termux 代理。

隐私铁律：命令正文、输出正文、验证码、短信只留私密 Gist；
公开仓库与 Actions 日志只出现脱敏回执（task_id / ok / rc / ms / bytes / sha12）。
零 VPN、零公网 IP、零本机依赖。
"""
import base64
import hashlib
import json
import os
import time
import urllib.request

GID = os.environ.get("PHONE_GIST_ID", "").strip()
TOK = os.environ.get("PHONE_GIST_TOKEN", "").strip()
API = "https://api.github.com/gists/" + GID
MAX_WAIT = int(os.environ.get("PHONE_WAIT", "110"))


def req(url, data=None, method=None):
    h = {
        "Authorization": "Bearer " + TOK,
        "Accept": "application/vnd.github+json",
        "User-Agent": "phone-hands-cloud/1.0",
    }
    if data is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(data, ensure_ascii=False).encode("utf-8")
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(r, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def patch(files):
    return req(API, {"files": files}, "PATCH")


def content_of(g, name, default=""):
    return (g.get("files", {}).get(name, {}) or {}).get("content", "") or default


def main():
    if not GID or not TOK:
        print("PHONE_REMOTE_SKIP missing_secrets")
        return 0
    g = req(API)
    try:
        tasks = json.loads(content_of(g, "phone_tasks.json", "[]"))
        if not isinstance(tasks, list):
            tasks = []
    except Exception:
        tasks = []

    now = int(time.time())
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
                # 输出正文只回写私密 Gist，绝不进公开仓库或日志
                hist = []
                try:
                    hist = json.loads(content_of(fg, "phone_results.jsonl", "[]"))
                    if not isinstance(hist, list):
                        hist = []
                except Exception:
                    hist = []
                hist.append({"id": nonce, "task_id": tid, "ts": receipt["ts"],
                             "rc": receipt["rc"], "out": out[:8000]})
                patch({"phone_results.jsonl": {"content": json.dumps(hist[-40:], ensure_ascii=False)}})
                patch({"phone_status.json": {"content": json.dumps(
                    {"agent": "alive", "last_dispatch": receipt["ts"],
                     "task_id": tid, "vpn_used": False})}})
                if has_task:
                    patch({"phone_tasks.json": {"content": json.dumps(rest, ensure_ascii=False)}})
                break
        except Exception:
            continue

    if receipt is None:
        receipt = {"ts": int(time.time()), "task_id": tid,
                   "ok": False, "reason": "phone_agent_timeout"}
    print("PHONE_REMOTE_RECEIPT", json.dumps(receipt, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
