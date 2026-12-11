#!/usr/bin/env python3
"""hostrauz/wwwz keepalive: SSH check pm2 (nezha online? else resurrect/start),
verify panel heartbeat, try PATCH rename once (idempotent). Env: HRZ_SSH_PASS."""
import json, os, ssl, subprocess, time
import urllib.request

NZ = 'https://nz.zxydk1715.dpdns.org'
PASS = os.environ['HRZ_SSH_PASS']
UUID_PREFIX = '2017a39b'
UA = 'Mozilla/5.0'

def ssh(cmd, timeout=120):
    r = subprocess.run(['sshpass', '-p', PASS, 'ssh', '-p', '22',
        '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
        '-o', 'ConnectTimeout=15', 'niku@wwwz.uz', cmd],
        capture_output=True, text=True, timeout=timeout)
    return (r.stdout + r.stderr).strip()

# 1. pm2 check
out = ssh("pm2 jlist 2>/dev/null")
alive = False
try:
    procs = json.loads(out)
    for p in procs:
        if p.get('name') == 'nezha' and (p.get('pm2_env') or {}).get('status') == 'online':
            alive = True
except Exception as e:
    print('pm2 jlist parse err:', str(e)[:100], '| raw:', out[:150])

if alive:
    print('pm2: nezha online')
else:
    print('pm2: nezha missing -> resurrect + start')
    print(ssh("cd ~/nezha && pm2 resurrect 2>&1 | tail -2; pm2 start ./nezha-agent --name nezha -- -c config.yml 2>&1 | tail -4; pm2 save 2>&1 | tail -1"))

# 2. panel heartbeat
ctx = ssl.create_default_context()
try:
    rq = urllib.request.Request(NZ + '/api/v1/login',
        data=json.dumps({'username': 'admin', 'password': '171545yy'}).encode(),
        headers={'Content-Type': 'application/json', 'User-Agent': UA, 'Accept': 'application/json', 'Referer': NZ + '/', 'Origin': NZ})
    with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
        tok = json.loads(r.read().decode())['data']['token']
    rq = urllib.request.Request(NZ + '/api/v1/server/', headers={
        'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok, 'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(rq, timeout=25, context=ctx) as r:
        servers = json.loads(r.read().decode()).get('data') or []
    import datetime as _dt
    for s in servers:
        if (s.get('uuid') or '').startswith(UUID_PREFIX):
            la = str(s.get('last_active') or '')
            age = None
            if la and not la.startswith('0001'):
                t = _dt.datetime.fromisoformat(la.split('+')[0].split('.')[0])
                tz = la.split('+')[1] if '+' in la else None
                if tz:
                    hh, mm = tz.split(':')[:2] if ':' in tz else (tz[:2], tz[2:4])
                    t = t - _dt.timedelta(hours=int(hh), minutes=int(mm))
                age = (_dt.datetime.utcnow() - t).total_seconds() / 60
            print('panel id', s.get('id'), s.get('name'), '| last_active:', la, '| age(min):', round(age, 1) if age is not None else '?')
            # 3. rename once (PATCH; v1 mutation route)
            if s.get('name') == 'loving-emu':
                try:
                    body = json.dumps({'name': 'hostrauz (wwwz.uz)'}).encode()
                    rq2 = urllib.request.Request(NZ + '/api/v1/server/' + str(s.get('id')), data=body, method='PATCH', headers={
                        'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok,
                        'User-Agent': UA, 'Accept': 'application/json', 'Content-Type': 'application/json',
                        'Referer': NZ + '/dashboard', 'Origin': NZ})
                    with urllib.request.urlopen(rq2, timeout=25, context=ctx) as r2:
                        print('rename:', r2.status, r2.read().decode()[:150])
                except Exception as e2:
                    print('rename err:', type(e2).__name__, str(e2)[:100])
except Exception as e:
    print('panel check err:', type(e).__name__, str(e)[:120])
print('HRZ KEEPALIVE DONE')
