#!/usr/bin/env python3
"""hostrauz/wwwz dashboard recon with user-provided session cookies.
HRZ_COOKIES secret = raw cookie header string (__Host-wwwz_did=...; __Host-wwwz_token=...; ...).
Tries hostrauz.shop first (user's entry), falls back to wwwz.uz (same system)."""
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
            out.append({'name': k.strip(), 'value': v.strip(), 'path': '/', 'secure': True})
    return out

def text_of(pg, limit=3500):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', '\n', t)
    t = re.sub(r'\n\s*\n+', '\n', t)
    return t.strip()[:limit]

cookies = parse_cookies(RAW)
print('parsed cookies:', [c['name'] for c in cookies])

with sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    for domain, base in (('hostrauz.shop', 'https://hostrauz.shop'), ('wwwz.uz', 'https://wwwz.uz')):
        ctx = b.new_context(user_agent=UA, viewport={'width': 1366, 'height': 900})
        cs = []
        for c in cookies:
            c2 = dict(c); c2['domain'] = domain
            cs.append(c2)
        try:
            ctx.add_cookies(cs)
        except Exception as e:
            print(domain, 'add_cookies err:', e); ctx.close(); continue
        pg = ctx.new_page()
        try:
            r = pg.goto(base + '/dashboard', wait_until='domcontentloaded', timeout=60000)
            pg.wait_for_timeout(9000)
            print(f'=== {domain} /dashboard: status={r.status if r else "?"} url={pg.url}')
            if '/login' in pg.url:
                print('-> redirected to login, cookie not valid on this domain')
            else:
                print(text_of(pg, 3500))
                links = pg.eval_on_selector_all('a[href]', 'els => els.map(e => e.getAttribute("href") + " :: " + e.innerText.trim().slice(0,60)).slice(0, 60)')
                print('--- links ---')
                for l in links[:60]:
                    print(l)
                ctx.close()
                break
        except Exception as e:
            print(domain, 'goto err:', e)
        ctx.close()
    b.close()
print('HRZ COOKIE PROBE DONE')
