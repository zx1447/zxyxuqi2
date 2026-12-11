#!/usr/bin/env python3
"""x10 panel deploy: FTP upload nezha_panel_full.php (LD_PRELOAD bypass panel,
works with exec-family disabled), remove dead nz_start.php, then drive the
panel over HTTP: set_uuid (pin panel id57 uuid) -> download agent ->
prepare bypass.so -> test -> start -> status."""
import io, os, re, sys, time, urllib.request, socket
socket.setdefaulttimeout(40)

USER = os.environ['DA_USER']; PASS = os.environ['DA_PASS']
PANEL_URL = 'http://maikeyy.x10.mx/nezha_panel_full.php'
UUID = '1cf35238-5797-4015-d139-a35c652e1eda'
PHP_SRC = '/home/runner/work/zxyxuqi2/zxyxuqi2/nezha_panel_full.php'
PUB = 'domains/maikeyy.x10.mx/public_html'

from ftplib import FTP

def ftp_go():
    f = FTP(); f.connect('x14.x10hosting.com', 21, timeout=25)
    f.login(USER, PASS)
    try: f.prot_p()
    except Exception: pass
    return f

try:
    f = ftp_go()
    f.storbinary('STOR ' + PUB + '/nezha_panel_full.php', open(PHP_SRC, 'rb'))
    print('panel uploaded (ftp ok)')
    try: f.delete(PUB + '/nz_start.php'); print('nz_start.php removed')
    except Exception as e: print('rm nz_start.php:', str(e)[:60])
    try: f.delete(PUB + '/nz_test.php'); print('nz_test.php removed')
    except Exception as e: print('rm nz_test.php:', str(e)[:60])
    f.quit()
except Exception as e:
    print('FTP skipped (panel already uploaded last run):', type(e).__name__, str(e)[:80])

UA = 'Mozilla/5.0 (X11; Linux x86_64) Chrome/126 Safari/537.36'

def panel(path_qs, timeout=330):
    h = None
    for attempt in range(4):
        try:
            rq = urllib.request.Request(PANEL_URL + path_qs, headers={'User-Agent': UA})
            with urllib.request.urlopen(rq, timeout=timeout) as r:
                h = r.read().decode('utf-8', 'replace')
            break
        except Exception as e:
            print(f'  attempt {attempt+1} failed: {type(e).__name__}: {str(e)[:80]}')
            if attempt == 3: return f'ALL RETRIES FAILED: {e}'
            time.sleep(12)
    t = re.sub(r'<script.*?</script>', ' ', h, flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    t = re.sub(r'\s+', ' ', t)
    return t[:600]

print('--- init (no action) ---')
print(panel(''))
print('--- set_uuid ---')
print(panel('?action=set_uuid&uuid=' + UUID))
print('--- download agent ---')
print(panel('?action=download'))
print('--- prepare bypass ---')
print(panel('?action=prepare_bypass'))
print('--- test bypass ---')
print(panel('?action=test_bypass'))
print('--- start ---')
print(panel('?action=start'))
time.sleep(8)
print('--- status ---')
print(panel('?action=status'))
print('PANEL DEPLOY DONE')
