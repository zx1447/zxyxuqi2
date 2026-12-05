#!/usr/bin/env python3
"""Use the real renewal flow for one RamNaym Cloud project."""
import os,sys,time
from datetime import datetime,timezone
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright,TimeoutError as BrowserTimeout

BASE='https://ramnaymcloud.com'
PROJECT=2214
MANAGE=f'{BASE}/manage/{PROJECT}'


def parse_expiry(value):
    if not value or not value.endswith('Z'):
        raise RuntimeError('Missing or invalid UTC expiry')
    dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.tzinfo is None:raise RuntimeError('Expiry lacks timezone')
    return dt.astimezone(timezone.utc)


def state_from_text(s):
    s=s.strip().lower()
    return s if s in ('running','offline','stopped','starting','building') else 'unknown'


def on_manage(page):
    page.goto(MANAGE,wait_until='domcontentloaded',timeout=45000)
    u=urlparse(page.url)
    if u.scheme!='https' or u.hostname!='ramnaymcloud.com' or u.path!=f'/manage/{PROJECT}':
        raise RuntimeError('Not on expected authenticated project page')
    page.locator('#freeTimeLeft').wait_for(state='attached',timeout=15000)


def expiry(page):
    return parse_expiry(page.locator('#freeTimeLeft').get_attribute('data-expires-at'))


def state(page):
    values=[]
    for e in page.locator('.status-badge').all():
        text=e.inner_text().strip()
        val=state_from_text(text)
        if val!='unknown':values.append(val)
    if len(set(values))!=1:raise RuntimeError('Could not determine a unique panel state')
    return values[0]


def login(page):
    username=os.environ.get('RAMNAYM_USERNAME','');password=os.environ.get('RAMNAYM_PASSWORD','')
    if not username or not password:raise RuntimeError('Missing RamNaym credentials')
    page.goto(BASE+'/login',wait_until='domcontentloaded',timeout=45000)
    if urlparse(page.url).hostname!='ramnaymcloud.com':raise RuntimeError('Unexpected login origin')
    page.locator('input[name=username]').fill(username)
    page.locator('input[name=password]').fill(password)
    page.locator('form button[type=submit]').click(timeout=10000)
    page.wait_for_url('**/dashboard*',timeout=30000)
    if urlparse(page.url).hostname!='ramnaymcloud.com':raise RuntimeError('Unexpected dashboard origin')
    print('Logged in to RamNaym Cloud.',flush=True)


def renew(page):
    on_manage(page);before=expiry(page);print('Expiry before (UTC):',before.isoformat(),flush=True)
    page.get_by_role('link',name='Renew Free for 24 hours').first.click(timeout=15000)
    page.wait_for_load_state('domcontentloaded',timeout=45000)
    u=urlparse(page.url)
    if u.scheme!='https' or u.hostname!='blitz-ly.com' or u.path!='/ramnaym-renew':
        raise RuntimeError('Unexpected sponsored renewal page')
    print('Sponsored renewal page opened; waiting for the real countdown.',flush=True)
    page.wait_for_function("() => {const e=document.querySelector('#continueMain'); return e && e.classList.contains('ready')}",timeout=60000)
    if not page.locator('#closeInter').is_visible():
        try:page.locator('#continueMain').click(timeout=5000)
        except BrowserTimeout:
            if not page.locator('#closeInter').is_visible():raise RuntimeError('Continue button blocked')
    if not page.locator('#closeInter').is_visible():raise RuntimeError('Final continuation unavailable')
    page.locator('#closeInter').click(timeout=15000)
    page.wait_for_url('https://ramnaymcloud.com/**',timeout=45000)
    on_manage(page);after=expiry(page);print('Expiry after (UTC):',after.isoformat(),flush=True)
    if after<=before:raise RuntimeError('Expiry did not advance; renewal unverified')
    print('Verified expiry advanced by',int((after-before).total_seconds()),'seconds.',flush=True)


def ensure_running(page):
    on_manage(page);current=state(page);print('Panel state:',current,flush=True)
    if current=='running':return
    if current in ('offline','stopped'):
        form=page.locator(f'form[action="/site/{PROJECT}/start"]')
        if form.count()!=1:raise RuntimeError('Start form unavailable; no start sent')
        try:form.locator('button[type=submit]').click(timeout=15000)
        except BrowserTimeout:print('Start result uncertain; checking without retry.',flush=True)
    elif current not in ('starting','building'):
        raise RuntimeError('Unexpected state; not sending a start')
    for _ in range(18):
        page.wait_for_timeout(5000);on_manage(page);current=state(page);print('Panel recheck:',current,flush=True)
        if current=='running':return
        if current not in ('offline','stopped','starting','building'):break
    raise RuntimeError('Running state not verified')


def main():
    errors=[]
    with sync_playwright() as w:
        browser=w.chromium.launch(headless=False,args=['--no-sandbox'])
        context=browser.new_context();page=context.new_page()
        try:
            login(page)
            for label,fn in [('renewal',renew),('power',ensure_running)]:
                try:fn(page)
                except Exception as e:
                    # Browser errors can include the one-time redirect URL; never print them.
                    message=str(e) if isinstance(e,RuntimeError) else type(e).__name__
                    print('FAILED',label,message,flush=True);errors.append(label)
        finally:
            context.close();browser.close()
    if errors:print('FAILED verification:',','.join(errors),flush=True);return 1
    print('Verified renewal and panel running state.',flush=True);return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as e:
        print('FAILED:',str(e) if isinstance(e,RuntimeError) else type(e).__name__,flush=True);sys.exit(1)
