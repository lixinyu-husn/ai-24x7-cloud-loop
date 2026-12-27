#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端验收：镜像完整性 / 密文零明文 / 开机对接 / 24x7 云端运行 / 逐条对照。"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_core as mc

MIRROR = mc.MIRROR_ROOT
NODE = mc.NODE
STATE = mc.STATE_DIR


def load_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


def main():
    mpath = MIRROR / "MANIFEST.json"
    man = load_json(mpath, {})
    files = man.get("files", [])
    ok = bad = missing = 0
    for item in files:
        p = MIRROR / "files" / item["rel"]
        if not p.exists():
            missing += 1
        elif mc.sha256_file(p) == item.get("sha256"):
            ok += 1
        else:
            bad += 1

    vpath = MIRROR / "vault" / "vault.enc"
    vault_blob = vpath.read_bytes() if vpath.exists() else b""
    # 零明文检测（密码学格式校验，非子串误报）：每个 ciphertext 必须为合法 Fernet token
    import base64
    leaked = []
    fernet_ok = 0
    try:
        vobj = json.loads(vault_blob.decode("utf-8"))
        tokens = [e["ciphertext"] for e in vobj.get("entries", [])]
        if vobj.get("env_ciphertext"):
            tokens.append(vobj["env_ciphertext"])
        for tok in tokens:
            try:
                raw = base64.urlsafe_b64decode(tok.encode("ascii") + b"=" * (-len(tok) % 4))
                if len(raw) >= 57 and raw[0] == 0x80:
                    fernet_ok += 1
                else:
                    leaked.append("invalid_fernet_frame")
            except Exception:
                leaked.append("invalid_base64_token")
    except Exception:
        leaked.append("vault_not_json")
    vidx = load_json(MIRROR / "VAULT-INDEX.json", {})
    env = load_json(MIRROR / "ENVIRONMENT.json", {})
    led = load_json(MIRROR / "LEDGER" / "TASKS_AND_RESULTS.json", {})

    wf = subprocess.run(["gh", "api", "repos/lixinyu-husn/ai-24x7-cloud-loop/actions/workflows"],
                        capture_output=True, text=True, timeout=25)
    workflows = []
    try:
        workflows = [{"name": w["name"], "state": w["state"]}
                     for w in json.loads(wf.stdout).get("workflows", [])]
    except Exception:
        pass
    runs = subprocess.run(["gh", "api", "repos/lixinyu-husn/ai-24x7-cloud-loop/actions/runs?per_page=10"],
                          capture_output=True, text=True, timeout=25)
    run_list = []
    try:
        run_list = [{"id": r["id"], "name": r["name"], "event": r["event"],
                     "status": r["status"], "conclusion": r["conclusion"],
                     "started": r["run_started_at"]}
                    for r in json.loads(runs.stdout).get("workflow_runs", [])]
    except Exception:
        pass

    startup = mc.HOME / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    def load_state(name):
        return load_json(STATE / name) or load_json(mc.LOCAL_STATE / name) or {}
    boot = load_state("BOOT-RECONNECT-RECEIPT.json")
    install = load_state("INSTALL-BOOT-RECONNECT.json")
    cloud_audit = load_json(MIRROR / "CLOUD_AUDIT.json", {})

    checks = {
        "full_index": {"ok": man.get("full_index_count", 0) > 0,
                       "count": man.get("full_index_count", 0)},
        "mirror_files_sha256": {"ok": bad == 0 and missing == 0 and ok == len(files),
                                "ok_files": ok, "bad": bad, "missing": missing, "total": len(files)},
        "encrypted_vault": {"ok": vidx.get("entry_count", 0) > 0 and not leaked
                            and fernet_ok == vidx.get("entry_count", 0) + 1
                            and "fernet-vault-v1" in (vpath.read_text(encoding="utf-8", errors="replace")[:200] if vpath.exists() else ""),
                            "entries": vidx.get("entry_count", 0), "env_keys": len(vidx.get("env_key_names", [])),
                            "cipher_bytes": len(vault_blob), "valid_fernet_tokens": fernet_ok,
                            "plaintext_leaks": leaked},
        "environment_topology": {"ok": bool(env.get("skills")),
                                 "skills": env.get("skill_count"), "apps": len(env.get("apps", [])),
                                 "scheduled_tasks": env.get("scheduled_task_count"),
                                 "startup_items": len(env.get("startup_items", [])),
                                 "ports": env.get("local_gateway_ports"),
                                 "cloud_pool_lanes": env.get("cloud_pool_lanes")},
        "tasks_results_preserved": {"ok": len(led.get("tasks", [])) > 0 and len(led.get("cloud_receipts", [])) > 0,
                                    "tasks": len(led.get("tasks", [])),
                                    "checkpoints": len(led.get("checkpoints", [])),
                                    "cloud_receipts": len(led.get("cloud_receipts", [])),
                                    "result_docs": len(led.get("result_docs", [])),
                                    "z_output_files": len(led.get("z_outputs", []))},
        "cloud_workflows_v2": {"ok": len(workflows) >= 3 and all(w["state"] == "active" for w in workflows),
                               "workflows": workflows},
        "cloud_run_success": {"ok": any(r.get("conclusion") == "success" for r in run_list[:3]),
                              "runs": run_list[:6]},
        "cloud_mirror_audit": {"ok": cloud_audit.get("audit", {}).get("status") == "ok",
                               "audit": cloud_audit.get("audit", {})},
        "boot_reconnect_installed": {"ok": (startup / "Z-Mirror-BootReconnect.cmd").exists()
                                     and (install.get("schtasks_rc") == 0
                                          or install.get("hkcu_run_fallback") is True),
                                     "startup_cmd": (startup / "Z-Mirror-BootReconnect.cmd").exists(),
                                     "task": install.get("scheduled_task"),
                                     "hkcu_run": install.get("hkcu_run_fallback")},
        "boot_check_only_no_autorestore": {"ok": boot.get("status") == "boot_check_only"
                                           and boot.get("restored_files") == 0,
                                           "status": boot.get("status"),
                                           "restored_files": boot.get("restored_files"),
                                           "gate_ok": boot.get("safety_gate", {}).get("ok"),
                                           "cloud_receipt_count": boot.get("cloud_results", {}).get("cloud_receipt_count")},
        "local_to_cloud_realtime": {"ok": (NODE / "mirror/tools/local_to_cloud_sync.py").exists()
                                    and (NODE / "_state/INSTALL-LOCAL-TO-CLOUD.json").exists(),
                                    "install": load_json(NODE / "_state/INSTALL-LOCAL-TO-CLOUD.json", {}),
                                    "last_sync": load_json(NODE / "_state/LOCAL-TO-CLOUD-SYNC.json", {})},
        "immortal_guard": {"ok": (NODE / "mirror/tools/immortal_guard.py").exists()
                           and (NODE / "_state/INSTALL-IMMORTAL-GUARD.json").exists(),
                           "install": load_json(NODE / "_state/INSTALL-IMMORTAL-GUARD.json", {}),
                           "last_run": load_state("IMMORTAL-GUARD-RECEIPT.json")},
        "free_model_only": {"ok": (NODE / "state/FREE-MODEL-AUDIT.json").exists()
                            and load_json(NODE / "state/FREE-MODEL-AUDIT.json", {}).get("wb_credit_touched") is False
                            and load_json(NODE / "state/FREE-MODEL-AUDIT.json", {}).get("paid_model_touched") is False,
                            "audit": load_json(NODE / "state/FREE-MODEL-AUDIT.json", {})},
        "cloud_healer_v3": {"ok": any(w["name"] == "AI 24x7 Immortal Cloud Healer (15m)" for w in workflows),
                            "workflows": [w["name"] for w in workflows],
                            "heal_chain_exists": (NODE / "state/heal_chain.jsonl").exists()},
        "endless_never_ending_engine": {"ok": (NODE / "endless_task_engine.py").exists()
                                        and all(load_json(NODE / f"state/endless/TASKS-{s}.json", {}).get("tasks")
                                                for s in ("local", "cloud"))
                                        and all(t.get("max_rounds") == 0 and t.get("deliver_direct") is False
                                                and t.get("free_only") is True
                                                for s in ("local", "cloud")
                                                for t in load_json(NODE / f"state/endless/TASKS-{s}.json", {}).get("tasks", {}).values()),
                                        "tasks": {s: len(load_json(NODE / f"state/endless/TASKS-{s}.json", {}).get("tasks", {}))
                                                  for s in ("local", "cloud")},
                                        "max_rounds": 0, "deliver_direct": False, "free_only": True},
        "endless_local_continuous": {"ok": load_json(NODE / "_state/endless/LAST-RUN-local.json", {}).get("status") == "ok"
                                     and any(r.get("round", 0) >= 3 for r in
                                             load_json(NODE / "state/endless/TASKS-local.json", {}).get("tasks", {}).values())
                                     and (NODE / "_state/INSTALL-ENDLESS-LOOP.json").exists(),
                                     "last_run": load_json(NODE / "_state/endless/LAST-RUN-local.json", {}).get("status"),
                                     "install": load_json(NODE / "_state/INSTALL-ENDLESS-LOOP.json", {}).get("scheduled_task")},
        "endless_cloud_workflow": {"ok": any("Endless Paint" in w["name"] for w in workflows),
                                   "workflow": [w["name"] for w in workflows if "Endless" in w["name"]],
                                   "cloud_runs": [{"id": r["id"], "conclusion": r.get("conclusion")}
                                                  for r in run_list[:5]]},
        "cross_session_activation": {"ok": (NODE / "cross_session_activate.py").exists()
                                     and len(load_json(NODE / "state/sessions/ACTIVATION-RECEIPT.json", {})
                                             .get("activated_sessions", [])) >= 2
                                     and not load_json(NODE / "state/sessions/ACTIVATION-RECEIPT.json", {})
                                     .get("remaining_interrupted"),
                                     "receipt": {k: load_json(NODE / "state/sessions/ACTIVATION-RECEIPT.json", {}).get(k)
                                                 for k in ("status", "new_session_id", "touched_tasks")},
                                     "pack_exists": (NODE / "state/sessions/ACTIVATION-PACK.md").exists()},
    }
    overall = all(v["ok"] for v in checks.values())
    out = {"status": "PASS" if overall else "PARTIAL",
           "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
           "checks": checks}
    mc.atomic_write_text(STATE / "VERIFICATION.json", json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({"status": out["status"],
                      "summary": {k: v["ok"] for k, v in checks.items()}}, ensure_ascii=False, indent=2))
    return 0 if overall else 1


if __name__ == "__main__":
    sys.exit(main())
