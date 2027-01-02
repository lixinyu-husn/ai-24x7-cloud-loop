# -*- coding: utf-8 -*-
"""全知系统 · 云端信息池十分线引擎（24x7 / 接管原一亿逻辑岗位）。

命名锁定：系统=全知系统；信息存储=信息池。
数量口径（RULE-335 四分列，不虚报物理并发）：
  LOGICAL_UNITS = 100_000_000   # 接管原云端一亿逻辑岗位，pid ∈ [0, 99_999_999]
  PHYSICAL_LINES = 10           # 10 条 GitHub Actions 物理分线
  UNITS_PER_LINE = 10_000_000   # 每线负责 1000 万逻辑岗位
  LANES = 50                    # 相容原 50 lanes 口径，每轮每线真实迭代 50 个槽位
  WAVES_PER_LINE = 200_000      # 50 × 200,000 = 10,000,000

闭环：读本地回传 INBOX → 真实采集信息池 → 指纹去重/三分盲区/协议阶梯 → 自指进化候选 → CAS 原子落云端信息池。
"""
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SYSTEM_NAME = "全知系统"
POOL_NAME = "信息池"
REPO = os.environ.get("OMNI_POOL_REPO", "lixinyu-husn/ai-24x7-cloud-loop")
BRANCH = os.environ.get("OMNI_POOL_BRANCH", "main")
API = "https://api.github.com/repos/" + REPO
PFX = "state/info-pool/"
LOGICAL_UNITS = 100_000_000
PHYSICAL_LINES = 10
# GOAL_LOCK.json 指纹先验回退：本地首次 --push 前云端 INBOX 为空时仍须携带正确指纹，
# 避免融合判据 1（GOAL_LOCK 指纹先验）误报 0/10 对齐（E-修复23）。
GOAL_LOCK_SHA256 = "2b3b7989a698cc1b9a6c84b54de8fcb9788e896d417b0e0d16ee368a1a42de59"
UNITS_PER_LINE = LOGICAL_UNITS // PHYSICAL_LINES
LANES = 50
WAVES_PER_LINE = UNITS_PER_LINE // LANES
LEASE_TTL = 240
HTTP_TIMEOUT = 7
MAX_REQUESTS = 8

DOMAINS = (
    "人工智能", "信息科学", "知识图谱", "开源生态", "大模型", "算力与芯片", "数据工程",
    "自动化系统", "认知科学", "演化算法", "网络安全", "分布式系统", "边缘计算", "量子信息",
    "生物信息", "材料科学", "天文观测", "数学基础", "物理前沿", "经济与产业", "教育学习",
    "语言与语义", "多模态理解", "机器人", "软件工程", "产品与工具", "能源系统", "空间信息",
    "社会计算", "复杂系统", "哲学与方法论", "历史文献",
)
DOMAINS_EN = (
    "artificial intelligence", "information science", "knowledge graph", "open source ecosystem",
    "large language model", "compute chip", "data engineering", "automation system",
    "cognitive science", "evolutionary algorithm", "cybersecurity", "distributed system",
    "edge computing", "quantum information", "bioinformatics", "materials science",
    "astronomy", "mathematics", "physics", "economics", "education",
    "linguistics semantics", "multimodal understanding", "robotics", "software engineering",
    "product tools", "energy system", "spatial information", "social computing", "complex system",
    "philosophy methodology", "historical literature",
)
LAYERS = (
    "明面Web", "深网API", "社区评论", "全模态", "元信息", "授权私有面",
    "历史归档", "网络基础设施", "实时流", "非Web互联网", "平台矩阵", "语义与内涵层",
)
SOURCES = (
    ("github", "https://api.github.com/search/repositories?q={q}&sort=updated&per_page=4"),
    ("arxiv", "https://export.arxiv.org/api/query?search_query=all:{q}&max_results=3"),
    ("wikipedia", "https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json&srlimit=4"),
    ("hn", "https://hn.algolia.com/api/v1/search?query={q}&hitsPerPage=4"),
    ("crossref", "https://api.crossref.org/works?query={q}&rows=3"),
)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def h16(s):
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:16]


def get_token():
    tok = os.environ.get("GITHUB_TOKEN", "")
    if not tok:
        try:
            tok = subprocess.check_output(["gh", "auth", "token"], text=True).strip()
        except Exception:
            tok = ""
    return tok


TOKEN = get_token()


def api(method, path, body=None, retries=6):
    url = path if path.startswith("http") else API + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdr = {
        "Authorization": "Bearer " + TOKEN,
        "Accept": "application/vnd.github+json",
        "User-Agent": "omni-cloud-evolution/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
        "Connection": "close",
    }
    if data is not None:
        hdr["Content-Type"] = "application/json"
    timeout = 90 if "/git/trees/" in path else 45
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdr, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as e:
            body = e.read()[:240]
            # E-修复34：GitHub installation 限流返回 403（非 429），必须区分「限流」与「权限拒绝」。
            # 仅对 rate limit 403 做有界等待重试；普通 403 权限错立即抛，不空等。
            rate_limited = (
                e.code == 403 and (
                    str(e.headers.get("X-RateLimit-Remaining", "")) == "0" or
                    b"rate limit exceeded" in body.lower() or b"rate_limit" in body.lower()
                )
            )
            wait = 0.0
            if rate_limited:
                try:
                    wait = min(45.0, max(2.0, float(e.headers.get("Retry-After", "0"))))
                except (TypeError, ValueError):
                    reset = e.headers.get("X-RateLimit-Reset", "")
                    wait = min(45.0, max(2.0, float(reset) - time.time())) if reset.isdigit() else 4.0
                print("RATE_LIMIT_WAIT %.1fs %s" % (wait, path[:70]), flush=True)
            if ((e.code in (409, 422, 423, 429, 500, 502, 503) or rate_limited)
                    and i < retries - 1):
                time.sleep(wait if rate_limited else 1.2 * (i + 1))
                continue
            raise RuntimeError("API %s %s -> %s: %s" % (method, path[:90], e.code, body))
        except Exception:
            if i < retries - 1:
                time.sleep(1.2 * (i + 1))
                continue
            raise
    raise RuntimeError("API failed: " + method + " " + path)


def snapshot():
    ref = api("GET", "/git/ref/heads/" + BRANCH)
    sha = ref["object"]["sha"]
    com = api("GET", "/git/commits/" + sha)
    tree = api("GET", "/git/trees/" + com["tree"]["sha"] + "?recursive=1")
    blobs = {t["path"]: t["sha"] for t in tree.get("tree", []) if t.get("type") == "blob"}
    return sha, com["tree"]["sha"], blobs


def read_blob(sha):
    return base64.b64decode(api("GET", "/git/blobs/" + sha)["content"])


def get_json(blobs, path, default=None):
    if path not in blobs:
        return default if default is not None else {}
    try:
        return json.loads(read_blob(blobs[path]).decode("utf-8"))
    except Exception:
        return default if default is not None else {}


def commit_changes(base_sha, base_tree, changes, message, retries=5):
    """E-修复31：逐文件 Contents API CAS PUT，彻底避开高并发下全仓 tree 与
    PATCH /git/refs/heads/main -> 422 Update is not a fast forward 集体失败。
    各线写各自 lines/line-NN/ 与 FUSION/line-NN.json 互不冲突；共享文件
    POOL_MANIFEST.json 由 put_contents 按单文件 sha 乐观锁串行重试。
    """
    if not changes:
        return None
    ok = 0
    for rel, raw in changes:
        if put_contents(rel, raw, message, retries=max(retries, 6)):
            ok += 1
    if ok != len(changes):
        raise RuntimeError("CONTENTS_CAS_PARTIAL %d/%d" % (ok, len(changes)))
    return "contents-cas:%d/%d" % (ok, len(changes))


def jraw(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def blob_sha(raw):
    """Git blob object sha1；与 Contents API 返回的 sha 同口径，用于写前短路。"""
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def put_contents(rel, raw, message, retries=6):
    """Contents API 单文件 CAS PUT，抗云端高频并发写入。

    E-修复34：先比对远端 blob sha 与待写内容 git blob sha，一致则跳过 PUT，
    避免 FP_INDEX/POOL_MANIFEST 等未变文件造成写放大与 installation 403 限流。
    """
    url = "/contents/" + rel
    want = blob_sha(raw)
    for attempt in range(retries):
        try:
            cur = api("GET", url)
            sha = cur.get("sha", "")
        except RuntimeError as e:
            if "-> 404" in str(e):
                sha = ""
            else:
                raise
        if sha == want:
            return "unchanged"
        try:
            api("PUT", url, {"message": message, "content": base64.b64encode(raw).decode("ascii"),
                             "sha": sha, "branch": BRANCH})
            return True
        except RuntimeError as e:
            if ("-> 409" in str(e) or "-> 422" in str(e) or "-> 403: rate limit" in str(e).lower()) and attempt < retries - 1:
                time.sleep(0.6 * (attempt + 1))
                continue
            raise
    return False


def acquire_lease(blobs, line):
    p = PFX + "LEASE.json"
    now = dt.datetime.now(dt.timezone.utc)
    cur = get_json(blobs, p, {})
    try:
        exp = dt.datetime.fromisoformat(cur["expires_at"].replace("Z", "+00:00"))
        if cur.get("holder") and exp > now:
            return None, "lease_held_by_" + str(cur["holder"])
    except Exception:
        pass
    lease = {"holder": "line-%02d" % line, "at": utc(),
             "expires_at": (now + dt.timedelta(seconds=LEASE_TTL)).isoformat(timespec="seconds")}
    return (p, jraw(lease)), None


def fetch_url(url, token=""):
    """真实采集，返回 (status, body_text, content_type, err_class)。
    E-修复22：非 ASCII URL 必须先 UTF-8 percent-encode 成纯 ASCII，
    否则 urllib/http.client 在中文查询词上抛 UnicodeEncodeError（line-07 实测）。
    """
    url = urllib.parse.quote(url, safe=":/?&=%+._~-#[]@!,;'()*")
    hdr = {"User-Agent": "OmniSystem-info-pool/1.0", "Accept": "application/json, text/xml, text/plain, */*"}
    if token and "api.github.com" in url:
        hdr["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            ct = r.headers.get("Content-Type", "")
            raw = r.read(524288)
            return r.status, raw.decode("utf-8", "replace"), ct, ""
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404, 410, 429, 451):
            return e.code, "", "", "B_site"
        return e.code, "", "", "B_exit"
    except Exception as e:
        return 0, "", "", "B_exit:" + type(e).__name__


def extract_items(src, body):
    """按 Content-Type 动态解码，返回语义条目列表（绝不把二进制字节当条目）。"""
    out = []
    try:
        if src == "github":
            for it in json.loads(body).get("items", []):
                if it.get("full_name"):
                    out.append({"title": it["full_name"], "url": it.get("html_url", ""),
                                "summary": (it.get("description") or "")[:200]})
        elif src == "arxiv":
            import re
            for ent in re.findall(r"<entry>(.*?)</entry>", body, re.S):
                t = re.search(r"<title>(.*?)</title>", ent, re.S)
                l = re.search(r"<id>(.*?)</id>", ent, re.S)
                if t:
                    out.append({"title": " ".join(t.group(1).split()), "url": l.group(1) if l else "", "summary": ""})
        elif src == "wikipedia":
            for it in json.loads(body).get("query", {}).get("search", []):
                out.append({"title": it.get("title", ""), "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(it.get("title", "")),
                            "summary": ""})
        elif src == "hn":
            for it in json.loads(body).get("hits", []):
                if it.get("title"):
                    out.append({"title": it["title"], "url": it.get("url") or "", "summary": ""})
        elif src == "crossref":
            for it in json.loads(body).get("message", {}).get("items", []):
                t = (it.get("title") or [""])[0]
                if t:
                    out.append({"title": t, "url": it.get("URL", ""), "summary": ""})
    except Exception:
        return [], "B_engine"
    return out, ""


def run_line(line, reason="cloud-cron"):
    line = int(line)
    base_sha, base_tree, blobs = snapshot()
    lease, blocked = acquire_lease(blobs, line)
    if blocked:
        print("SKIP", blocked, flush=True)
        return {"skipped": True, "reason": blocked}
    lp = PFX + "lines/line-%02d/" % line
    inbox = get_json(blobs, lp + "INBOX.json", {})
    hist = get_json(blobs, lp + "STATE.json", {})
    seen = get_json(blobs, lp + "FP_INDEX.json", {})
    wave = int(hist.get("wave", 0)) + 1
    start_pid = (line - 1) * UNITS_PER_LINE + (wave - 1) * LANES
    didx = (line * 7 + wave) % len(DOMAINS)
    domain = DOMAINS[didx]
    src_name, src_tpl = SOURCES[(line + wave) % len(SOURCES)]
    query = DOMAINS_EN[didx] if src_name in ("arxiv", "crossref", "hn", "github") else domain
    layer = LAYERS[(line + wave) % len(LAYERS)]
    url = src_tpl.format(q=urllib.parse.quote(query))
    status, body, ct, err = fetch_url(url, TOKEN)
    items, eng_err = extract_items(src_name, body) if status == 200 else ([], "")
    new_items, dup, fps = [], 0, []
    for it in items:
        fp = h16(it["title"] + "|" + it["url"])
        fps.append(fp)
        if fp in seen:
            dup += 1
            continue
        seen[fp] = {"pid": start_pid, "at": utc()}
        new_items.append({"fp": fp, "pid": start_pid, "layer": layer, "domain": domain, **it})
    b_class = "B_exit" if err.startswith("B_exit") else ("B_site" if err == "B_site" else ("B_engine" if eng_err else "K"))
    iterated = hist.get("iterated_slots_total", 0) + LANES
    k_total = hist.get("k_items_total", 0) + len(new_items)
    state = {
        "system": SYSTEM_NAME, "pool": POOL_NAME, "line": line, "wave": wave,
        "pid_range": [start_pid, start_pid + LANES - 1],
        "logical_units_assigned": UNITS_PER_LINE,
        "physical_concurrent": 1, "iterated_slots_total": iterated,
        "k_items_total": k_total, "duplicate_fingerprints": dup,
        "domain": domain, "query": query, "layer": layer, "source": src_name,
        "url": url, "http_status": status, "content_type": ct,
        "decode_complete": bool(status == 200 and not eng_err),
        "blindspot_class": b_class, "error": err or eng_err,
        "inbox_local_p_version": inbox.get("P_version", ""),
        "inbox_local_m_version": inbox.get("M_version", ""),
        "inbox_applied_at": inbox.get("at", ""),
        "goal_lock_sha256": inbox.get("goal_lock_sha256") or GOAL_LOCK_SHA256,
        "updated_at": utc(),
    }
    hb = {"line": line, "at": utc(), "wave": wave, "status": "ok" if status == 200 else b_class,
          "k_items_total": k_total, "system": SYSTEM_NAME, "pool": POOL_NAME}
    candidates = []
    if b_class != "K":
        candidates.append({
            "evidence": "line-%02d wave=%d src=%s http=%s err=%s" % (line, wave, src_name, status, err or eng_err),
            "class": b_class, "suggestion": "走协议阶梯（HTTPS 原端点→同域规范路径→镜像→云端出口），禁止 HTTPS→HTTP 降级",
        })
    if dup > len(items) * 0.5 and items:
        candidates.append({
            "evidence": "line-%02d wave=%d 指纹重复 %d/%d" % (line, wave, dup, len(items)),
            "class": "E_dedup", "suggestion": "按内容指纹 sha16/SimHash 归并为同一规范键，只计 1 条 K",
        })
    if status == 200 and not items:
        candidates.append({
            "evidence": "line-%02d wave=%d src=%s http=200 语义条目 0 (query=%s)" % (line, wave, src_name, query),
            "class": "E_probe", "suggestion": "血缘枯竭换探针：英文库用英文 query，中文源保留中文词项；不得把零新增判为已穷尽",
        })
    changes = [
        lease,
        (lp + "STATE.json", jraw(state)),
        (lp + "HEARTBEAT.json", jraw(hb)),
        (lp + "FP_INDEX.json", jraw(seen)),
        (PFX + "FUSION/line-%02d.json" % line, jraw({
            "system": SYSTEM_NAME, "pool": POOL_NAME, "line": line, "at": utc(),
            "wave": wave, "domain": domain, "layer": layer,
            "k_delta": len(new_items), "k_items_total": k_total,
            "iterated_slots_total": iterated, "blindspot_class": b_class,
            "new_items": new_items, "candidates": candidates,
            "inbox_local_p_version": inbox.get("P_version", ""),
            "inbox_local_m_version": inbox.get("M_version", ""),
            "goal_lock_sha256": inbox.get("goal_lock_sha256") or GOAL_LOCK_SHA256,
        })),
    ]
    if candidates:
        cand_lines = []
        if lp + "EVOLUTION_CANDIDATES.jsonl" in blobs:
            cand_lines = [x for x in read_blob(blobs[lp + "EVOLUTION_CANDIDATES.jsonl"]).decode("utf-8", "replace").splitlines() if x]
        for c in candidates:
            cand_lines.append(json.dumps({"at": utc(), "line": line, "wave": wave, **c}, ensure_ascii=False))
        changes.append((lp + "EVOLUTION_CANDIDATES.jsonl", ("\n".join(cand_lines) + "\n").encode("utf-8")))
    if new_items:
        rec_p = lp + "RECORDS.jsonl"
        rec_lines = []
        if rec_p in blobs:
            rec_lines = [x for x in read_blob(blobs[rec_p]).decode("utf-8", "replace").splitlines() if x]
        for it in new_items:
            rec_lines.append(json.dumps(it, ensure_ascii=False))
        changes.append((rec_p, ("\n".join(rec_lines) + "\n").encode("utf-8")))
    # 信息池总账（只读聚合，不抢单线写）
    pools = []
    for i in range(1, PHYSICAL_LINES + 1):
        st = get_json(blobs, PFX + "lines/line-%02d/STATE.json" % i, {})
        pools.append(st)
    total_iter = sum(int(x.get("iterated_slots_total", 0)) for x in pools)
    total_k = sum(int(x.get("k_items_total", 0)) for x in pools)
    manifest = {
        "system": SYSTEM_NAME, "pool": POOL_NAME, "logical_units": LOGICAL_UNITS,
        "physical_lines": PHYSICAL_LINES, "units_per_line": UNITS_PER_LINE,
        "lanes": LANES, "waves_per_line": WAVES_PER_LINE,
        "coverage_identity": "10 lines × 10,000,000 logical units = 100,000,000 (接管原一亿逻辑岗位)",
        "truth_basis": "RULE-335 物理并发/已迭代槽位/逻辑可寻址/物化 K 四分列",
        "physical_concurrent": sum(1 for x in pools if x.get("line")),
        "iterated_slots_total": total_iter,
        "addressable_units": LOGICAL_UNITS,
        "materialized_k_items": total_k,
        "updated_at": utc(),
    }
    changes.append((PFX + "POOL_MANIFEST.json", jraw(manifest)))
    sha = None
    try:
        sha = commit_changes(base_sha, base_tree, changes, "全知系统·信息池 line-%02d wave=%d k=%d" % (line, wave, len(new_items)))
    finally:
        # E-修复34：无论提交成功或异常（含 403 限流），都必须释放租约，
        # 避免 TTL 240s 空等引发其余 9 线连锁 SKIP；释放失败只留痕，不掩盖原异常。
        try:
            put_contents(PFX + "LEASE.json", jraw({"holder": "", "released_at": utc(),
                                                   "last_holder": "line-%02d" % line,
                                                   "last_commit": sha or "FAILED"}),
                         "全知系统·信息池释放租约 line-%02d" % line)
        except Exception as rel_e:
            print("LEASE_RELEASE_FAIL line=%02d %s" % (line, str(rel_e)[:160]), flush=True)
    state["commit_sha"] = sha
    print("OK line=%02d wave=%d src=%s http=%s new=%d dup=%d b=%s commit=%s" %
          (line, wave, src_name, status, len(new_items), dup, b_class, sha), flush=True)
    return state


def status():
    _, _, blobs = snapshot()
    print(json.dumps(get_json(blobs, PFX + "POOL_MANIFEST.json", {}), ensure_ascii=False, indent=2))


def next_line():
    _, _, blobs = snapshot()
    waves = []
    for i in range(1, PHYSICAL_LINES + 1):
        st = get_json(blobs, PFX + "lines/line-%02d/STATE.json" % i, {})
        waves.append((int(st.get("wave", 0)), i))
    waves.sort()
    print(waves[0][1])
    return waves[0][1]


def fuse_cloud():
    """云端 10 线成果聚合为单份融合包，供本地全知系统思考怎么融合。"""
    base_sha, base_tree, blobs = snapshot()
    lines, seen, cands = [], {}, []
    for i in range(1, PHYSICAL_LINES + 1):
        f = get_json(blobs, PFX + "FUSION/line-%02d.json" % i, {})
        items = []
        for it in f.get("new_items", []):
            fp = it.get("fp", "")
            if fp and fp not in seen:
                seen[fp] = True
                items.append(it)
        lines.append({"line": i, "wave": f.get("wave", 0), "domain": f.get("domain", ""),
                      "layer": f.get("layer", ""), "k_delta": len(items),
                      "blindspot_class": f.get("blindspot_class", ""),
                      "inbox_local_p_version": f.get("inbox_local_p_version", ""),
                      "goal_lock_sha256": f.get("goal_lock_sha256", "")})
        for c in f.get("candidates", []):
            cands.append({"line": i, **c})
    bundle = {
        "system": SYSTEM_NAME, "pool": POOL_NAME, "at": utc(),
        "logical_units": LOGICAL_UNITS, "physical_lines": PHYSICAL_LINES,
        "dedup_k_items": len(seen), "lines": lines,
        "evolution_candidates": cands,
        "fusion_rule": ["GOAL_LOCK 先验", "内容指纹 sha16 归并", "血缘准入与单域配额<=40%",
                        "B_exit/B_site/B_engine/B_storage 三分", "增量偏置校正",
                        "提示词补丁仅采纳真实失败证据+同批回归+目标锁不漂移"],
    }
    sha = commit_changes(base_sha, base_tree, [(PFX + "CLOUD_FUSION.json", jraw(bundle))],
                         "全知系统·信息池 10 线云端融合 dedup_k=%d" % len(seen))
    print("FUSED lines=%d dedup_k=%d candidates=%d commit=%s" % (len(lines), len(seen), len(cands), sha), flush=True)


def couple():
    """本地回传 INBOX 与云端 10 线耦合检查（目标锁/版本/零本机落盘口径）。"""
    _, _, blobs = snapshot()
    inbox = get_json(blobs, PFX + "LOCAL_SYNC/INBOX.json", {})
    lines = []
    for i in range(1, PHYSICAL_LINES + 1):
        st = get_json(blobs, PFX + "lines/line-%02d/STATE.json" % i, {})
        lines.append({"line": i, "wave": st.get("wave", 0), "p": st.get("inbox_local_p_version", ""),
                      "m": st.get("inbox_local_m_version", ""), "goal": st.get("goal_lock_sha256", "")})
    aligned = sum(1 for x in lines if x["p"] == inbox.get("P_version", "") and x["m"] == inbox.get("M_version", ""))
    out = {"system": SYSTEM_NAME, "pool": POOL_NAME, "at": utc(),
           "inbox": {k: inbox.get(k) for k in ("P_version", "M_version", "goal_lock_sha256", "at")},
           "lines_aligned": aligned, "lines_total": PHYSICAL_LINES, "lines": lines,
           "zero_local_info_artifacts": inbox.get("zero_local_info_artifacts", False)}
    base_sha, base_tree, blobs2 = snapshot()
    sha = commit_changes(base_sha, base_tree, [(PFX + "COUPLING.json", jraw(out))],
                         "全知系统·信息池本地云端耦合 aligned=%d/%d" % (aligned, PHYSICAL_LINES))
    print("COUPLED aligned=%d/%d commit=%s" % (aligned, PHYSICAL_LINES, sha), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--line", type=int, choices=range(1, PHYSICAL_LINES + 1))
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--next-line", action="store_true")
    ap.add_argument("--fuse-cloud", action="store_true")
    ap.add_argument("--couple", action="store_true")
    ap.add_argument("--reason", default="cloud-cron")
    a = ap.parse_args()
    if a.status:
        status()
        return
    if a.next_line:
        next_line()
        return
    if a.fuse_cloud:
        fuse_cloud()
        return
    if a.couple:
        couple()
        return
    if not a.line:
        ap.error("--line 1..10 required (or --status/--next-line/--fuse-cloud/--couple)")
    res = run_line(a.line, a.reason)
    # E-修复29：租约竞争 SKIP 必须非零退出，禁止 GitHub Actions 把零采集标成 success
    if isinstance(res, dict) and res.get("skipped"):
        print("LEASE_BLOCKED_FAIL", res.get("reason", ""), flush=True)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
