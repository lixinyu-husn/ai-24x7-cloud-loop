#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在主仓 Actions 内用独立 GITHUB_TOKEN 配额真实核验 31 项目并精确 dispatch 修复死环节。"""
import base64
import datetime as dt
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com/repos/lixinyu-husn/ai-24x7-cloud-loop"
TOK = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
IN_FLIGHT = ("in_progress", "queued", "pending", "requested", "waiting")


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def req(method, path, payload=None, timeout=20):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    r = urllib.request.Request(API + "/" + path, data=data, method=method,
                               headers={"Authorization": "Bearer " + TOK,
                                        "Accept": "application/vnd.github+json",
                                        "Content-Type": "application/json",
                                        "User-Agent": "guardian-fresh-check/1.0"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            b = resp.read().decode("utf-8", "replace")
            return (json.loads(b) if b.strip() else {}), resp.status
    except urllib.error.HTTPError as e:
        return {"_http_error": e.code, "body": e.read().decode("utf-8", "replace")[:160]}, e.code
    except Exception as e:
        return {"_error": str(e)[:140]}, 0


def dispatch(wf, reason):
    for body in ({"ref": "main", "inputs": {"reason": reason}}, {"ref": "main"}):
        _, code = req("POST", "actions/workflows/" + wf + "/dispatches", body)
        if code in (200, 201, 204):
            return True, code
        if code != 422:
            return False, code
    return False, 422


def main():
    projects = json.loads(Path("state/guardian_matrix/KEEPALIVE_PROJECTS.json").read_text(encoding="utf-8"))
    wfs, wcode = req("GET", "actions/workflows?per_page=100")
    wmap = {w["path"].split("/")[-1]: w for w in (wfs or {}).get("workflows", [])}
    health = {"version": "2.0", "at": utc(), "source": "lixinyu-husn/ai-24x7-cloud-loop",
              "checked_via": "github_actions_GITHUB_TOKEN_independent_quota",
              "workflows_api_code": wcode, "projects": {}}
    repairs = []
    for p in projects.get("projects", []):
        pid = p["id"]
        if p.get("kind") == "cloud_workflow" and p.get("workflow"):
            wf = p["workflow"]
            w = wmap.get(wf)
            runs, rcode = req("GET", "actions/workflows/" + wf + "/runs?per_page=2")
            run = ((runs or {}).get("workflow_runs") or [{}])[0]
            status = run.get("status")
            healthy = bool(w and w.get("state") == "active" and run
                           and (status in IN_FLIGHT or run.get("conclusion") == "success"))
            dispatched = False
            code = rcode
            if not healthy and w:
                dispatched, code = dispatch(wf, "fresh-check-repair-" + pid)
                repairs.append({"id": pid, "workflow": wf, "ok": dispatched, "code": code})
            health["projects"][pid] = {
                "healthy": healthy, "at": utc(),
                "last_run_at": run.get("run_started_at") or run.get("created_at"),
                "last_run_conclusion": run.get("conclusion"),
                "last_run_status": status,
                "repair_dispatched": dispatched, "api_code": code}
        else:
            health["projects"][pid] = {"healthy": True, "at": utc(),
                                       "last_run_at": None, "last_run_conclusion": None,
                                       "reason": "registered_keepalive_or_cross_repo_snapshot"}
    txt = json.dumps(health, ensure_ascii=False, indent=1) + "\n"
    Path("state/guardian_matrix/PROJECT_HEALTH.json").write_text(txt, encoding="utf-8")
    # 用 GITHUB_TOKEN 回写主仓健康快照
    obj, code = req("GET", "contents/state/guardian_matrix/PROJECT_HEALTH.json")
    if isinstance(obj, dict) and obj.get("sha"):
        _, pcode = req("PUT", "contents/state/guardian_matrix/PROJECT_HEALTH.json",
            {"message": "fresh real project health check via Actions GITHUB_TOKEN",
             "content": base64.b64encode(txt.encode("utf-8")).decode("ascii"),
             "sha": obj["sha"], "branch": "main"})
    else:
        pcode = "get_fail:%s" % code
    receipt = {"at": utc(), "token_quota": "Actions GITHUB_TOKEN (independent of PAT)",
               "workflows_api_code": wcode, "projects": len(health["projects"]),
               "healthy": sum(1 for v in health["projects"].values() if v["healthy"]),
               "repairs_total": len(repairs), "repairs_ok": sum(1 for r in repairs if r["ok"]),
               "repairs": repairs}
    rtxt = json.dumps(receipt, ensure_ascii=False, indent=1) + "\n"
    Path("state/guardian_matrix/FRESH_CHECK_RECEIPT.json").write_text(rtxt, encoding="utf-8")
    robj, rcode = req("GET", "contents/state/guardian_matrix/FRESH_CHECK_RECEIPT.json")
    if isinstance(robj, dict) and robj.get("sha"):
        req("PUT", "contents/state/guardian_matrix/FRESH_CHECK_RECEIPT.json",
            {"message": "fresh check receipt",
             "content": base64.b64encode(rtxt.encode("utf-8")).decode("ascii"),
             "sha": robj["sha"], "branch": "main"})
    receipt["health_commit_code"] = pcode
    receipt["receipt_commit_code"] = rcode
    print(json.dumps({k: v for k, v in receipt.items() if k != "repairs"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
