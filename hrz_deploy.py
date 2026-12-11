#!/usr/bin/env python3
"""hostrauz/wwwz one-shot deploy:
1. create nezha panel node via API (curl + cookie jar + X-CSRF-Token, /api/v1/server/)
2. SSH: download agent, write config.yml, start under pm2 (auto-restart daemon)
3. report pm2 status
Env: HRZ_SSH_PASS."""
import json, os, subprocess, time, uuid as uuidlib

NZ = "https://nz.zxydk1715.dpdns.org"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
JAR = "/tmp/nz_ck_hrz.txt"
PASS = os.environ['HRZ_SSH_PASS']

def curl(method, path, data=None, extra=None):
    cmd = ["curl", "-s", "-L", "-m", "30", "-X", method, "-A", UA,
           "-H", f"Origin: {NZ}", "-H", f"Referer: {NZ}/dashboard",
           "-H", "Content-Type: application/json", "-b", JAR, "-c", JAR]
    if extra:
        cmd += extra
    if data is not None:
        cmd += ["-d", json.dumps(data)]
    out = subprocess.run(cmd + [NZ + path], capture_output=True, text=True, timeout=60).stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:200]}

login = curl("POST", "/api/v1/login", {"username": "admin", "password": "171545yy"})
tok = (login.get("data") or {}).get("token")
print("login:", "ok" if tok else str(login)[:150])

csrf = ""
for line in open(JAR):
    if "nz-csrf" in line:
        csrf = line.strip().split("\t")[-1]
print("csrf len:", len(csrf))

UUID = str(uuidlib.uuid4())
SECRET = os.urandom(16).hex() + os.urandom(16).hex()[:16]

servers = (curl("GET", "/api/v1/server/").get("data")) or []
node = next((x for x in servers if (x.get("name") or "") == "hostrauz (wwwz.uz)"), None)
if node:
    UUID, SECRET = node["uuid"], node["secret"]
    print("node exists: id", node["id"], "uuid", UUID)
else:
    tpl = next((x for x in servers if "x10" in (x.get("name") or "")), None) or (servers[0] if servers else {})
    body = dict(tpl)
    for k in ("id", "last_active", "created_at", "updated_at", "hosts", "status", "created", "updated"):
        body.pop(k, None)
    body["name"] = "hostrauz (wwwz.uz)"
    body["uuid"] = UUID
    body["secret"] = SECRET
    body["note"] = "Hostra Cloud free, SSH niku@wwwz.uz"
    r = curl("POST", "/api/v1/server/", body, extra=["-H", f"X-CSRF-Token: {csrf}"])
    print("create:", r.get("code"), r.get("message", ""), json.dumps(r, ensure_ascii=False)[:200])
    if r.get("code") != 200:
        raise SystemExit("node create failed")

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
print(ssh("""cd ~/nezha && pm2 delete nezha 2>/dev/null; pm2 start ./nezha-agent --name nezha -- -c config.yml && pm2 save && sleep 8 && pm2 list && echo ---log--- && tail -6 ~/.pm2/logs/nezha-out.log 2>/dev/null; tail -6 ~/.pm2/logs/nezha-error.log 2>/dev/null"""))

time.sleep(8)
servers = (curl("GET", "/api/v1/server/").get("data")) or []
for x in servers:
    if (x.get("name") or "") == "hostrauz (wwwz.uz)":
        print('PANEL NODE id', x.get('id'), x.get('name'), '| last_active:', x.get('last_active'))
print('HRZ DEPLOY DONE')
