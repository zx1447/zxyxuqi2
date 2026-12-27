#!/usr/bin/env python3
"""INFRAL panel: traffic usage page (Trafik sarfi) + account/plan page (Hisob, Tarif).
Login: try session cookies first (refresh token may renew), fallback password login."""
import os, re
from playwright.sync_api import sync_playwright

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
RAW = os.environ['HRZ_COOKIES']
USER = os.environ['HRZ_USER']
PASS = os.environ['HRZ_PASS']

def parse_cookies(raw, domain):
    out = []
    for part in raw.split(';'):
        part = part.strip()
        if '=' in part:
            k, v = part.split('=', 1)
            out.append({'name': k.strip(), 'value': v.strip(), 'path': '/', 'secure': True, 'domain': domain})
    return out

def text_of(pg, limit=2600):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', '\n', t)
    t = re.sub(r'\n\s*\n+', '\n', t)
    return t.strip()[:limit]

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent=UA, viewport={'width': 1366, 'height': 900})
    try:
        ctx.add_cookies(parse_cookies(RAW, 'hostrauz.shop'))
    except Exception as e:
        print('cookie inject err:', e)
    pg = ctx.new_page()
    pg.goto('https://hostrauz.shop/dashboard', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(7000)
    if '/login' in pg.url:
        print('session expired -> password login')
        pg.fill('#loginUser', USER)
        pg.fill('#loginPass', PASS)
        pg.click('#btnLoginSubmit')
        pg.wait_for_timeout(12000)
    print('dashboard url:', pg.url)
    if '/dashboard' in pg.url:
        try:
            pg.goto('https://infral.wwwz.uz/api/infral/sso/start', wait_until='domcontentloaded', timeout=60000)
            pg.wait_for_timeout(13000)
            print('infral url:', pg.url)
            print('=== Trafik sarfi ===')
            try:
                pg.get_by_text('Trafik sarfi').first.click()
                pg.wait_for_timeout(7000)
                print(text_of(pg, 3200))
            except Exception as e:
                print('trafik err:', e)
            print('=== Hisob, Tarif va API ===')
            try:
                pg.get_by_text('Hisob, Tarif').first.click()
                pg.wait_for_timeout(7000)
                print(text_of(pg, 2600))
            except Exception as e:
                print('hisob err:', e)
        except Exception as e:
            print('sso err:', e)
    b.close()
print('HRZ TRAFFIC PROBE DONE')
