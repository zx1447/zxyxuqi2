#!/usr/bin/env python3
"""Use the provider's visible AFK page without overriding focus or heartbeats."""
import os
import sys
import time
from decimal import Decimal
import requests
from playwright.sync_api import sync_playwright

BASE = 'https://freedash.sanatanhost.in'

def get_json(path, token):
    r = requests.get(BASE + path, headers={'Authorization': 'Bearer ' + token, 'Accept':'application/json'}, timeout=30, allow_redirects=False)
    if r.status_code != 200:
        raise RuntimeError(f'{path} returned HTTP {r.status_code}')
    return r.json()

def balance(token):
    j=get_json('/api/auth/session',token)
    if j.get('authenticated') is not True or not isinstance(j.get('user'),dict):
        raise RuntimeError('Dashboard session expired')
    return Decimal(str(j['user'].get('coins',0)))

def run():
    token=os.getenv('SANATAN_DASH_TOKEN','').strip()
    if not token: raise RuntimeError('Missing dashboard token')
    test=os.getenv('SANATAN_TEST_MODE')=='1'
    target=Decimal('100')
    before=balance(token)
    print('Initial coins:',before,flush=True)
    if before>=target:
        print('Reserve target reached; no AFK session needed',flush=True);return
    status=get_json('/api/afk/status',token)
    if status.get('active') is True:
        raise RuntimeError('An AFK session is already active; not interrupting it')
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=False)
        ctx=browser.new_context(viewport={'width':1360,'height':900})
        page=ctx.new_page()
        try:
            page.goto(BASE+'/',wait_until='domcontentloaded',timeout=60000)
            if page.url.split('/')[2] != 'freedash.sanatanhost.in':raise RuntimeError('Unexpected redirect')
            page.evaluate('(t) => localStorage.setItem("craftnode_token", t)',token)
            page.reload(wait_until='domcontentloaded',timeout=60000)
            page.locator('button:visible').filter(has_text='Earn Coins').first.click(timeout=60000)
            page.bring_to_front()
            visible=page.evaluate('document.visibilityState === "visible" && !document.hidden && document.hasFocus()')
            if not visible:raise RuntimeError('Browser is not visible and focused; no AFK started')
            page.get_by_role('button',name='Start AFK',exact=True).click(timeout=30000)
            page.get_by_role('button',name='Stop AFK',exact=True).wait_for(timeout=25000)
            print('AFK started through the provider page',flush=True)
            last=before; start=time.monotonic(); duration=185 if test else 220*60
            while time.monotonic()-start < duration:
                page.wait_for_timeout(30000)
                if not page.evaluate('document.visibilityState === "visible" && !document.hidden && document.hasFocus()'):
                    raise RuntimeError('Page lost visibility or focus; stopped')
                cur=balance(token)
                if cur!=last: print('Balance:',cur,flush=True);last=cur
                st=get_json('/api/afk/status',token)
                if st.get('active') is not True or st.get('paused') is True:
                    raise RuntimeError('Provider paused or ended AFK')
                if test and cur>before:
                    print('Real AFK credit verified',flush=True);return
                if cur>=target:
                    print('Reserve target reached',flush=True);return
                if time.monotonic()-start>180 and cur<=before:
                    raise RuntimeError('No actual AFK credit observed after 3 minutes')
            if test:raise RuntimeError('Test ended without verified credit')
            print('AFK time budget ended; latest balance:',last,flush=True)
        finally:
            try:
                stop=page.get_by_role('button',name='Stop AFK',exact=True)
                if stop.count() and stop.is_visible():stop.click(timeout=5000)
            except Exception: pass
            ctx.close();browser.close()

if __name__=='__main__':
    try:run()
    except Exception as e:
        print('ERROR:',str(e) if isinstance(e,RuntimeError) else type(e).__name__,file=sys.stderr,flush=True)
        sys.exit(1)
