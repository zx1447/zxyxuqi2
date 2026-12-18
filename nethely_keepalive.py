#!/usr/bin/env python3
"""Nethely keepalive: hit the self-heal entry (idempotent PHP spawn) and
report panel status. Never exits non-zero (scheduler noise stays clean)."""
import json, time, urllib.request, ssl, sys

PANEL = 'https://nz.zxydk1715.dpdns.org'
HEAL_URL = 'http://zxy1715dk.zxy1715dk.nhely.hu/nz_start.php'  # 2026-12-18: re-activated hosting = vh-97748 @ f6, new free subdomain (old vip1715.nhely.hu dead)
UUID_PREFIX = '5f1e7a2b'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'

def heal():
    try:
        req = urllib.request.Request(HEAL_URL, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=40) as r:
            body = r.read(400).decode('utf-8', 'replace')
            return r.status, body
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'

def panel_state():
    ctx = ssl.create_default_context()
    try:
        rq = urllib.request.Request(PANEL + '/api/v1/login',
            data=json.dumps({'username': 'admin', 'password': '171545yy'}).encode(),
            headers={'Content-Type': 'application/json', 'User-Agent': UA,
                     'Accept': 'application/json', 'Referer': PANEL + '/'})
        with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
            tok = json.loads(r.read().decode())['data']['token']
        rq = urllib.request.Request(PANEL + '/api/v1/server', headers={
            'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok,
            'User-Agent': UA, 'Accept': 'application/json'})
        with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
            servers = json.loads(r.read().decode()).get('data') or []
        for s in servers:
            if (s.get('uuid') or '').startswith(UUID_PREFIX):
                return s.get('name'), s.get('last_active')
        return None, 'node with uuid ' + UUID_PREFIX + ' NOT in panel list'
    except Exception as e:
        return None, f'panel err {type(e).__name__}: {e}'

st, body = heal()
print('heal http:', st)
print('heal body:', body[:200].replace('\n', ' '))
name, la = panel_state()
print('panel node:', name, '| last_active:', la)
fresh = la and not str(la).startswith('0001') and (time.time() - 0) < 1e12
if la and not str(la).startswith('0001') and 'err' not in str(la) and 'NOT in' not in str(la):
    print('PANEL: online-ish (has real last_active)')
else:
    print('PANEL: offline/unreachable')
