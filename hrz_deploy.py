#!/usr/bin/env python3
"""hostrauz/wwwz one-shot deploy:
1. create nezha panel node via API (admin login) -> uuid/secret
2. SSH: download agent, write config.yml, start under pm2 (auto-restart daemon)
3. report pm2 status
Env: HRZ_SSH_PASS, NZ panel creds inline (same as other keepalive scripts)."""
import json, os, re, ssl, subprocess, time, uuid as uuidlib
import urllib.request

NZ = 'https://nz.zxydk1715.dpdns.org'
PASS = os.environ['HRZ_SSH_PASS']
UA = 'Mozilla/5.0 (X11; Linux x86_64) Chrome/126'
ctx = ssl.create_default_context()

def req(url, data=None, headers=None, timeout=30):
    h = {'User-Agent': UA, 'Accept': 'application/json'}
    if headers: h.update(headers)
    rq = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(rq, timeout=timeout, context=ctx) as r:
        return json.loads(r.read().decode())

try:
    tok = req(NZ + '/api/v1/login', json.dumps({'username': 'admin', 'password': '171545yy'}).encode(),
              {'Content-Type': 'application/json', 'Referer': NZ + '/', 'Origin': NZ})['data']['token']
    print('login ok')
except Exception as e:
    import urllib.error
    if isinstance(e, urllib.error.HTTPError):
        print('login failed:', e.code, e.read().decode()[:300])
    raise
servers = req(NZ + '/api/v1/server', headers={'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok}).get('data') or []
node = None
for s in servers:
    if s.get('name') == 'hostrauz (wwwz.uz)':
        node = s; break
if node:
    UUID, SECRET = node['uuid'], node['secret']
    print('node exists: id', node['id'], 'uuid', UUID)
else:
    UUID = str(uuidlib.uuid4())
    SECRET = os.urandom(16).hex() + os.urandom(16).hex()[:16]
    body = json.dumps({'name': 'hostrauz (wwwz.uz)', 'uuid': UUID, 'secret': SECRET,
                       'note': 'Hostra Cloud free, SSH niku@wwwz.uz', 'public_note': '',
                       'hide_for_guest': False, 'enable_ddns': False}).encode()
    try:
        r = req(NZ + '/api/v1/server', body, {'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok,
                'Content-Type': 'application/json', 'Referer': NZ + '/admin/server', 'Origin': NZ})
        print('node created:', r)
    except Exception as e:
        import urllib.error
        if isinstance(e, urllib.error.HTTPError):
            print('create failed:', e.code, e.read().decode()[:300])
        raise

CONFIG = f"""client_secret: {SECRET}
debug: false
disable_auto_update: false
disable_command_execute: false
disable_force_update: false
disable_nat: false
disable_send_query: false
gpu: false
insecure_tls: false
ip_report_period: 1800
report_delay: 1
server: nz.zxydk1715.dpdns.org:443
skip_connection_count: false
skip_procs_count: false
temperature: false
tls: true
uuid: {UUID}
"""

def ssh(cmd, timeout=240):
    r = subprocess.run(['sshpass', '-p', PASS, 'ssh', '-p', '22',
        '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
        '-o', 'ConnectTimeout=15', 'niku@wwwz.uz', cmd],
        capture_output=True, text=True, timeout=timeout)
    return (r.stdout + r.stderr).strip()

# 1. download agent (amd64) + extract with python3
print(ssh("""mkdir -p ~/nezha && cd ~/nezha && curl -sSL -m 120 -o agent.zip https://github.com/nezhahq/agent/releases/latest/download/nezha-agent_linux_amd64.zip && ls -la agent.zip && python3 -c "
import zipfile
z = zipfile.ZipFile('agent.zip')
print('zip entries:', z.namelist())
for n in z.namelist():
    if n.startswith('nezha-agent'):
        open('nezha-agent','wb').write(z.read(n))
" && chmod +x nezha-agent && ./nezha-agent -v | head -2"""))

# 2. write config.yml
print(ssh("cat > ~/nezha/config.yml <<'NZEOF'\n" + CONFIG + "\nNZEOF\necho config written: $(wc -c < ~/nezha/config.yml) bytes"))

# 3. start under pm2 (memory-tight env), save
print(ssh("""cd ~/nezha && pm2 delete nezha 2>/dev/null; pm2 start ./nezha-agent --name nezha -- -c config.yml && pm2 save && sleep 6 && pm2 list && echo ---log--- && tail -8 ~/.pm2/logs/nezha-out.log 2>/dev/null; tail -8 ~/.pm2/logs/nezha-error.log 2>/dev/null"""))

# 4. panel check
time.sleep(6)
servers = req(NZ + '/api/v1/server', headers={'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok}).get('data') or []
for s in servers:
    if s.get('name') == 'hostrauz (wwwz.uz)':
        print('PANEL NODE id', s.get('id'), s.get('name'), '| last_active:', s.get('last_active'))
print('HRZ DEPLOY DONE')
