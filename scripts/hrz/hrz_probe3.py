#!/usr/bin/env python3
"""Round 3: bigger text window on project page, SSO target, live site check."""
import os, re
from playwright.sync_api import sync_playwright

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
RAW = os.environ['HRZ_COOKIES']

def parse_cookies(raw):
    out = []
    for part in raw.split(';'):
        part = part.strip()
        if '=' in part:
            k, v = part.split('=', 1)
            out.append({'name': k.strip(), 'value': v.strip(), 'path': '/', 'secure': True, 'domain': 'hostrauz.shop'})
    return out

def text_of(pg, limit=3000):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', '\n', t)
    t = re.sub(r'\n\s*\n+', '\n', t)
    return t.strip()[:limit]

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent=UA, viewport={'width': 1366, 'height': 900})
    ctx.add_cookies(parse_cookies(RAW))
    pg = ctx.new_page()

    pg.goto('https://hostrauz.shop/dashboard', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(5000)
    pg.goto('https://hostrauz.shop/dashboard#p/mike/overview', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(9000)
    print('=== project page full text ===')
    print(text_of(pg, 7000))
    btns = pg.eval_on_selector_all('button, a[href*="p/mike"]',
        'els => els.map(e => (e.innerText || "").trim().slice(0,50) + " | " + (e.getAttribute("href") || e.tagName)).filter(s => s.length > 4).slice(0, 50)')
    print('--- buttons/links ---')
    for x in btns[:50]:
        print(x)

    print('=== Infra Manager SSO ===')
    try:
        r = pg.goto('https://infral.wwwz.uz/api/infral/sso/start', wait_until='domcontentloaded', timeout=60000)
        pg.wait_for_timeout(13000)
        print('status:', r.status if r else '?', 'url:', pg.url)
        print(text_of(pg, 3500))
    except Exception as e:
        print('sso err:', e)
    b.close()
print('HRZ PROBE3 DONE')
