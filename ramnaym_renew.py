#!/usr/bin/env python3
"""Use the real renewal flow for one RamNaym Cloud project."""
import os,sys,time,json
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


def diag_dump(page,tag):
    try:
        info=page.evaluate("""()=>{const g=id=>{const e=document.querySelector(id);
            return e?{cls:e.className.toString().slice(0,80),txt:(e.innerText||'').trim().slice(0,40),vis:!!(e.offsetWidth||e.offsetHeight)}:null};
            const scripts=[...document.querySelectorAll('script:not([src])')]
                .map(s=>s.textContent).filter(s=>/closeInter|continueMain|sponsor|renew/i.test(s))
                .map(s=>s.trim().slice(0,1200));
            return JSON.stringify({url:location.href.slice(0,90),title:document.title.slice(0,60),
            continueMain:g('#continueMain'),closeInter:g('#closeInter'),sponsorBtn:g('#sponsorBtn'),
            closeInterParent:(document.querySelector('#closeInter')?.parentElement?.outerHTML||'').slice(0,400),
            scripts:scripts})}""")
        print(f'DIAG[{tag}]:',info[:3500],flush=True)
    except Exception as e:
        print('DIAG failed:',type(e).__name__,flush=True)
    try:page.screenshot(path=f'/tmp/ramnaym_{tag}.png')
    except Exception:pass


def sponsored_pass(page,attempt):
    """赞助页一轮：等倒计时→继续→关闭。2026-12-08 23:48 run 在
    'waiting for the real countdown' 后 35s 超时且无诊断；改为 150s 轮询、
    兼容 target=_blank 新标签页、失败时 dump 页面状态。
    page 恒为 manage 页；赞助页可能是本页跳转，也可能是新标签。"""
    sponsor=page
    tabs=[p for p in page.context.pages if (urlparse(p.url).hostname or '')=='blitz-ly.com' and p is not page]
    if tabs:
        sponsor=tabs[0];print('Sponsored page opened in a new tab; using it.',flush=True)
    u=urlparse(sponsor.url)
    if u.scheme!='https' or u.hostname!='blitz-ly.com' or u.path!='/ramnaym-renew':
        raise RuntimeError(f'Unexpected sponsored renewal page: {sponsor.url[:90]}')
    print('Sponsored renewal page opened; waiting for the real countdown.',flush=True)
    # 记录赞助页发出的请求（看 closeInter 到底调了什么接口）
    seen=[]
    def _on_req(r):
        try:
            if r.resource_type in ('xhr','fetch') or r.method=='POST':seen.append(f'{r.method} {r.url[:110]}')
        except Exception:pass
    sponsor.on('request',_on_req)
    deadline=time.time()+150;ready=False;last=''
    while time.time()<deadline:
        try:
            st=sponsor.evaluate("""()=>{const e=document.querySelector('#continueMain');
                return e?{cls:e.className.toString(),txt:(e.innerText||'').trim().slice(0,40)}:null}""")
        except Exception:
            st=None  # 页面跳转瞬间 evaluate 可能抛错；忽略继续轮询
        if st and 'ready' in (st.get('cls') or ''):
            ready=True;break
        prog=str(st)
        if prog!=last:print('countdown state:',prog,flush=True);last=prog
        time.sleep(3)
    if not ready:
        diag_dump(sponsor,f'countdown_timeout_{attempt}')
        raise TimeoutError('#continueMain never became ready in 150s')
    # 2026-12-09 实测：普通 click 被 ad 覆盖层挡住（actionability 超时），
    # JS 合成 click 发出但续期未生效 → 站点可能校验真实点击/广告曝光。
    # 顺序：force click（受信任事件，跳过 hit-testing）→ 点 Open Sponsor 看广告
    # → 再 force closeInter → JS click 最后兜底。全程记录 XHR。
    def fclick(loc,tag):
        try:
            loc.click(timeout=8000,force=True)
            print(f'{tag} force click OK',flush=True);return True
        except Exception as e:
            print(f'{tag} force click 失败:',type(e).__name__,flush=True);return False
    if not sponsor.locator('#closeInter').is_visible():
        if not fclick(sponsor.locator('#continueMain'),'continueMain'):
            sponsor.evaluate("()=>{const e=document.querySelector('#continueMain'); if(e) e.click();}")
        time.sleep(2)
    if not sponsor.locator('#closeInter').is_visible():raise RuntimeError('Final continuation unavailable')
    if not fclick(sponsor.locator('#closeInter'),'closeInter'):
        try:
            sp=sponsor.locator('#sponsorBtn')
            if sp.count():
                try:sp.click(timeout=6000,force=True)
                except Exception:sp.evaluate("e=>e.click()")
                print('已点 Open Sponsor（看广告）…',flush=True)
                time.sleep(8)
                for p in sponsor.context.pages:
                    if p is not sponsor and 'blitz-ly.com' not in (p.url or ''):
                        try:p.close()
                        except Exception:pass
                sponsor.bring_to_front()
        except Exception as e:
            print('Open Sponsor 流程异常:',type(e).__name__,flush=True)
        if not fclick(sponsor.locator('#closeInter'),'closeInter(2)'):
            try:
                sponsor.evaluate("()=>{const e=document.querySelector('#closeInter'); if(e) e.click();}")
                print('closeInter JS click 兜底已发',flush=True)
            except Exception as e:
                print('closeInter JS click 失败:',type(e).__name__,flush=True)
    time.sleep(3)
    if seen:
        print('赞助页 XHR/POST:',json.dumps(seen[:12],ensure_ascii=False),flush=True)
    # 关闭按钮后：本页跳回 ramnaym，或新标签直接关闭 —— 两者都算流程走完
    try:
        sponsor.wait_for_url('https://ramnaymcloud.com/**',timeout=30000)
    except Exception:
        print('Sponsored page did not navigate back (likely closed); continuing on manage page.',flush=True)


def renew(page):
    on_manage(page);before=expiry(page);print('Expiry before (UTC):',before.isoformat(),flush=True)
    for attempt in (1,2):
        try:
            page.get_by_role('link',name='Renew Free for 24 hours').first.click(timeout=15000)
            page.wait_for_load_state('domcontentloaded',timeout=45000)
            sponsored_pass(page,attempt)
            break
        except Exception as e:
            if attempt==2:
                raise
            print(f'Sponsored pass 1 failed ({type(e).__name__}); reload and retry once…',flush=True)
            diag_dump(page,f'pass1_fail_{type(e).__name__}')
            on_manage(page)
    on_manage(page);after=expiry(page);print('Expiry after (UTC):',after.isoformat(),flush=True)
    if after<=before:
        diag_dump(page,'no_expiry_change')
        raise RuntimeError('Expiry did not advance; renewal unverified')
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
