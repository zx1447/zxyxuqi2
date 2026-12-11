#!/usr/bin/env python3
"""x10 keepalive: panel ?action=status, start only if not running
(start clears stale same-account processes, so don't call it blindly),
then report panel id57 heartbeat. UA must look like a browser (CF)."""
import json, ssl, time, urllib.request

PANEL_URL = 'http://maikeyy.x10.mx/nezha_panel_full.php'
NZ = 'https://nz.zxydk1715.dpdns.org'
UUID_PREFIX = '1cf35238'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'

def get(url, timeout=60):
    try:
        rq = urllib.request.Request(url, headers={'User-Agent': UA})
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            h = r.read(4000).decode('utf-8', 'replace')
        import re
        t = re.sub(r'<script.*?</script>', ' ', h, flags=re.S)
        t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
        t = re.sub(r'<[^>]+>', ' ', t)
        return re.sub(r'\s+', ' ', t)[:300]
    except Exception as e:
        return f'{type(e).__name__}: {e}'

st = get(PANEL_URL + '?action=status')
print('status:', st[:150])
if '未运行' in st or 'running' in st.lower() and 'PID' not in st:
    print('agent not running -> start')
    print('start:', get(PANEL_URL + '?action=start')[:200])
elif '未运行' not in st and ('运行中' in st or 'PID' in st):
    print('agent already running')
else:
    print('status unclear -> start attempt anyway')
    print('start:', get(PANEL_URL + '?action=start')[:200])

ctx = ssl.create_default_context()
try:
    rq = urllib.request.Request(NZ + '/api/v1/login',
        data=json.dumps({'username': 'admin', 'password': '171545yy'}).encode(),
        headers={'Content-Type': 'application/json', 'User-Agent': UA, 'Accept': 'application/json', 'Referer': NZ + '/'})
    with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
        tok = json.loads(r.read().decode())['data']['token']
    rq = urllib.request.Request(NZ + '/api/v1/server', headers={
        'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok, 'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
        servers = json.loads(r.read().decode()).get('data') or []
    for s in servers:
        if (s.get('uuid') or '').startswith(UUID_PREFIX):
            print('panel id', s.get('id'), s.get('name'), '| last_active:', s.get('last_active'))
except Exception as e:
    print('panel check err:', type(e).__name__, str(e)[:120])
