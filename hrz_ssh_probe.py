#!/usr/bin/env python3
"""Round 6: direct SSH environment probe (port 22, fallback 2222)."""
import os, subprocess

PASS = os.environ['HRZ_SSH_PASS']
CMDS = """echo ===HOST===; uname -a; id; pwd; echo ===OS===; head -3 /etc/os-release; echo ===LIMITS===; ulimit -a | head -8; echo ===MEM===; free -m | head -2; echo ===TOOLS===; which curl wget php python3 node pm2 crontab gcc 2>&1; echo ===NET===; curl -s -m 8 https://api.ipify.org; echo; curl -s -o /dev/null -w 'github:%{http_code}' -m 8 https://github.com; echo; curl -s -m 8 -o /dev/null -w 'nz:%{http_code}' -m 8 'https://nz.zxydk1715.dpdns.org:443' 2>&1; echo; echo ===HOME===; ls -la ~ | head -12; echo ===PROC===; ls /proc/self | head -3 && echo proc_ok; echo ===DONE==="""

def ssh(port, cmd):
    r = subprocess.run(['sshpass', '-p', PASS, 'ssh', '-p', str(port),
        '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
        '-o', 'ConnectTimeout=15', 'niku@wwwz.uz', cmd],
        capture_output=True, text=True, timeout=90)
    return r.returncode, (r.stdout + r.stderr)

try:
    subprocess.run(['which', 'sshpass'], check=True, capture_output=True)
except subprocess.CalledProcessError:
    subprocess.run(['sudo', 'apt-get', 'update', '-qq'], capture_output=True)
    subprocess.run(['sudo', 'apt-get', 'install', '-y', '-qq', 'sshpass'], capture_output=True)

for port in (22, 2222):
    try:
        rc, out = ssh(port, CMDS)
        print(f'--- port {port} rc={rc} ---')
        print(out[:3000])
        if rc == 0:
            break
    except Exception as e:
        print(f'port {port} err: {type(e).__name__} {str(e)[:120]}')
print('HRZ SSH PROBE DONE')
