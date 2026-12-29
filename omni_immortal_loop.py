#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全知 24x7 永动闭环调度器（云端自驱动，跑完一轮自动接下一轮，断轮自动补拉）。

机制：
  1. 三套全知引擎按 15 分钟一轮：检查云端 state 时间戳，超过 17 分钟未更新即 dispatch；
     同时按 UTC 分钟错峰主动派发，保证「完一轮立刻接下一轮」不空窗。
  2. 巡检仓库内所有 active 且带 schedule 的 workflow，超过预期间隔 3 倍无 run 即补 dispatch；
     失败/被取消的轮次也算断轮，下一轮立即补拉。
  3. 每轮落盘 state/immortal-loop/LOOP.json，留存永动闭环端到端证据。

在 GitHub Actions 内自动使用 GITHUB_TOKEN；本机可用 gh auth token。零积分、零 WB 重启。
用法：python omni_immortal_loop.py [--force]
"""
import argparse
import base64
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = 'lixinyu-husn/ai-24x7-cloud-loop'
API = 'https://api.github.com/repos/' + REPO
ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state' / 'immortal-loop'
SUITES = [
    (472409255, 'omni-deep-armor', 'deep-armor/STATE.json', 0),
    (472409278, 'omni-cloud-compute-hunter', 'cloud-compute/CAPACITY.json', 5),
    (472409299, 'omni-relay-key-harvester', 'relay-harvest/STATE.json', 10),
]
CTX = None
try:
    import ssl
    CTX = ssl.create_default_context()
except Exception:
    CTX = None


def now():
    return dt.datetime.now(dt.timezone.utc)


def token():
    tok = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if tok:
        return tok
    return subprocess.check_output(['gh', 'auth', 'token'], text=True).strip()


def api(method, path, payload=None, tok=None, timeout=25):
    t = tok or token()
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    hdr = {'Authorization': 'Bearer ' + t,
           'Accept': 'application/vnd.github+json',
           'User-Agent': 'omni-immortal-loop/1.0'}
    if data is not None:
        hdr['Content-Type'] = 'application/json'
    req = urllib.request.Request(API + path, data=data, headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            body = r.read()
            return json.loads(body.decode('utf-8')) if body else {}
    except urllib.error.HTTPError as e:
        return {'_http_error': e.code, '_body': e.read().decode('utf-8', errors='replace')[:200]}


def dispatch(wid, tok, reason):
    r = api('POST', '/actions/workflows/%d/dispatches' % wid, {'ref': 'main'}, tok=tok)
    ok = '_http_error' not in r
    return {'wid': wid, 'ok': ok, 'reason': reason, 'http': r.get('_http_error', 204)}


def state_age_min(path, tok):
    r = api('GET', '/contents/state/' + path, tok=tok)
    if '_http_error' in r or not r.get('content'):
        return None
    try:
        j = json.loads(base64.b64decode(r['content']).decode('utf-8'))
        ts = dt.datetime.fromisoformat(j['ts'].replace('Z', '+00:00'))
        return round((now() - ts).total_seconds() / 60.0, 1)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()
    tok = token()
    minute = now().minute
    rem = minute % 15
    actions = []

    for wid, name, state_path, slot in SUITES:
        age = state_age_min(state_path, tok)
        overdue = age is None or age > 17
        scheduled = rem == slot
        if args.force or overdue or scheduled:
            why = 'force' if args.force else ('slot' if scheduled else 'overdue_age=%s' % age)
            actions.append(dispatch(wid, tok, why))
        else:
            actions.append({'wid': wid, 'ok': True, 'reason': 'alive_age=%s' % age, 'skipped': True})

    # 巡检全部 active 定时 workflow：超过预期 3 倍间隔无 run 即补拉（每次最多 3 个）
    wf = api('GET', '/actions/workflows?per_page=60', tok=tok)
    runs = api('GET', '/actions/runs?per_page=100', tok=tok)
    last = {}
    for x in runs.get('workflow_runs', []):
        wid = x.get('workflow_id')
        t = x.get('created_at')
        if wid and t and wid not in last:
            last[wid] = t
    repaired = []
    for w in wf.get('workflows', []):
        if w.get('state') != 'active' or w.get('id') in [s[0] for s in SUITES]:
            continue
        yml = api('GET', '/contents/' + w['path'], tok=tok)
        if '_http_error' in yml:
            continue
        content = base64.b64decode(yml.get('content', '')).decode('utf-8', errors='replace')
        import re
        crons = re.findall(r'cron:\s*[\"\']?([^\"\'\n]+)', content)
        if not crons:
            continue
        # 估算最小间隔（分钟）
        intervals = []
        for c in crons:
            p = c.split()
            if len(p) != 5:
                continue
            mi = 15 if ',' in p[0] else (60 if p[0].startswith('*/') is False else 5)
            intervals.append(mi)
        limit = (min(intervals) if intervals else 15) * 3
        lt = last.get(w['id'])
        gap = (now() - dt.datetime.fromisoformat(lt.replace('Z', '+00:00'))).total_seconds() / 60.0 if lt else 9999
        if gap > limit and len(repaired) < 3:
            r = dispatch(w['id'], tok, 'stalled_gap=%.0f_min' % gap)
            repaired.append({'wid': w['id'], 'name': w['name'][:48], 'gap_min': round(gap, 1), **r})

    out = {'ts': now().isoformat(timespec='seconds'), 'utc_minute': minute, 'remainder': rem,
           'force': args.force, 'suites': actions, 'stalled_repaired': repaired,
           'dispatched_total': sum(1 for a in actions if not a.get('skipped') and a['ok']) + sum(1 for r in repaired if r['ok'])}
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / 'LOOP.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    with (STATE / 'LOOP.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps(out, ensure_ascii=False) + '\n')
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
