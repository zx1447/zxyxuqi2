#!/usr/bin/env python3
"""Round 5: reveal SSH password, then SSH probe + agent deploy from runner."""
import os, re, time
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

def text_of(pg, limit=2500):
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
    pg.wait_for_timeout(4000)
    pg.goto('https://infral.wwwz.uz/api/infral/sso/start', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(13000)
    pg.get_by_text('IP va SSH').first.click()
    pg.wait_for_timeout(7000)

    # reveal the password
    try:
        pg.get_by_text("Ko'rsatish").first.click()
        pg.wait_for_timeout(3000)
    except Exception as e:
        print('reveal err:', e)
    t = text_of(pg, 4500)
    print('--- ssh page after reveal ---')
    print(t)
    b.close()
print('HRZ PROBE5 DONE')
