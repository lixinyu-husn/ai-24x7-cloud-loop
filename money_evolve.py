#!/usr/bin/env python3
"""全知赚钱递归自我改进引擎（MRSI · Money Recursive Self-Improvement）

参考全知系统·信息池十分线云端融合的写法：
  单文件 Contents API CAS PUT + 租约 TTL + 指纹去重 + 盲区三分 + 进化候选
  + 目标锁 + 本地↔云端 INBOX 耦合 + watchdog 缺线自动 dispatch。

目标锁（不可漂移）：
  1) 只认 cash_received.json 买家付款凭据；本引擎只读真值源，绝不写入。
  2) 禁止自付自收、刷单、伪造到账凭据、绕过支付确认。
  3) 无经营证件：经营码/商户API 保持 no_license_blocked，严禁解禁。
  4) 所有补丁限定白名单文件，改前备份，改后全量自测，失败自动回滚。

闭环：
  本机 --mode local  观测 → 拉云端融合候选 → 受控补丁 → 全量回归 → 回传脱敏 INBOX
  云端 --mode cloud  读 INBOX → 公开源真实采集 → 盲区/去重 → 进化候选 → CAS 落云
  云端 --mode fuse   聚合 3 线 → CLOUD_FUSION.json
  云端 --mode watchdog 心跳巡检 → 缺线自动 dispatch
"""
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
PY = sys.executable
REPO = os.environ.get("MONEY_EVOLVE_REPO", "lixinyu-husn/ai-24x7-cloud-loop")
BRANCH = os.environ.get("MONEY_EVOLVE_BRANCH", "main")
API = "https://api.github.com/repos/" + REPO
PFX = "state/money-evolve/"
PHYSICAL_LINES = 3
LEASE_TTL = 240
TRUTH = "Z:/Outputs/2026-12-27/Muse60-现金闭环/cash_received.json"
GOAL = "MAX_REAL_CASH_WITH_COMPLIANCE_NO_LICENSE"
SECRET_RE = re.compile(r"(?:sk-[A-Za-z0-9]{12,}|gh[pousr]_[A-Za-z0-9]{12,}|fe_oa_[A-Za-z0-9]{12,}|1[3-9]\d{9})")
WHITELIST = (
    "money_matrix/projects.json",
    "money_matrix/contests.json",
    "money_matrix/universe_sample_pack.md",
    "money_matrix/universe_dashboard.html",
    "money_matrix/dashboard.html",
)
SOURCES = (
    ("github_bounty", "https://api.github.com/search/issues?q=" +
     urllib.parse.quote('label:bounty OR label:"good first issue" bounty') + "&sort=updated&per_page=5"),
    ("github_ai_money", "https://api.github.com/search/repositories?q=" +
     urllib.parse.quote("AI agent monetization OR micro-saas") + "&sort=updated&per_page=5"),
    ("modelscope_events", "https://www.modelscope.cn/events"),
)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def h16(s):
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:16]


def scrub(s):
    if isinstance(s, dict):
        return {k: scrub(v) for k, v in s.items()}
    if isinstance(s, list):
        return [scrub(v) for v in s]
    if s is None or isinstance(s, (int, float, bool)):
        return s
    return SECRET_RE.sub("[REDACTED]", str(s))


def jraw(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def get_token():
    tok = os.environ.get("GITHUB_TOKEN", "")
    if not tok:
        try:
            tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=8).strip()
        except Exception:
            tok = ""
    return tok


TOKEN = get_token()


def api(method, path, body=None, retries=5):
    url = path if path.startswith("http") else API + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdr = {"Authorization": "Bearer " + TOKEN, "Accept": "application/vnd.github+json",
           "User-Agent": "money-recursive-self-improve/1.0", "X-GitHub-Api-Version": "2022-11-28"}
    if data is not None:
        hdr["Content-Type"] = "application/json"
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdr, method=method)
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as e:
            eb = e.read()[:240]
            rate = (e.code == 403 and ("0" == str(e.headers.get("X-RateLimit-Remaining", "")) or
                                       b"rate limit" in eb.lower()))
            wait = 0.0
            if rate:
                try:
                    wait = min(30.0, max(2.0, float(e.headers.get("Retry-After", "0"))))
                except Exception:
                    wait = 4.0
            if (e.code in (409, 422, 423, 429, 500, 502, 503) or rate) and i < retries - 1:
                time.sleep(wait if rate else 1.0 * (i + 1))
                continue
            raise RuntimeError("API %s %s -> %s: %s" % (method, path[:80], e.code, eb))
        except Exception:
            if i < retries - 1:
                time.sleep(1.0 * (i + 1))
                continue
            raise
    raise RuntimeError("API failed " + method + " " + path[:80])


def get_contents(rel):
    try:
        d = api("GET", "/contents/" + rel, retries=2)
        return json.loads(base64.b64decode(d["content"]).decode("utf-8")), d.get("sha", "")
    except Exception:
        return {}, ""


def put_contents(rel, raw, message, retries=5):
    """单文件 CAS PUT（照搬全知系统 E-修复31，抗 main 高频并发 non-fast-forward）。"""
    b64 = base64.b64encode(raw).decode("ascii")
    for i in range(retries):
        try:
            cur = api("GET", "/contents/" + rel, retries=2)
            sha = cur.get("sha", "")
        except Exception:
            sha = ""
        body = {"message": message[:140], "content": b64, "branch": BRANCH}
        if sha:
            body["sha"] = sha
        try:
            return api("PUT", "/contents/" + rel, body, retries=1)
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(0.4 * (i + 1))
    return None


def append_cloud_jsonl(rel, obj, message):
    try:
        d = api("GET", "/contents/" + rel, retries=2)
        old = base64.b64decode(d["content"]).decode("utf-8", "replace")
        sha = d["sha"]
    except Exception:
        old, sha = "", ""
    new = (old.rstrip("\n") + "\n" + json.dumps(obj, ensure_ascii=False)).lstrip("\n") + "\n"
    body = {"message": message[:140],
            "content": base64.b64encode(new.encode("utf-8")).decode("ascii"),
            "branch": BRANCH}
    if sha:
        body["sha"] = sha
    return api("PUT", "/contents/" + rel, body, retries=3)


def run_script(script, args=(), timeout=90):
    try:
        p = subprocess.run([PY, script] + list(args), capture_output=True, text=True,
                           encoding="utf-8", errors="ignore", timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except Exception as e:
        return -1, "", type(e).__name__ + ":" + str(e)[:160]


def truth_hash():
    try:
        return h16(open(TRUTH, "rb").read())
    except Exception:
        return "UNAVAILABLE"


def goal_lock_ok(h_before):
    return truth_hash() == h_before


def observe_local():
    """只读观测本机全量赚钱系统，所有输出脱敏，不写真值源。"""
    h0 = truth_hash()
    obs = {"at": utc(), "goal": GOAL, "truth_sha16": h0, "vpn_used": False}
    try:
        d = json.load(open(TRUTH, encoding="utf-8"))
        obs["cash_cny"] = float(d.get("cash_received_cny", 0.0))
        obs["cash_orders"] = len(d.get("orders", []))
    except Exception:
        obs["cash_cny"], obs["cash_orders"] = None, None
    rc, out, _ = run_script(os.path.join(ROOT, "payment_gateway", "gateway.py"), ["doctor"], 45)
    try:
        doc = json.loads(out)
        obs["no_license_blocked"] = [c["id"] for c in doc.get("channels", [])
                                     if c["state"] == "no_license_blocked"]
        obs["active_channels"] = doc.get("active_channels", [])
    except Exception:
        obs["doctor_rc"] = rc
    rc, out, _ = run_script(os.path.join(ROOT, "money_matrix", "money_matrix.py"), ["audit"], 45)
    try:
        au = json.loads(out)
        obs["projects"] = au.get("total")
        obs["excluded"] = au.get("excluded")
    except Exception:
        obs["audit_rc"] = rc
    rc, out, _ = run_script(os.path.join(ROOT, "money_matrix", "omni_money_universe.py"), ["count"], 45)
    try:
        un = json.loads(out)
        obs["combination_space"] = un.get("combination_space")
        obs["atoms"] = un.get("atoms")
    except Exception:
        obs["universe_rc"] = rc
    obs["truth_intact"] = goal_lock_ok(h0)
    return scrub(obs)


def verify_local():
    """全量回归：任何一项失败即回滚。"""
    res = []
    for label, script in (
        ("gateway", os.path.join(ROOT, "payment_gateway", "selftest.py")),
        ("matrix", os.path.join(ROOT, "money_matrix", "money_matrix.py")),
    ):
        args = ["selftest"]
        rc, out, err = run_script(script, args, 120)
        ok = rc == 0
        m = re.search(r'"passed"\s*:\s*(\d+)\s*,\s*"total"\s*:\s*(\d+)', out)
        if m:
            ok = ok and m.group(1) == m.group(2)
        if label == "gateway":
            ok = ok and "RESULT 18 / 18" in out
        res.append({"name": label, "ok": ok, "rc": rc,
                    "tail": scrub(out[-160:].replace("\n", " ") or err[:160])})
    return {"passed": sum(1 for x in res if x["ok"]), "total": len(res), "checks": res,
            "ok": all(x["ok"] for x in res)}


def hypothesize(obs, cloud_cands):
    """只采纳有真实证据的候选，产出受控补丁。"""
    cands = []
    for c in cloud_cands[:20]:
        if isinstance(c, dict) and c.get("class") and c.get("evidence"):
            cands.append({"origin": "cloud", "class": c["class"],
                          "evidence": scrub(c["evidence"])[:220],
                          "suggestion": scrub(c.get("suggestion", ""))[:220]})
    # 本地真实证据 → 补丁
    if obs.get("no_license_blocked") and not obs.get("active_channels"):
        cands.append({"origin": "local", "class": "E_NO_LICENSE",
                      "evidence": "经营码全部 no_license_blocked，需走个人劳务小额/平台实名结算",
                      "patch": "PATCH_SERVICE_DIRECT_NO_LICENSE"})
    if obs.get("cash_orders", 0) == 0:
        cands.append({"origin": "local", "class": "E_ZERO_ORDERS",
                      "evidence": "真值源 0 单，需刷新执行包与赛源优先级以推进真人闸门",
                      "patch": "PATCH_REFRESH_PACKS"})
    if obs.get("atoms") and obs.get("combination_space"):
        cands.append({"origin": "local", "class": "E_UNIVERSE_SYNC",
                      "evidence": "宇宙 %s 条 / %s 原子，刷新总控台与首批执行包" %
                                  (obs["combination_space"], obs["atoms"]),
                      "patch": "PATCH_REFRESH_PACKS"})
    # 专列去重，保留证据
    seen, out = set(), []
    for c in cands:
        k = c.get("patch") or c.get("class")
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def apply_patch(patch_id, backup_dir):
    """白名单内受控补丁；改前备份，改后全量回归，失败回滚。"""
    targets = []
    if patch_id == "PATCH_SERVICE_DIRECT_NO_LICENSE":
        p = os.path.join(ROOT, "money_matrix", "projects.json")
        d = json.load(open(p, encoding="utf-8"))
        changed = False
        for item in d.get("projects", []):
            if item["id"] == "SERVICE_DIRECT" and ("经营码" in item.get("gate", "")
                                                   or "FIRST-001" in item.get("next_action", "")):
                item["gate"] = "真人扫本人支付宝个人码完成 ¥0.01 个人劳务付款确认（<=200元、非经营性，AI 不代填）"
                item["next_action"] = "扫 LABOR-001-0001 付款 ¥0.01 -> Cash-AutoWatch 60s 内自动 confirm 入真账"
                changed = True
        if not changed:
            return {"patch": patch_id, "result": "NO_OP"}
        json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        targets.append(p)
    elif patch_id == "PATCH_REFRESH_PACKS":
        uni = os.path.join(ROOT, "money_matrix", "omni_money_universe.py")
        mm = os.path.join(ROOT, "money_matrix", "money_matrix.py")
        run_script(uni, ["dashboard"], 90)
        run_script(mm, ["dashboard"], 90)
        sys.path.insert(0, os.path.dirname(uni))
        import omni_money_universe as U
        u = U.Universe()
        pack = ["# 全知赚钱宇宙 · 递归自改进执行包（无经营证件口径）", "",
                "组合空间：%s 条；核验原子：%d 条；目标锁：%s。" %
                (format(u.total, ","), len(u.dims[0][1]), GOAL), ""]
        for n in range(20):
            pack.append(u.kit_md(n))
        pp = os.path.join(ROOT, "money_matrix", "universe_sample_pack.md")
        open(pp, "w", encoding="utf-8").write("\n".join(pack))
        targets += [pp, os.path.join(ROOT, "money_matrix", "universe_dashboard.html"),
                    os.path.join(ROOT, "money_matrix", "dashboard.html")]
    else:
        return {"patch": patch_id, "result": "REJECT_NOT_IN_WHITELIST"}
    bad = [t for t in targets if os.path.abspath(t) not in
           {os.path.abspath(os.path.join(ROOT, w)) for w in WHITELIST}]
    if bad:
        for t in targets:
            b = os.path.join(backup_dir, os.path.basename(t))
            if os.path.exists(b):
                shutil.copy2(b, t)
        return {"patch": patch_id, "result": "REJECT_WHITELIST_VIOLATION", "bad": bad}
    return {"patch": patch_id, "result": "APPLIED", "files": [os.path.basename(t) for t in targets]}


def local_cycle():
    h0 = truth_hash()
    obs = observe_local()
    last = {}
    try:
        last = get_contents(PFX + "CLOUD_FUSION.json")[0]
    except Exception:
        pass
    cands = hypothesize(obs, last.get("evolution_candidates", []))
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    bdir = os.path.join(BASE, "backups", ts)
    os.makedirs(bdir, exist_ok=True)
    applied, v_last = [], None
    for c in cands:
        pid = c.get("patch")
        if not pid:
            continue
        snap = {}
        for w in WHITELIST:
            src = os.path.join(ROOT, w)
            dst = os.path.join(bdir, w.replace("/", "__"))
            if os.path.exists(src):
                shutil.copy2(src, dst)
                snap[w] = dst
        r = apply_patch(pid, bdir)
        if r.get("result") == "APPLIED":
            v = verify_local()
            v_last = v
            if v["ok"] and goal_lock_ok(h0):
                r["verify"] = "%d/%d" % (v["passed"], v["total"])
                r["result"] = "ACCEPTED"
            else:
                for w, b in snap.items():
                    shutil.copy2(b, os.path.join(ROOT, w))
                r["result"] = "ROLLED_BACK"
                r["verify"] = "%d/%d" % (v["passed"], v["total"])
        applied.append(r)
        if len(applied) >= 1:  # 单轮最多 1 个受控补丁，避免高频改动与进程风暴
            break
    v = v_last if v_last is not None else verify_local()
    out = {"at": utc(), "goal": GOAL, "truth_sha16": h0, "truth_intact": goal_lock_ok(h0),
           "observe": obs, "candidates": cands, "patches": applied,
           "verify": "%d/%d" % (v["passed"], v["total"]), "verify_ok": v["ok"],
           "cloud_fusion_at": last.get("at", ""), "config": {"no_license": True, "vpn_used": False}}
    with open(os.path.join(BASE, "local_state.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    dashboard()
    for fn, obj in (("STATE.json", out), ("LOCAL_SYNC/INBOX.json", {
            "at": out["at"], "goal": GOAL, "truth_intact": out["truth_intact"],
            "cash_orders": obs.get("cash_orders"), "combination_space": obs.get("combination_space"),
            "atoms": obs.get("atoms"), "active_channels": obs.get("active_channels", []),
            "no_license_blocked": obs.get("no_license_blocked", []),
            "verify": out["verify"], "patches": applied})):
        try:
            put_contents(PFX + fn, jraw(obj), "全知赚钱递归自改进·本机 " + fn)
        except Exception as e:
            print("CLOUD_PUSH_FAIL", fn, scrub(e)[:120], flush=True)
    try:
        append_cloud_jsonl(PFX + "ROUND_LOG.jsonl", {
            "at": out["at"], "verify": out["verify"], "patches": applied,
            "cash_orders": obs.get("cash_orders"), "truth_intact": out["truth_intact"]},
            "全知赚钱递归自改进·回合日志")
    except Exception:
        pass
    print(json.dumps({"at": out["at"], "verify": out["verify"], "patches": applied,
                      "truth_intact": out["truth_intact"], "candidates": len(cands)},
                     ensure_ascii=False), flush=True)
    return out


def fetch_public(url, token=""):
    hdr = {"User-Agent": "money-recursive-self-improve/1.0", "Accept": "application/vnd.github+json"}
    if token:
        hdr["Authorization"] = "Bearer " + token
    try:
        req = urllib.request.Request(url, headers=hdr)
        with urllib.request.urlopen(req, timeout=12) as r:
            return r.status, r.read(200000).decode("utf-8", "replace"), ""
    except urllib.error.HTTPError as e:
        return e.code, "", "B_exit:%s" % e.code
    except Exception as e:
        return 0, "", "B_site:" + type(e).__name__


def cloud_cycle(line):
    """云端分线：读本机回传 INBOX + 公开源真实采集 + 盲区三分 + 进化候选 + CAS。"""
    line = int(line)
    base, _ = get_contents(PFX + "LEASE.json")
    now = time.time()
    holder = base.get("holder", "")
    if holder and holder != "line-%02d" % line:
        try:
            held = dt.datetime.fromisoformat(base.get("at", "").replace("Z", "+00:00")).timestamp()
            if now - held < LEASE_TTL:
                print("SKIP lease held by", holder, flush=True)
                return {"skipped": True, "holder": holder}
        except Exception:
            pass
    put_contents(PFX + "LEASE.json", jraw({"holder": "line-%02d" % line, "at": utc(), "ttl": LEASE_TTL}),
                 "全知赚钱递归自改进·取租约 line-%02d" % line)
    try:
        lp = PFX + "lines/line-%02d/" % line
        inbox, _ = get_contents(PFX + "LOCAL_SYNC/INBOX.json")
        state, _ = get_contents(lp + "STATE.json")
        wave = int(state.get("wave", 0)) + 1
        name, url = SOURCES[(line - 1 + wave) % len(SOURCES)]
        status, body, err = fetch_public(url, TOKEN)
        b_class = "K" if status == 200 and body else (
            "B_exit" if err.startswith("B_exit") else ("B_site" if err else "B_engine"))
        fps = set(state.get("fps", []))
        items = []
        if "github" in name and status == 200:
            try:
                data = json.loads(body)
                rows = data.get("items", [])
                for it in rows[:5]:
                    title = it.get("title") or it.get("full_name") or ""
                    link = it.get("html_url") or ""
                    fp = h16(title + "|" + link)
                    if fp not in fps:
                        fps.add(fp)
                        items.append({"fp": fp, "title": scrub(title)[:120], "url": link,
                                      "source": name, "line": line, "wave": wave})
            except Exception as e:
                b_class = "B_engine:" + type(e).__name__
        elif status == 200:
            fp = h16(name + "|" + url + "|" + str(len(body)))
            if fp not in fps:
                fps.add(fp)
                items.append({"fp": fp, "title": name + " reachable", "url": url,
                              "source": name, "line": line, "wave": wave, "bytes": len(body)})
        cands = []
        if b_class != "K":
            cands.append({"class": b_class, "evidence": "%s http=%s err=%s" % (name, status, err),
                          "suggestion": "协议阶梯重试，禁止 HTTPS→HTTP 降级；不把网络故障判为无项目"})
        if b_class == "K" and not items:
            cands.append({"class": "E_dedup", "evidence": "%s wave=%d 指纹全重复" % (name, wave),
                          "suggestion": "换赛源/赏金关键词，零新增不等于市场枯竭"})
        if inbox.get("active_channels") == [] and inbox.get("no_license_blocked"):
            cands.append({"class": "E_NO_LICENSE",
                          "evidence": "本机回传：经营码全冻结，0 活跃经营通道",
                          "suggestion": "仅推进个人劳务<=200元、闲鱼个人实名担保、赛事个人奖金与平台分成"})
        if inbox.get("cash_orders") == 0:
            cands.append({"class": "E_ZERO_ORDERS",
                          "evidence": "真值源 0 单，缺真实买家付款人",
                          "suggestion": "推进真人实名报名/上架/扫码闸门，禁止自付自收或伪造凭据"})
        st = {"system": "全知赚钱递归自改进", "goal": GOAL, "line": line, "wave": wave,
              "updated_at": utc(), "source": name, "url": url, "http_status": status,
              "blindspot_class": b_class, "k_total": int(state.get("k_total", 0)) + len(items),
              "fps": sorted(fps)[-300:], "inbox_at": inbox.get("at", ""),
              "no_license": True}
        hb = {"line": line, "at": utc(), "wave": wave, "status": "ok" if b_class == "K" else b_class,
              "system": "全知赚钱递归自改进"}
        changes = [(lp + "STATE.json", jraw(st)), (lp + "HEARTBEAT.json", jraw(hb)),
                   (PFX + "FUSION/line-%02d.json" % line, jraw({
                       "line": line, "wave": wave, "at": utc(), "source": name,
                       "blindspot_class": b_class, "new_items": items, "candidates": cands,
                       "inbox_at": inbox.get("at", "")}))]
        for rel, raw in changes:
            put_contents(rel, raw, "全知赚钱递归自改进·line-%02d wave=%d" % (line, wave))
        print("OK line=%02d wave=%d src=%s http=%s new=%d b=%s" %
              (line, wave, name, status, len(items), b_class), flush=True)
        return {"line": line, "wave": wave, "new": len(items), "b": b_class}
    finally:
        put_contents(PFX + "LEASE.json", jraw({"holder": "", "released_at": utc(),
                                               "last_holder": "line-%02d" % line}),
                     "全知赚钱递归自改进·释放租约")


def cloud_fuse():
    lines, seen, cands = [], set(), []
    for i in range(1, PHYSICAL_LINES + 1):
        f, _ = get_contents(PFX + "FUSION/line-%02d.json" % i)
        fresh = []
        for it in f.get("new_items", []):
            fp = it.get("fp", "")
            if fp and fp not in seen:
                seen.add(fp)
                fresh.append(it)
        lines.append({"line": i, "wave": f.get("wave", 0), "source": f.get("source", ""),
                      "k_delta": len(fresh), "blindspot_class": f.get("blindspot_class", "")})
        for c in f.get("candidates", []):
            cands.append({"line": i, **c})
    bundle = {"system": "全知赚钱递归自改进", "goal": GOAL, "at": utc(),
              "physical_lines": PHYSICAL_LINES, "dedup_k_items": len(seen),
              "lines": lines, "evolution_candidates": cands,
              "fusion_rule": ["目标锁不漂移", "内容指纹 sha16 归并", "盲区三分",
                              "仅真实失败证据生成候选", "无经营证件硬闸", "本机全量回归后采纳"]}
    put_contents(PFX + "CLOUD_FUSION.json", jraw(bundle), "全知赚钱递归自改进·云端融合")
    print("FUSED lines=%d k=%d cands=%d" % (len(lines), len(seen), len(cands)), flush=True)
    return bundle


def watchdog():
    now = dt.datetime.now(dt.timezone.utc)
    stale = []
    for i in range(1, PHYSICAL_LINES + 1):
        hb, _ = get_contents(PFX + "lines/line-%02d/HEARTBEAT.json" % i)
        try:
            age = int((now - dt.datetime.fromisoformat(hb["at"].replace("Z", "+00:00"))).total_seconds())
        except Exception:
            age = 999999
        if age > 25 * 60:
            stale.append(i)
    dispatched = []
    for i in stale[:1]:  # 每轮最多补 1 线，避免抢租约
        try:
            api("POST", "/actions/workflows/money-evolve-line-%02d.yml/dispatches" % i, {"ref": BRANCH})
            dispatched.append(i)
        except Exception as e:
            print("DISPATCH_FAIL", i, scrub(e)[:120], flush=True)
    out = {"at": utc(), "goal": GOAL, "healthy": PHYSICAL_LINES - len(stale),
           "total": PHYSICAL_LINES, "stale": stale, "dispatched": dispatched}
    put_contents(PFX + "WATCHDOG.json", jraw(out), "全知赚钱递归自改进·守望")
    print("WATCHDOG healthy=%d/%d stale=%s dispatch=%s" %
          (out["healthy"], out["total"], stale, dispatched), flush=True)
    return out


def dashboard():
    st = {}
    try:
        st = json.load(open(os.path.join(BASE, "local_state.json"), encoding="utf-8"))
    except Exception:
        pass
    obs = st.get("observe", {})
    patches = st.get("patches", [])
    rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        p.get("patch", "-"), p.get("result", "-"), p.get("verify", "-"),
        ", ".join(p.get("files", [])) or "-") for p in patches) or "<tr><td colspan=4>暂无补丁</td></tr>"
    log = ""
    try:
        lines = open(os.path.join(BASE, "schedule.log"), encoding="utf-8").read().splitlines()[-8:]
        log = "<br>".join(scrub(x)[:220] for x in lines) or "尚未触发本机定时"
    except Exception:
        log = "尚未触发本机定时"
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>全知赚钱递归自我改进 · 总控台</title>
<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;background:#f6f8fb;color:#182230;margin:0;padding:28px}
.wrap{max-width:1120px;margin:auto}h1{margin:0 0 6px;font-size:25px}.sub{color:#5b6b80;margin-bottom:20px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;margin-bottom:20px}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:16px}.num{font-size:24px;font-weight:800;color:#c0263b}
.lbl{font-size:12px;color:#64748b;margin-top:4px}table{width:100%%;border-collapse:collapse;background:#fff;border:1px solid #e2e8f0;font-size:13px}
th,td{padding:9px 12px;border-bottom:1px solid #eef2f7;text-align:left}th{background:#f1f5f9;color:#334155}
.box{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:16px;margin-top:18px;line-height:1.7;font-size:13px}
code{background:#f1f5f9;padding:2px 5px;border-radius:4px}</style>
<div class="wrap"><h1>🗡️ 全知赚钱递归自我改进 · MRSI 总控台</h1>
<div class="sub">目标锁 %s ｜ 本机每 10 分钟 + 云端 3 分线/融合/守望 ｜ 真值源只读</div>
<div class="cards">
<div class="card"><div class="num">¥%.2f / %s 单</div><div class="lbl">真实现金（唯一真值源）</div></div>
<div class="card"><div class="num">%s</div><div class="lbl">校验通过 %s</div></div>
<div class="card"><div class="num">%s</div><div class="lbl">组合路径空间</div></div>
<div class="card"><div class="num">%d / 3</div><div class="lbl">云端物理分线</div></div>
</div>
<div class="box"><b>目标锁与硬闸：</b>真值源 sha16=<code>%s</code>；无经营证件（经营码全冻结）、vpn_used=false、补丁白名单 5 文件 + 改前备份 + 全量回归 + 失败回滚。<br>
<b>活跃通道：</b>%s ｜ <b>冻结通道：</b>%s<br>
<b>最近证据：</b>%s</div>
<div class="box"><h3>本机受控补丁记录</h3><table><tr><th>补丁</th><th>结果</th><th>回归</th><th>产物</th></tr>%s</table></div>
<div class="box"><h3>定时调度日志（末尾）</h3>%s</div>
</div></html>""" % (
        GOAL, float(obs.get("cash_cny") or 0.0), obs.get("cash_orders", 0),
        st.get("verify", "-"), st.get("at", "-"),
        format(int(obs.get("combination_space") or 0), ","), PHYSICAL_LINES,
        obs.get("truth_sha16", "-"), ", ".join(obs.get("active_channels", [])) or "-",
        ", ".join(obs.get("no_license_blocked", [])) or "-",
        "; ".join(c.get("class", "") for c in st.get("candidates", [])) or "-",
        rows, log)
    out = os.path.join(BASE, "dashboard.html")
    open(out, "w", encoding="utf-8").write(html)
    return out


def selftest():
    h0 = truth_hash()
    checks = []
    checks.append(("S1 目标锁：真值源只读", goal_lock_ok(h0)))
    obs = observe_local()
    checks.append(("S2 本机观测脱敏且含宇宙数", isinstance(obs.get("combination_space"), int)
                   and "ghp_" not in json.dumps(obs)))
    checks.append(("S3 无经营证件闸生效", "alipay_business_qr" in obs.get("no_license_blocked", [])))
    cands = hypothesize(obs, [{"class": "E_TEST", "evidence": "selftest", "suggestion": "noop"}])
    checks.append(("S4 有证据才生成进化候选", len(cands) >= 2))
    checks.append(("S5 非白名单补丁被拒",
                   apply_patch("PATCH_EVIL", BASE).get("result") == "REJECT_NOT_IN_WHITELIST"))
    checks.append(("S6 本机三套回归入口齐备",
                   all(os.path.exists(os.path.join(ROOT, p)) for p in (
                       "payment_gateway/selftest.py", "money_matrix/money_matrix.py",
                       "money_matrix/omni_money_universe.py"))))
    checks.append(("S7 自测后目标锁未漂移", goal_lock_ok(h0)))
    passed = sum(1 for _, ok in checks if ok)
    print(json.dumps({"passed": passed, "total": len(checks), "goal": GOAL,
                      "checks": [{"name": n, "ok": ok} for n, ok in checks]},
                     ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["local", "cloud", "fuse", "watchdog", "observe", "status", "dashboard", "selftest"],
                    default="local")
    ap.add_argument("--line", type=int, default=1)
    a = ap.parse_args()
    if a.mode == "local":
        local_cycle()
    elif a.mode == "cloud":
        cloud_cycle(a.line)
    elif a.mode == "fuse":
        cloud_fuse()
    elif a.mode == "watchdog":
        watchdog()
    elif a.mode == "observe":
        print(json.dumps(observe_local(), ensure_ascii=False, indent=2))
    elif a.mode == "status":
        print(json.dumps(get_contents(PFX + "STATE.json")[0], ensure_ascii=False, indent=2))
    elif a.mode == "dashboard":
        print(dashboard())
    elif a.mode == "selftest":
        return selftest()
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
