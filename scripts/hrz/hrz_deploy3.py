#!/usr/bin/env python3
"""hostrauz deploy v3: nezha v1 agents self-register (uuid + global secret).
SSH: download agent, config with new uuid, pm2 start, then check panel list."""
import json, os, re, subprocess, time, uuid as uuidlib
import urllib.request

NZ = 'https://nz.zxydk1715.dpdns.org'
PASS = os.environ['HRZ_SSH_PASS']
UUID = str(uuidlib.uuid4())
SECRET = 'BFbvpxSlBTUugp3gDzezVKkZ22BV0CeL'  # global agent secret (same as all other nodes)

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

print('new uuid:', UUID)
print('--- download agent ---')
print(ssh("""mkdir -p ~/nezha && cd ~/nezha && curl -sSL -m 120 -o agent.zip https://github.com/nezhahq/agent/releases/latest/download/nezha-agent_linux_amd64.zip && ls -la agent.zip && python3 -c "
import zipfile
z = zipfile.ZipFile('agent.zip')
print('zip entries:', z.namelist())
for n in z.namelist():
    if n.startswith('nezha-agent'):
        open('nezha-agent','wb').write(z.read(n))
" && chmod +x nezha-agent && ./nezha-agent -v | head -2"""))

print('--- write config ---')
print(ssh("cat > ~/nezha/config.yml <<'NZEOF'\n" + CONFIG + "\nNZEOF\necho config written: $(wc -c < ~/nezha/config.yml) bytes"))

print('--- pm2 start ---')
print(ssh("""cd ~/nezha && pm2 delete nezha 2>/dev/null; pm2 start ./nezha-agent --name nezha -- -c config.yml && pm2 save && sleep 10 && pm2 list && echo ---log--- && tail -6 ~/.pm2/logs/nezha-out.log 2>/dev/null; tail -6 ~/.pm2/logs/nezha-error.log 2>/dev/null"""))

time.sleep(8)
tok_r = urllib.request.Request(NZ + '/api/v1/login',
    data=json.dumps({'username': 'admin', 'password': '171545yy'}).encode(),
    headers={'Content-Type': 'application/json', 'Referer': NZ + '/', 'Origin': NZ, 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
ctx = __import__('ssl').create_default_context()
with urllib.request.urlopen(tok_r, timeout=30, context=ctx) as r:
    tok = json.loads(r.read().decode())['data']['token']
rq = urllib.request.Request(NZ + '/api/v1/server/', headers={
    'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok, 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
with urllib.request.urlopen(rq, timeout=30, context=ctx) as r:
    servers = json.loads(r.read().decode()).get('data') or []
print('panel servers:', len(servers))
found = [s for s in servers if (s.get('uuid') or '').startswith(UUID[:8])]
for s in found:
    print('AUTO-REGISTERED: id', s.get('id'), '| name:', s.get('name'), '| uuid:', s.get('uuid'), '| last_active:', s.get('last_active'))
if not found:
    print('not in panel yet (uuid prefix %s...)' % UUID[:8])
print('HRZ DEPLOY DONE')
