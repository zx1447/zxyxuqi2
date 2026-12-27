#!/usr/bin/env python3
"""dump all buttons + try the add-server modal flow."""
import re
from playwright.sync_api import sync_playwright

NZ = 'https://nz.zxydk1715.dpdns.org'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
NAME = 'hostrauz (wwwz.uz)'

def text_of(pg, limit=2000):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', '\n', t)
    t = re.sub(r'\n\s*\n+', '\n', t)
    return t.strip()[:limit]

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent=UA, viewport={'width': 1366, 'height': 900})
    pg = ctx.new_page()
    pg.goto(NZ + '/dashboard', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(6000)
    if 'login' in pg.url:
        pg.fill('input[type=text], input[name=username]', 'admin')
        pg.fill('input[type=password], input[name=password]', '171545yy')
        pg.keyboard.press('Enter')
        pg.wait_for_timeout(8000)
    pg.goto(NZ + '/dashboard#/server', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(6000)

    els = pg.eval_on_selector_all('button, a.btn, .btn, [role=button]',
        'els => els.map(e => ((e.innerText||e.textContent||"").trim().slice(0,40)) + " || " + e.className.toString().slice(0,50) + " || " + e.tagName).filter(s => s.length > 5).slice(0, 60)')
    print('--- all buttons ---')
    for x in els:
        print(x)

    # click the add-server-like button
    for label in ('添加服务器', '+ 添加服务器', '添加'):
        try:
            pg.get_by_text(label, exact=True).first.click()
            print('clicked:', label)
            break
        except Exception:
            continue
    pg.wait_for_timeout(4000)
    print('--- after click, page text ---')
    print(text_of(pg, 3000))
    inputs = pg.eval_on_selector_all('input, select, textarea',
        'els => els.map(e => (e.placeholder||e.name||e.id||"?") + " | type=" + e.type + " | visible=" + (e.offsetParent !== null)).slice(0, 30)')
    print('--- inputs ---')
    for x in inputs:
        print(x)
    b.close()
print('HRZ BTN DUMP DONE')
