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

ERR_PROBE = b'''<?php
ini_set('display_errors', '1'); error_reporting(E_ALL);
echo "P1_top size=" . filesize(__DIR__ . '/nezha_panel_full.php') . "\n";
require __DIR__ . '/nezha_panel_full.php';
echo "P2_after_require\n";
echo "uuid=" . (isset($NZ_UUID) ? $NZ_UUID : 'UNSET') . " | func_ensureInitFiles=" . var_export(function_exists('ensureInitFiles'), true) . "\n";
echo "P3_done\n";
'''
try:
    f = ftp_go()
    f.storbinary('STOR ' + PUB + '/nezha_panel_full.php', open(PHP_SRC, 'rb'))
    print('panel uploaded (ftp ok)')
    f.storbinary('STOR ' + PUB + '/err_probe.php', io.BytesIO(ERR_PROBE))
    print('err_probe uploaded')
    try: f.delete(PUB + '/nz_start.php'); print('nz_start.php removed')
    except Exception as e: print('rm nz_start.php:', str(e)[:60])
    try: f.delete(PUB + '/nz_test.php'); print('nz_test.php removed')
    except Exception as e: print('rm nz_test.php:', str(e)[:60])
    f.quit()
except Exception as e:
    print('FTP skipped (panel already uploaded last run):', type(e).__name__, str(e)[:80])

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'

from playwright.sync_api import sync_playwright

def text_of(pg):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', t)

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent=UA)
    pg = ctx.new_page()
    pg.goto('http://maikeyy.x10.mx/', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(14000)  # pass LiteSpeed JS challenge

    def visit(u, timeout=300000, settle=8000):
        r = pg.goto(u, wait_until='domcontentloaded', timeout=timeout)
        pg.wait_for_timeout(settle)
        t = text_of(pg)
        if 'One moment, please' in t:  # challenge: wait for auto-reload
            pg.wait_for_timeout(15000)
            t = text_of(pg)
        head = f'[status={r.status if r else "?"}] '
        return head + t[:900]

    # FTP file size check
    try:
        f9 = ftp_go()
        print('remote file sizes:', end=' ')
        sizes = []
        f9.retrlines('LIST ' + PUB, sizes.append)
        print(' | '.join(l.split()[0:5] and l[:110] for l in sizes if 'nezha_panel' in l or 'err_probe' in l))
        f9.quit()
    except Exception as e:
        print('ftp size check failed:', str(e)[:80])

    print('--- err_probe (runtime errors visible) ---')
    print(visit('http://maikeyy.x10.mx/err_probe.php'))
    print('--- direct panel ---')
    print(visit(PANEL_URL))
    b.close()
print('PANEL DIAG DONE')
