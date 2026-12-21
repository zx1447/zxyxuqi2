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

ctx = ssl.create_default_context()
fresh = False
try:
    rq = urllib.request.Request(NZ + '/api/v1/login',
        data=json.dumps({'username': 'admin', 'password': '171545yy'}).encode(),
        headers={'Content-Type': 'application/json', 'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
        tok = json.loads(r.read().decode())['data']['token']
    rq = urllib.request.Request(NZ + '/api/v1/server', headers={
        'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok, 'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
        servers = json.loads(r.read().decode()).get('data') or []
    for srv in servers:
        if (srv.get('uuid') or '').startswith(UUID_PREFIX):
            la = str(srv.get('last_active') or '')
            print('panel id', srv.get('id'), srv.get('name'), '| last_active:', la)
            # fresh if last_active parses within 45 min and is not the zero value
            if la and not la.startswith('0001'):
                try:
                    import datetime as _dt
                    t = _dt.datetime.fromisoformat(la.split('+')[0].split('.')[0].replace('Z', ''))
                    tz = la.split('+')[1] if '+' in la else None
                    if tz:
                        hh, mm = tz.split(':')[:2] if ':' in tz else (tz[:2], tz[2:4])
                        t = t - _dt.timedelta(hours=int(hh), minutes=int(mm))
                    age = _dt.datetime.utcnow() - t
                    print('age (min):', round(age.total_seconds() / 60, 1))
                    fresh = age < _dt.timedelta(minutes=45)
                except Exception as ee:
                    print('parse err:', ee)
except Exception as e:
    print('panel check err:', type(e).__name__, str(e)[:120])

if fresh:
    print('heartbeat fresh -> no action needed')
else:
    print('heartbeat stale -> start via panel')
    r = get(PANEL_URL + '?action=start')
    print('start:', r[:200])
    # fail loud: empty/challenge response means the panel PHP is dead (e.g. 0-byte
    # file) and the start never reached the agent -> mark the run as failed
    if len(r.strip()) < 20 or ('\u542f\u52a8' not in r and 'nezha' not in r.lower() and '\u9762\u677f' not in r):
        print('PANEL-BROKEN: start response empty/challenge page (panel PHP likely 0-byte or gone). Run the x10 DA Deploy workflow to re-upload nezha_panel_full.php.')
        raise SystemExit(2)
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
