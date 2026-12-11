#!/usr/bin/env python3
"""Round 2: project mike detail + Infra Manager SSO target."""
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
    pg.wait_for_timeout(6000)

    print('=== project overview (#p/mike/overview) ===')
    pg.goto('https://hostrauz.shop/dashboard#p/mike/overview', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(8000)
    print(text_of(pg, 3000))

    print('=== Infra Manager SSO ===')
    try:
        r = pg.goto('https://infral.wwwz.uz/api/infral/sso/start', wait_until='domcontentloaded', timeout=60000)
        pg.wait_for_timeout(12000)
        print('status:', r.status if r else '?', 'url:', pg.url)
        print(text_of(pg, 2500))
    except Exception as e:
        print('sso err:', e)
    b.close()
print('HRZ PROBE2 DONE')
