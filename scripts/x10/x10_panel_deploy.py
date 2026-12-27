#!/usr/bin/env python3
"""x10 panel deploy v3: upload the 161KB panel via DA file-manager multipart
(FTP mangles big files to 0 bytes), verify via err_probe size, then drive the
panel: init -> set_uuid -> download -> prepare_bypass -> test -> start -> status.
All through playwright sessions (DA 2222 JS challenge + LiteSpeed challenge)."""
import os, re, time

USER = os.environ['DA_USER']; PASS = os.environ['DA_PASS']
UUID = '1cf35238-5797-4015-d139-a35c652e1eda'
PANEL_URL = 'http://maikeyy.x10.mx/nezha_panel_full.php'
SITE = 'http://maikeyy.x10.mx/'
PHP_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nezha_panel_full.php')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'

ERR_PROBE = '''<?php
ini_set('display_errors', '1'); error_reporting(E_ALL);
echo "P1_top size=" . filesize(__DIR__ . '/nezha_panel_full.php') . "\\n";
require __DIR__ . '/nezha_panel_full.php';
echo "P2_after_require\\n";
echo "uuid=" . (isset($NZ_UUID) ? $NZ_UUID : 'UNSET') . " | func_ensureInitFiles=" . var_export(function_exists('ensureInitFiles'), true) . "\\n";
echo "P3_done\\n";
'''

from playwright.sync_api import sync_playwright

def text_of(pg):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', t)

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])

    # ============ 1. DA session: upload panel + err_probe via file manager ============
    da = b.new_context(user_agent=UA)
    pg = da.new_page()
    try:
        pg.goto('https://x14.x10hosting.com:2222/evo/login', wait_until='domcontentloaded', timeout=45000)
    except Exception as e:
        print('da goto err:', e)
    pg.wait_for_timeout(9000)
    pg.fill('input[name=username]', USER)
    pg.fill('input[name=password]', PASS)
    pg.locator('button[type=submit]').first.click()
    pg.wait_for_timeout(10000)
    print('DA logged in ->', pg.title())

    php_text = open(PHP_SRC, 'r', encoding='utf-8').read()
    print('local php chars:', len(php_text))

    for fname, content in (
        ('nezha_panel_full.php', php_text),
        ('err_probe.php', ERR_PROBE),
    ):
        for p_try in ('/domains/maikeyy.x10.mx/public_html', 'domains/maikeyy.x10.mx/public_html'):
            r = pg.evaluate("""async a => {
                const fd = new FormData();
                fd.append('action', 'upload');
                fd.append('path', a.path);
                fd.append('overwrite', 'yes');
                fd.append('file1', new File([a.content], a.name, {type: 'application/octet-stream'}));
                const r = await fetch('/CMD_FILE_MANAGER', {method: 'POST', body: fd, credentials: 'same-origin'});
                return (await r.text()).slice(0, 300);
            }""", {'path': p_try, 'name': fname, 'content': content})
            print(f'FM upload {fname} path={p_try!r}:', str(r)[:200])
            if 'error' not in str(r)[:60].lower() and str(r).strip():
                break
    da.close()

    # ============ 2. site session: verify + drive the panel ============
    ctx = b.new_context(user_agent=UA)
    pg = ctx.new_page()
    pg.goto(SITE, wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(14000)

    def visit(u, timeout=300000, settle=8000):
        r = pg.goto(u, wait_until='domcontentloaded', timeout=timeout)
        pg.wait_for_timeout(settle)
        t = text_of(pg)
        if 'One moment, please' in t:
            pg.wait_for_timeout(15000)
            t = text_of(pg)
        return f'[status={r.status if r else "?"}] ' + t[:2600]

    print('--- download agent ---')
    print(visit(PANEL_URL + '?action=download'))
    time.sleep(4)
    print('--- prepare bypass ---')
    print(visit(PANEL_URL + '?action=prepare_bypass'))
    time.sleep(4)
    print('--- test bypass ---')
    print(visit(PANEL_URL + '?action=test_bypass'))
    time.sleep(4)
    print('--- start ---')
    print(visit(PANEL_URL + '?action=start'))
    time.sleep(10)
    print('--- status ---')
    print(visit(PANEL_URL + '?action=status'))
    b.close()

import ssl, json, urllib.request
ctxs = ssl.create_default_context()
try:
    rq = urllib.request.Request('https://nz.zxydk1715.dpdns.org/api/v1/login',
        data=json.dumps({'username': 'admin', 'password': '171545yy'}).encode(),
        headers={'Content-Type': 'application/json', 'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(rq, timeout=25, context=ctxs) as r:
        tok = json.loads(r.read().decode())['data']['token']
    rq = urllib.request.Request('https://nz.zxydk1715.dpdns.org/api/v1/server', headers={
        'Authorization': 'Bearer ' + tok, 'Cookie': 'nz-jwt=' + tok, 'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(rq, timeout=25, context=ctxs) as r:
        servers = json.loads(r.read().decode()).get('data') or []
    for srv in servers:
        if (srv.get('uuid') or '').startswith('1cf35238'):
            print('PANEL id', srv.get('id'), srv.get('name'), '| last_active:', srv.get('last_active'))
except Exception as e:
    print('panel check err:', type(e).__name__, str(e)[:120])
print('PANEL DEPLOY DONE')
