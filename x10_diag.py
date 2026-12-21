#!/usr/bin/env python3
"""x10 diagnostic 2026-12-21: FTP file check + site panel probe (browser) +
DA login landing dump. Read-only, no state changes."""
import ftplib, json, os, re
from playwright.sync_api import sync_playwright

USER = os.environ['DA_USER']; PASS = os.environ['DA_PASS']
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'

def strip_html(h):
    t = re.sub(r'<script.*?</script>', ' ', h, flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'\s+', ' ', t)

print('=== 1. FTP probe (x14.x10hosting.com:21, no JS shield) ===')
try:
    f = ftplib.FTP()
    f.connect('x14.x10hosting.com', 21, timeout=30)
    f.login(USER, PASS)
    print('FTP login OK, pwd:', f.pwd())
    for d in ('domains/maikeyy.x10.mx/public_html', '.stfp', 'domains/maikeyy.x10.mx'):
        try:
            print(f'--- LIST {d}:')
            f.retrlines(f'LIST {d}')
        except Exception as e:
            print(d, 'LIST err:', str(e)[:120])
    try:
        print('quota (SITE QUOTA):')
        print(f.sendcmd('SITE QUOTA'))
    except Exception as e:
        print('quota err:', str(e)[:120])
    f.quit()
except Exception as e:
    print('FTP err:', type(e).__name__, str(e)[:200])

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent=UA)
    pg = ctx.new_page()

    print('=== 2. site panel probe (browser passes LiteSpeed) ===')
    try:
        pg.goto('http://maikeyy.x10.mx/nezha_panel_full.php?action=status',
                wait_until='domcontentloaded', timeout=45000)
        pg.wait_for_timeout(12000)
        print('URL now:', pg.url)
        print('TITLE:', pg.title())
        print('TEXT:', strip_html(pg.content())[:600])
    except Exception as e:
        print('site err:', type(e).__name__, str(e)[:200])

    print('=== 3. DA login landing dump ===')
    try:
        pg.goto('https://x14.x10hosting.com:2222/evo/login',
                wait_until='domcontentloaded', timeout=45000)
        pg.wait_for_timeout(20000)
        print('URL now:', pg.url)
        print('TITLE:', pg.title())
        print('TEXT:', strip_html(pg.content())[:800])
        try:
            inputs = pg.eval_on_selector_all(
                'input',
                'els => els.map(e => ({name: e.name, id: e.id, type: e.type, visible: !!e.offsetParent}))')
            print('INPUTS:', json.dumps(inputs[:12]) if inputs else 'NONE')
        except Exception as ee:
            print('inputs err:', str(ee)[:120])
        try:
            btns = pg.eval_on_selector_all(
                'button, input[type=submit]',
                'els => els.slice(0,6).map(e => e.outerHTML.slice(0,140))')
            print('BUTTONS:', btns)
        except Exception as ee:
            print('buttons err:', str(ee)[:120])
    except Exception as e:
        print('DA err:', type(e).__name__, str(e)[:200])
    b.close()
