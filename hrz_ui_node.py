#!/usr/bin/env python3
"""hostrauz deploy v2: create node via nezha admin UI (playwright), grab uuid+secret,
then SSH deploy agent under pm2. Env: HRZ_SSH_PASS."""
import json, os, re, subprocess, time, uuid as uuidlib

NZ = 'https://nz.zxydk1715.dpdns.org'
PASS = os.environ['HRZ_SSH_PASS']
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
NAME = 'hostrauz (wwwz.uz)'

def text_of(pg, limit=2500):
    t = re.sub(r'<script.*?</script>', ' ', pg.content(), flags=re.S)
    t = re.sub(r'<style.*?</style>', ' ', t, flags=re.S)
    t = re.sub(r'<[^>]+>', '\n', t)
    t = re.sub(r'\n\s*\n+', '\n', t)
    return t.strip()[:limit]

with __import__('playwright.sync_api', fromlist=['sync_playwright']).sync_playwright() as pw:
    b = pw.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent=UA, viewport={'width': 1366, 'height': 900})
    pg = ctx.new_page()

    # --- admin login via UI ---
    pg.goto(NZ + '/dashboard', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(6000)
    if 'login' in pg.url or 'sign' in pg.url:
        pg.fill('input[type=text], input[name=username], input#username', 'admin')
        pg.fill('input[type=password], input[name=password], input#password', '171545yy')
        pg.keyboard.press('Enter')
        pg.wait_for_timeout(8000)
    print('panel url after login:', pg.url)
    # goto servers admin page
    pg.goto(NZ + '/dashboard#/server', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(6000)

    existing = text_of(pg, 12000)
    if NAME in existing:
        m = re.search(re.escape(NAME) + r'[\s\S]{0,400}?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', existing)
        print('node already exists')
    else:
        # click add-server button
        clicked = False
        for label in ('添加服务器', 'Add Server', '新增服务器'):
            try:
                pg.get_by_text(label, exact=False).first.click()
                clicked = True; break
            except Exception:
                pass
        print('add button clicked:', clicked)
        pg.wait_for_timeout(4000)
        print('--- form page text ---')
        print(text_of(pg, 2500))
        # fill name field
        try:
            pg.fill('input[placeholder*="名"], input[placeholder*="name" i], input#name', NAME)
        except Exception as e:
            print('fill err:', e)
        pg.wait_for_timeout(1000)
        # submit
        try:
            pg.get_by_text('保存', exact=False).first.click()
        except Exception:
            try: pg.keyboard.press('Enter')
            except Exception: pass
        pg.wait_for_timeout(5000)
    # re-read server list to capture uuid+secret of the new node
    pg.goto(NZ + '/dashboard#/server', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(7000)
    lst = text_of(pg, 16000)
    i = lst.find(NAME)
    print('--- node row context ---')
    print(lst[max(0, i - 200): i + 600] if i >= 0 else 'NAME NOT FOUND in list')
    b.close()
print('HRZ UI NODE DONE')
