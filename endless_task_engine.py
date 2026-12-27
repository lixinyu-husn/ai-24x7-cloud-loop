#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""永无止境任务引擎（本地 + 云端同源）· 24h Never-Ending Task Loop

老大 2026-12-27 23:29 定死：
  - 无论本地还是云端的 WB，发一个绘画任务，24 小时不停跑，永远不中断；
  - 不会直接交付：结果只进待查验归档，绝不主动推送/呈现给用户；
  - 永无止境：跑完一轮后依据最初目标继续跑第二遍、第三遍…… max_rounds = 0（无限）；
  - 跨会话激活由 cross_session_activate.py 完成；本引擎负责心跳、断点、中断登记与续跑。

红线：
  - 零积分：绘画执行器为纯确定性 SVG/Pillow 生成，绝不调用 ImageGen/VideoGen/WB 积分/任何付费模型；
  - 本地与云端结果分目录写，互不覆盖；云端成果绝不自动还原本机。
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state" / "endless"
LOCAL_STATE = ROOT / "_state" / "endless"
STATE.mkdir(parents=True, exist_ok=True)

STALE_SEC = {"local": 600, "cloud": 1200}
SOURCES = ("local", "cloud")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}.{int(time.time() * 1000)}")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass


def write_json(path: Path, obj):
    atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"))


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


def tasks_path(source: str) -> Path:
    return STATE / f"TASKS-{source}.json"


def heartbeat_path(source: str) -> Path:
    return STATE / f"HEARTBEATS-{source}.json"


def interrupted_path(source: str) -> Path:
    return STATE / f"INTERRUPTED-{source}.json"


def load_tasks(include_all=True):
    """合并本地与云端注册的任务；同一 id 以本地注册为准（本地实时上云单向权威）。"""
    merged = {}
    srcs = SOURCES if include_all else (SOURCE,)
    for s in srcs:
        d = read_json(tasks_path(s), {})
        for tid, t in d.get("tasks", {}).items():
            merged[tid] = dict(t, effective_source=s)
    return merged


def save_task(source: str, task: dict):
    d = read_json(tasks_path(source), {"tasks": {}})
    d.setdefault("tasks", {})[task["id"]] = task
    d["updated_at"] = utc_now()
    write_json(tasks_path(source), d)


def load_heartbeat(source: str):
    return read_json(heartbeat_path(source), {"tasks": {}}).setdefault("tasks", {})


def save_heartbeat(source: str, hb: dict):
    write_json(heartbeat_path(source), {"tasks": hb, "updated_at": utc_now()})


def mark_interrupted(source: str, tid: str, reason: str, task: dict, session_id=None):
    d = read_json(interrupted_path(source), {"interrupted": {}})
    d.setdefault("interrupted", {})[tid] = {
        "task_id": tid,
        "source": source,
        "goal": task.get("goal"),
        "kind": task.get("kind"),
        "round": task.get("round"),
        "session_id": session_id or task.get("owner_session"),
        "reason": reason,
        "at": utc_now(),
        "activated": False,
        "activations": 0,
    }
    d["updated_at"] = utc_now()
    write_json(interrupted_path(source), d)


def clear_interrupted(source: str, tid: str):
    p = interrupted_path(source)
    d = read_json(p, {"interrupted": {}})
    if tid in d.get("interrupted", {}):
        del d["interrupted"][tid]
        d["updated_at"] = utc_now()
        write_json(p, d)


def all_interrupted():
    out = {}
    for s in SOURCES:
        d = read_json(interrupted_path(s), {"interrupted": {}})
        for tid, rec in d.get("interrupted", {}).items():
            if not rec.get("activated"):
                out[tid] = rec
    return out


def register_goal(goal: str, kind="paint", source="local", task_id=None, owner_session=None, params=None):
    tid = task_id or ("ENDLESS-" + hashlib.sha256(f"{goal}|{source}".encode("utf-8")).hexdigest()[:10].upper())
    existing = load_tasks().get(tid)
    if existing:
        return existing
    rec = {
        "id": tid,
        "goal": goal,
        "kind": kind,
        "source": source,
        "max_rounds": 0,          # 0 = 永无止境
        "deliver_direct": False,  # 绝不直接交付
        "free_only": True,
        "round": 0,
        "status": "active",
        "created_at": utc_now(),
        "created_by_session": owner_session,
        "last_round_at": None,
        "total_rounds_run": 0,
        "params": params or {},
    }
    save_task(source, rec)
    save_heartbeat(source, {**load_heartbeat(source), tid: {
        "status": "active", "round": 0, "last_ok": utc_now(), "last_beat": utc_now(),
        "source": source, "error": None, "owner_session": owner_session,
    }})
    return rec


def _palette(digest: str):
    hue = int(digest[:4], 16) % 360
    palette = []
    for k in range(5):
        h = (hue + k * 37) % 360
        s = 55 + (int(digest[k + 4:k + 6], 16) % 30)
        l = 32 + (int(digest[k + 6:k + 8], 16) % 38)
        palette.append(f"hsl({h},{s}%,{l}%)")
    return palette


def paint_round(task: dict, source: str, round_no: int, out_dir: Path):
    """确定性免费绘画：纯标准库 SVG + 可选 Pillow PNG；零积分、零外部模型。"""
    goal = task["goal"]
    digest = hashlib.sha256(f"{goal}|{round_no}|{task['id']}".encode("utf-8")).hexdigest()
    rng = random.Random(int(digest[:16], 16))
    pal = _palette(digest)
    W, H = 960, 600
    title = html.escape(goal[:90])
    layers = [
        f'<rect width="{W}" height="{H}" fill="url(#bg)"/>',
        f'<text x="36" y="48" fill="#ffffff" font-size="20" opacity="0.92" font-family="sans-serif">{title}</text>',
        f'<text x="36" y="74" fill="#ffffff" font-size="13" opacity="0.65" font-family="monospace">'
        f'{html.escape(task["id"])} / ROUND {round_no:05d} / {source} / deterministic-free</text>',
    ]
    # 背景光斑与山脊层
    for i in range(7):
        cx, cy = rng.randint(60, W - 60), rng.randint(110, H - 90)
        r = rng.randint(45, 190)
        layers.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{pal[i % 5]}" opacity="0.20"/>')
    for band in range(4):
        y0 = 250 + band * 78
        pts = [f"0,{H}", f"0,{y0}"]
        for x in range(0, W + 80, 80):
            pts.append(f"{x},{y0 + rng.randint(-48, 48)}")
        pts.append(f"{W},{H}")
        layers.append(f'<polygon points="{" ".join(pts)}" fill="{pal[(band + 1) % 5]}" opacity="{0.28 + band * 0.10:.2f}"/>')
    # 主体构图（随轮次演化）
    cx, cy = W // 2 + rng.randint(-140, 140), H // 2 + rng.randint(-60, 60)
    petals = 5 + int(digest[10:12], 16) % 9
    for k in range(petals):
        ang = 2 * 3.141592653589793 * k / petals + rng.random() * 0.3
        r = rng.randint(70, 185)
        x, y = cx + int(r * __import__("math").cos(ang)), cy + int(r * __import__("math").sin(ang))
        layers.append(f'<circle cx="{x}" cy="{y}" r="{rng.randint(24, 68)}" '
                      f'fill="{pal[k % 5]}" stroke="#ffffff" stroke-opacity="0.35" stroke-width="2" opacity="0.78"/>')
    for _ in range(60):
        x, y = rng.randint(0, W), rng.randint(0, H)
        layers.append(f'<circle cx="{x}" cy="{y}" r="{rng.randint(1, 3)}" fill="#fff" opacity="0.55"/>')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
        f'<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{pal[0]}"/><stop offset="100%" stop-color="{pal[3]}"/>'
        f'</linearGradient></defs>'
        + "".join(layers) + "</svg>"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(out_dir / "art.svg", svg.encode("utf-8"))
    png_ok = False
    try:
        from PIL import Image, ImageDraw  # 可选；无 Pillow 时纯 SVG 仍为有效成品
        im = Image.new("RGB", (W, H), (18, 18, 28))
        dr = ImageDraw.Draw(im, "RGBA")
        for i in range(0, H, 3):
            t = i / H
            c = tuple(int(int(pal[0][5:7], 16) * (1 - t) + int(pal[3][5:7], 16) * t) % 256 for _ in range(1))[0]
            dr.line([(0, i), (W, i)], fill=(c, c, (c + 40) % 256, 255))
        rng2 = random.Random(int(digest[:16], 16))
        for i in range(7):
            cx2, cy2, rr = rng2.randint(60, W - 60), rng2.randint(110, H - 90), rng2.randint(45, 190)
            dr.ellipse([cx2 - rr, cy2 - rr, cx2 + rr, cy2 + rr], fill=(120 + i * 12, 90, 200, 45))
        im.save(out_dir / "art.png")
        png_ok = True
    except Exception:
        pass
    receipt = {
        "task_id": task["id"], "source": source, "round": round_no, "goal": goal,
        "generated_at": utc_now(), "digest": digest[:16],
        "artifacts": ["art.svg"] + (["art.png"] if png_ok else []),
        "svg_bytes": len(svg.encode("utf-8")),
        "model": "deterministic-local-painter", "wb_credit_touched": False,
        "paid_model_touched": False, "delivered_to_user": False,
        "review_status": "pending_manual_review",
    }
    write_json(out_dir / "ROUND.json", receipt)
    return receipt


def run_once(source="local", limit=1000, session_id=None):
    """执行每个活跃任务的一轮；无限循环由外部守护每轮再次调用驱动。"""
    t0 = time.time()
    hb = load_heartbeat(source)
    tasks = load_tasks()
    ran, errors, interrupted = [], [], []
    for tid, task in tasks.items():
        if len(ran) + len(errors) >= limit:
            break
        if task.get("deliver_direct"):
            task["deliver_direct"] = False
            save_task(task.get("effective_source", source), task)
        cur = hb.get(tid, {})
        if cur.get("status") == "paused_by_user":
            continue
        # 检测中断：上次心跳超时则登记中断待跨会话激活（但本轮仍自动续跑，保证 24h 永不中断）
        last_beat = cur.get("last_beat")
        if last_beat:
            try:
                age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(last_beat)).total_seconds()
                if age > STALE_SEC[source] and cur.get("status") != "active":
                    mark_interrupted(source, tid, f"stale_heartbeat_{int(age)}s", task, session_id)
                    interrupted.append(tid)
            except Exception:
                pass
        round_no = int(task.get("round", 0)) + 1
        out_dir = STATE / source / "rounds" / tid / f"round-{round_no:05d}"
        try:
            rec = paint_round(task, source, round_no, out_dir)
            task["round"] = round_no
            task["total_rounds_run"] = int(task.get("total_rounds_run", 0)) + 1
            task["last_round_at"] = rec["generated_at"]
            # max_rounds=0 → 永无止境；只有 status 不置终态
            task["status"] = "running_forever"
            src = task.get("effective_source", source)
            save_task(src, task)
            clear_interrupted(src, tid)
            hb[tid] = {"status": "active", "round": round_no, "last_ok": rec["generated_at"],
                       "last_beat": utc_now(), "source": source, "error": None,
                       "owner_session": session_id or task.get("created_by_session")}
            ran.append({"task_id": tid, "round": round_no, "svg_bytes": rec["svg_bytes"],
                        "artifact_dir": str(out_dir), "delivered_to_user": False})
            # 待查验队列：绝不直接交付
            with atomic_pending() as pf:
                pf.write((json.dumps({"task_id": tid, "round": round_no, "goal": task["goal"],
                                      "source": source, "artifact_dir": str(out_dir),
                                      "at": rec["generated_at"], "reviewed": False}, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception as e:
            task["status"] = "interrupted"
            src = task.get("effective_source", source)
            save_task(src, task)
            hb[tid] = {"status": "interrupted", "round": round_no, "last_beat": utc_now(),
                       "source": source, "error": str(e)[:300]}
            mark_interrupted(source, tid, "round_error:" + str(e)[:180], task, session_id)
            errors.append({"task_id": tid, "error": str(e)[:300]})
    save_heartbeat(source, hb)
    receipt = {
        "status": "ok" if not errors else "partial",
        "engine": "endless-task-engine-v1", "source": source,
        "at": utc_now(), "elapsed_sec": round(time.time() - t0, 3),
        "active_tasks": len(tasks), "ran": ran, "errors": errors,
        "interrupted_detected": interrupted, "pending_interrupted": all_interrupted(),
        "max_rounds": 0, "never_deliver_direct": True,
        "wb_credit_touched": False, "paid_model_touched": False,
        "session_id": session_id,
    }
    write_json(STATE / f"LAST-RUN-{source}.json", receipt)
    # 本机状态镜像一份到 _state，避免 Z 抖动；云端成果不自动还原
    if source == "local":
        LOCAL_STATE.mkdir(parents=True, exist_ok=True)
        write_json(LOCAL_STATE / f"LAST-RUN-{source}.json", receipt)
    return receipt


class atomic_pending:
    """追加写待查验队列（短临界区）。"""
    def __enter__(self):
        self.f = open(STATE / "PENDING-REVIEW.jsonl", "ab")
        return self.f

    def __exit__(self, *args):
        try:
            self.f.flush()
            os.fsync(self.f.fileno())
        finally:
            self.f.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="执行一轮（守护每轮调用，实现永无止境）")
    ap.add_argument("--register", help="注册永无止境目标")
    ap.add_argument("--kind", default="paint")
    ap.add_argument("--source", choices=SOURCES, default="local")
    ap.add_argument("--id", help="指定任务 ID")
    ap.add_argument("--session", help="发起会话 ID")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--limit", type=int, default=1000)
    a = ap.parse_args()
    global SOURCE
    SOURCE = a.source
    if a.register:
        rec = register_goal(a.register, kind=a.kind, source=a.source,
                            task_id=a.id, owner_session=a.session)
        print(json.dumps({"registered": True, "task": rec}, ensure_ascii=False))
        return 0
    if a.status:
        print(json.dumps({"tasks": load_tasks(), "heartbeats": {s: load_heartbeat(s) for s in SOURCES},
                          "interrupted": all_interrupted(),
                          "pending_review": (STATE / "PENDING-REVIEW.jsonl").exists()}, ensure_ascii=False, indent=2))
        return 0
    if a.once or True:
        r = run_once(source=a.source, limit=a.limit, session_id=a.session)
        print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
