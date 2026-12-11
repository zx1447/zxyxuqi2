#!/usr/bin/env python3
"""Round 4: INFRAL panel - SSH access info + live shell environment probe."""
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

    # SSO into INFRAL
    pg.goto('https://hostrauz.shop/dashboard', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(4000)
    pg.goto('https://infral.wwwz.uz/api/infral/sso/start', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(13000)
    print('infral url:', pg.url)

    print('=== SSH access page ===')
    try:
        pg.get_by_text('IP va SSH').first.click()
        pg.wait_for_timeout(7000)
        print(text_of(pg, 3500))
    except Exception as e:
        print('ssh page err:', e)

    print('=== Shell client ===')
    try:
        pg.get_by_text('Shell-klient').first.click()
        pg.wait_for_timeout(9000)
        # try typing a command into terminal (xterm-like)
        body = pg.locator('body')
        body.press('ControlOrMeta+Alt+t') if False else None
        print(text_of(pg, 1800))
        # click terminal area and type
        try:
            pg.get_by_text('mike', exact=False).first.click()
        except Exception:
            pass
        pg.keyboard.type('uname -a && id && pwd && cat /etc/os-release | head -2\n', delay=30)
        pg.wait_for_timeout(6000)
        print('--- after uname ---')
        print(text_of(pg, 2500))
    except Exception as e:
        print('shell err:', e)
    b.close()
print('HRZ PROBE4 DONE')
