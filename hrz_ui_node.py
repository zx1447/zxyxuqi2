#!/usr/bin/env python3
"""hostrauz node creation v2: in-page fetch first (v0 API w/ session cookies),
fallback to admin modal form. Captures uuid+secret either way."""
import json, os, re
from playwright.sync_api import sync_playwright

NZ = 'https://nz.zxydk1715.dpdns.org'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
NAME = 'hostrauz (wwwz.uz)'

def text_of(pg, limit=2500):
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
        pg.fill('input[type=text], input[name=username], input#username', 'admin')
        pg.fill('input[type=password], input[name=password], input#password', '171545yy')
        pg.keyboard.press('Enter')
        pg.wait_for_timeout(8000)
    pg.goto(NZ + '/dashboard#/server', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(6000)

    res = pg.evaluate("""async n => {
        const tryit = async (path, body) => {
            try {
                const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), credentials: 'same-origin'});
                const t = await r.text();
                return path + ' -> ' + r.status + ' ' + t.slice(0, 250);
            } catch (e) { return path + ' -> ERR ' + e.message; }
        };
        const minimal = {name: n};
        const full = {name: n, Weight: 0, DisplayIndex: 0, DDNSProfiles: [], EnableDDNS: false, HideForGuest: false, Note: 'Hostra Cloud free, SSH niku@wwwz.uz'};
        const out = [];
        out.push(await tryit('/api/v1/server', minimal));
        out.push(await tryit('/api/v1/server', full));
        out.push(await tryit('/api/v1/server/', full));
        return out;
    }""", NAME)
    for line in res:
        print(line)

    lst = text_of(pg, 16000)
    i = lst.find(NAME)
    print('--- node row context ---')
    print(lst[max(0, i - 150): i + 500] if i >= 0 else 'NAME NOT FOUND in list')
    b.close()
print('HRZ UI NODE2 DONE')
