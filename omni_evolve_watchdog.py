# -*- coding: utf-8 -*-
"""全知系统 · 信息池十分线永生守望：心跳巡检 + 缺线 dispatch + 三角心跳。"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import omni_cloud_evolution as E

MAX_AGE = 20 * 60
PFX = E.PFX


def fetch_json(rel):
    import base64
    try:
        d = E.api("GET", "/contents/" + rel, retries=3)
        return json.loads(base64.b64decode(d["content"]).decode("utf-8"))
    except Exception:
        return {}


def main():
    now = dt.datetime.now(dt.timezone.utc)
    lines, stale = [], []
    for i in range(1, E.PHYSICAL_LINES + 1):
        hb = fetch_json(PFX + "lines/line-%02d/HEARTBEAT.json" % i)
        age = 999999
        try:
            age = int((now - dt.datetime.fromisoformat(hb["at"].replace("Z", "+00:00"))).total_seconds())
        except Exception:
            pass
        lines.append({"line": i, "at": hb.get("at", ""), "age_sec": age, "healthy": age <= MAX_AGE})
        if age > MAX_AGE:
            stale.append(i)
    dispatched = []
    # E-修复30：每 5 分钟最多 dispatch 1 条缺线，避免多线同时抢租约互相 SKIP
    pick = sorted(stale, key=lambda n: (n - now.minute) % E.PHYSICAL_LINES)[:1]
    for i in pick:
        try:
            E.api("POST", "/actions/workflows/omni-evolve-line-%02d.yml/dispatches" % i, {"ref": E.BRANCH})
            dispatched.append(i)
        except Exception as e:
            print("DISPATCH_FAIL line=%02d %s" % (i, e), flush=True)
    out = {"system": E.SYSTEM_NAME, "pool": E.POOL_NAME, "at": E.utc(),
           "lines_total": E.PHYSICAL_LINES, "healthy": E.PHYSICAL_LINES - len(stale),
           "stale": stale, "dispatched": dispatched, "max_age_sec": MAX_AGE, "lines": lines}
    changes = [
        (PFX + "WATCHDOG.json", E.jraw(out)),
        (PFX + "HEARTBEAT.json", E.jraw({"system": E.SYSTEM_NAME, "pool": E.POOL_NAME,
                                         "at": E.utc(), "healthy": E.PHYSICAL_LINES - len(stale),
                                         "lines_total": E.PHYSICAL_LINES, "dispatched": dispatched})),
    ]
    for rel, raw in changes:
        E.put_contents(rel, raw, "全知系统·信息池守望 " + rel)
    print("WATCHDOG healthy=%d/%d stale=%s dispatched=%s" %
          (E.PHYSICAL_LINES - len(stale), E.PHYSICAL_LINES, stale, dispatched), flush=True)


if __name__ == "__main__":
    main()
