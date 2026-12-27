#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地永无止境守护单拍：每 2 分钟由 Hub-EndlessPaintLoop 调用。"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endless_task_engine as ete
import cross_session_activate as csa


def main():
    activated = []
    interrupted = ete.all_interrupted()
    if interrupted:
        r = csa.activate(list(interrupted.keys()), "LOCAL-ENDLESS-GUARD",
                         scope="local", run_round=False)
        activated = [x["session_id"] for x in r.get("activated_sessions", [])]
    run = ete.run_once(source="local", session_id="LOCAL-ENDLESS-GUARD")
    out = {
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "auto_activated_sessions": activated,
        "rounds_executed": len(run.get("ran", [])),
        "errors": run.get("errors", []),
        "status": run.get("status"),
        "wb_credit_touched": False, "paid_model_touched": False,
    }
    ete.write_json(ete.LOCAL_STATE / "ENDLESS-DAEMON-TICK.json", out)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
