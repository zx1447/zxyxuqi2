#!/usr/bin/env python3
"""CPU/memory diagnosis: why does the panel show red CPU? Is 384MB the real limit?"""
import os, subprocess

PASS = os.environ['HRZ_SSH_PASS']
CMDS = """echo ===CPUQUOTA===; cat /sys/fs/cgroup/cpu.max 2>/dev/null || cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us /sys/fs/cgroup/cpu/cpu.cfs_period_us 2>/dev/null; echo ===CPUSTAT===; cat /sys/fs/cgroup/cpu.stat 2>/dev/null | head -6; echo ===NPROC===; nproc; echo ===TOP===; top -bn1 | head -4 | tail -2; echo ===PROCS===; ps aux --sort=-%cpu | head -4; echo ===MEM===; free -m | head -2; echo ===MEMLIMIT===; cat /sys/fs/cgroup/memory.max 2>/dev/null || cat /sys/fs/cgroup/memory/memory.limit_in_bytes 2>/dev/null; echo ===MEMCUR===; cat /sys/fs/cgroup/memory.current 2>/dev/null || cat /sys/fs/cgroup/memory/memory.usage_in_bytes 2>/dev/null"""

def ssh(cmd, timeout=90):
    r = subprocess.run(['sshpass', '-p', PASS, 'ssh', '-p', '22',
        '-o', 'StrictHostKeyChecking=no', '-o', 'UserKnownHostsFile=/dev/null',
        '-o', 'ConnectTimeout=15', 'niku@wwwz.uz', cmd],
        capture_output=True, text=True, timeout=timeout)
    return (r.stdout + r.stderr).strip()

try:
    subprocess.run(['which', 'sshpass'], check=True, capture_output=True)
except subprocess.CalledProcessError:
    subprocess.run(['sudo', 'apt-get', 'update', '-qq'], capture_output=True)
    subprocess.run(['sudo', 'apt-get', 'install', '-y', '-qq', 'sshpass'], capture_output=True)

out = ssh(CMDS)
# sample twice a few seconds apart for throttling delta
import time
print(out)
time.sleep(6)
print('=== CPUSTAT again (6s later, for throttle delta) ===')
print(ssh('cat /sys/fs/cgroup/cpu.stat 2>/dev/null | head -6'))
print('HRZ CPU PROBE DONE')
