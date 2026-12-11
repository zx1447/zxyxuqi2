#!/usr/bin/env python3
"""hostrauz.shop login + dashboard recon (uz self-hosted panel).
Credentials via env HRZ_USER / HRZ_PASS. Reports what the panel offers."""
import os, re
from playwright.sync_api import sync_playwright

U = os.environ['HRZ_USER']; P = os.environ['HRZ_PASS']
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'

def text_of(pg, limit=3000):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', '\n', t)
    t = re.sub(r'\n\s*\n+', '\n', t)
    return t.strip()[:limit]

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent=UA, viewport={'width': 1366, 'height': 900})
    pg = ctx.new_page()
    pg.goto('https://hostrauz.shop/login', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(5000)
    pg.fill('#loginUser', U)
    pg.fill('#loginPass', P)
    pg.click('#btnLoginSubmit')
    pg.wait_for_timeout(12000)
    print('after login url:', pg.url)
    print('--- page ---')
    print(text_of(pg, 4000))
    print('--- cookies ---')
    for c in ctx.cookies():
        print(c['name'], '=', (c['value'] or '')[:25], '| domain:', c['domain'])
    links = pg.eval_on_selector_all('a[href]', 'els => els.map(e => e.getAttribute("href") + " :: " + e.innerText.trim()).slice(0, 40)')
    print('--- links ---')
    for l in links[:40]:
        print(l)
    b.close()
print('HRZ PROBE DONE')
