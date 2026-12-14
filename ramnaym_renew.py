#!/usr/bin/env python3
"""Use the real renewal flow for one RamNaym Cloud project."""
import os,sys,time,json
from datetime import datetime,timezone
from urllib.parse import urlparse
from playwright.sync_api import TimeoutError as BrowserTimeout
from camoufox.sync_api import Camoufox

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


def wait_for_sponsor_page(page, timeout=20):
    """Allow the actual navigation or popup to finish; never accept another host."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for candidate in list(page.context.pages):
            try:
                u = urlparse(candidate.url)
                if u.scheme == 'https' and u.hostname == 'blitz-ly.com' and u.path == '/ramnaym-renew':
                    return candidate
            except Exception:
                pass
        page.wait_for_timeout(250)
    raise RuntimeError('Sponsored renewal page did not open on the expected host')


def sponsored_pass(page,attempt):
    """赞助页一轮：等倒计时→继续→关闭。2026-12-08 23:48 run 在
    'waiting for the real countdown' 后 35s 超时且无诊断；改为 150s 轮询、
    兼容 target=_blank 新标签页、失败时 dump 页面状态。
    page 恒为 manage 页；赞助页可能是本页跳转，也可能是新标签。"""
    sponsor=wait_for_sponsor_page(page)
    if sponsor is not page:
        print('Sponsored page opened in a new tab; using it.',flush=True)
    print('Sponsored renewal page opened; waiting for the real countdown.',flush=True)
    # 记录赞助页请求与 console 错误（12-09 实证 blitz-ly 加了 CF 保护）
    seen=[]
    def _on_req(r):
        try:
            u=r.url
            if 'challenges.cloudflare.com' in u:return
            if r.resource_type in ('xhr','fetch') or r.method=='POST':
                pd=''
                try:pd=(r.post_data or '')[:200]
                except Exception:pass
                seen.append(f'{r.method} {u[:110]} body={pd}')
        except Exception:pass
    sponsor.on('request',_on_req)
    resp_info=[]
    def _on_resp(r):
        try:
            if 'ramnaym-renew' in r.url or 'event' in r.url:
                resp_info.append(f'{r.status} {r.url[:110]}')
        except Exception:pass
    sponsor.on('response',_on_resp)
    console=[]
    def _on_console(m):
        try:
            if m.type in ('error','warning'):console.append(f'{m.type}:{m.text[:120]}')
        except Exception:pass
    sponsor.on('console',_on_console)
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
    # 12-09 三轮实证：①普通 click 被 CF/ad 层挡住（actionability 超时）
    # ②JS 合成 click 发出但续期不生效（XHR 只有 challenges.cloudflare.com）
    # → blitz-ly 新加了 CF 保护，closeInter 可能要 Turnstile token / 广告曝光。
    # 顺序：探测点 Turnstile → Open Sponsor 看广告 → continueMain → force
    # closeInter → 无跳转再 JS 兜底。全程记录请求与 console。
    def fclick(loc,tag):
        try:
            loc.click(timeout=8000,force=True)
            print(f'{tag} force click OK',flush=True);return True
        except Exception as e:
            print(f'{tag} force click 失败:',type(e).__name__,flush=True);return False
    # 1) 赞助页自己的 Turnstile（若有）→ 容器内复选框坐标点击
    try:
        tb=None
        for sel in ('iframe[src*="challenges.cloudflare.com"]','[class*="turnstile"]','[data-sitekey]'):
            loc=sponsor.locator(sel).first
            if loc.count():
                b=loc.bounding_box()
                if b and b.get('height',0)>20:tb=b;break
        if tb:
            sponsor.mouse.click(tb['x']+30,tb['y']+tb['height']/2)
            print(f'已点赞助页 Turnstile @({tb["x"]+30:.0f},{tb["y"]+tb["height"]/2:.0f})',flush=True)
            time.sleep(6)
    except Exception as e:
        print('赞助页 Turnstile 探测异常:',type(e).__name__,flush=True)
    # 2) 先看广告（Open Sponsor）——很多赞助流要求曝光后 continue 才生效
    try:
        sp=sponsor.locator('#sponsorBtn')
        if sp.count() and sp.is_visible():
            try:sp.click(timeout=6000,force=True)
            except Exception:sp.evaluate("e=>e.click()")
            print('已点 Open Sponsor（看广告）…',flush=True)
            time.sleep(9)
            for p in sponsor.context.pages:
                if p is not sponsor and 'blitz-ly.com' not in (p.url or ''):
                    try:p.close()
                    except Exception:pass
            sponsor.bring_to_front()
    except Exception as e:
        print('Open Sponsor 流程异常:',type(e).__name__,flush=True)
    # 3) continueMain 弹出 interstitial（12-09 JS dump 实证机制：
    #    closeInter 在 Turnstile token 到手前是 disabled 的；widget 渲染在
    #    #renewVerification（invisible 型自动出 token，visible 型要点复选框））
    if not fclick(sponsor.locator('#continueMain'),'continueMain'):
        sponsor.evaluate("()=>{const e=document.querySelector('#continueMain'); if(e) e.click();}")
    token_ok=False;last_click=0.0;last_log=0.0;deadline2=time.time()+150;err_seen=set()
    while time.time()<deadline2 and not token_ok:
        try:
            st=sponsor.evaluate("""()=>{const s=document.getElementById('renewStatus');
                const b=document.getElementById('closeInter');
                const w=document.getElementById('renewVerification');
                const i=(w||{querySelector:()=>null}).querySelector('input[name="cf-turnstile-response"]');
                let wid=null,resp='';
                try{wid=(typeof widgetId!=='undefined')?widgetId:null;
                    if (wid!==null && window.turnstile) resp=window.turnstile.getResponse(wid)||'';}catch(e){}
                return {status:s?s.textContent.slice(0,50):'',hasWidget:!!w,iframeN:w?w.querySelectorAll('iframe').length:0,
                    wid:wid,resp:!!resp,token:i?!!i.value:false,disabled:b?b.disabled:null,
                    tsApi:typeof window.turnstile,
                    iframes:[...document.querySelectorAll('iframe')].map(f=>f.src.slice(0,60)).slice(0,6)}}""")
        except Exception as e:
            if type(e).__name__ not in err_seen:
                err_seen.add(type(e).__name__)
                print('token 循环 evaluate 异常:',type(e).__name__,str(e)[:110],flush=True)
            st=None
        if st:
            now=time.time()
            if now-last_log>12 or st.get('resp') or st.get('token') or st.get('disabled') is False:
                print('token 等待状态:',json.dumps(st,ensure_ascii=False)[:400],flush=True)
                last_log=now
            if st.get('resp') or st.get('token') or st.get('disabled') is False:
                token_ok=True;break
            # 自愈：widget 尚未渲染（wid=null）→ 建容器 + 手动渲染
            if st.get('tsApi')=='object' and st.get('wid') is None and time.time()-last_click>7:
                try:
                    r=sponsor.evaluate("""()=>{
                        const c=document.querySelector('.inter-card');
                        if (!document.getElementById('renewVerification') && c){
                            const d=document.createElement('div');
                            d.id='renewVerification'; c.insertBefore(d, document.getElementById('closeInter'));
                        }
                        try{ if (typeof renderRenewWidget==='function'){renderRenewWidget();return 'rendered'}
                             return 'no-fn'}catch(e){return 'err:'+String(e).slice(0,60)}}""")
                    print('widget 渲染:',r,flush=True)
                except Exception as e:
                    print('widget 渲染异常:',type(e).__name__,flush=True)
                last_click=time.time()
            # Turnstile 内容在 shadow DOM 里（iframeN 恒 0）→ 按容器 bbox 坐标点复选框
            if st.get('wid') is not None and time.time()-last_click>9:
                try:
                    tb=sponsor.locator('#renewVerification').first.bounding_box()
                    if tb and tb.get('height',0)>10:
                        x,y=tb['x']+30,tb['y']+tb['height']/2
                        sponsor.mouse.click(x,y)
                        print(f"已点 Turnstile 容器复选框 @({x:.0f},{y:.0f})（shadow DOM 坐标点击）",flush=True)
                    else:
                        print('容器 bbox 异常:',tb,flush=True)
                except Exception as e:
                    print('容器点击异常:',type(e).__name__,flush=True)
                last_click=time.time()
        time.sleep(3)
    if not token_ok:
        diag_dump(sponsor,'no_turnstile_token')
        raise TimeoutError('interstitial Turnstile token not obtained in 90s')
    print('Turnstile token OK，点 closeInter 续期…',flush=True)
    # 4) closeInter（此时已 enable）；无跳转 → JS 兜底一次
    if fclick(sponsor.locator('#closeInter'),'closeInter'):
        time.sleep(4)
        try:
            still='blitz-ly.com' in (sponsor.url or '')
        except Exception:
            still=False
        if still:
            print('force click 后无跳转，JS click 兜底…',flush=True)
            sponsor.evaluate("()=>{const e=document.querySelector('#closeInter'); if(e) e.click();}")
    else:
        try:
            sponsor.evaluate("()=>{const e=document.querySelector('#closeInter'); if(e) e.click();}")
            print('closeInter JS click 兜底已发',flush=True)
        except Exception as e:
            print('closeInter JS click 失败:',type(e).__name__,flush=True)
    time.sleep(3)
    if seen:print('赞助页 XHR/POST:',json.dumps(seen[:12],ensure_ascii=False),flush=True)
    if resp_info:print('赞助页响应码:',json.dumps(resp_info[:10],ensure_ascii=False),flush=True)
    if console:print('赞助页 console:',json.dumps(console[:8],ensure_ascii=False),flush=True)
    # 完整 dump 赞助页 inline JS（离线分析 closeInter/event 的真实逻辑）
    try:
        js=sponsor.evaluate("""()=>{const out=[];
            const link=[...document.querySelectorAll('a')].find(a=>/blitz-ly/i.test(a.href||''));
            out.push('RENEW_LINK='+(link?link.href:'none').slice(0,300));
            [...document.querySelectorAll('script:not([src])')]
              .filter(s=>/closeInter|continueMain|event|sponsor|renew/i.test(s.textContent))
              .slice(0,3).forEach((s,i)=>out.push('SCRIPT'+i+'='+s.textContent.trim().slice(0,11000)));
            return out.join('\\n\\n')}""")
        print('SPONSOR_JS_DUMP_BEGIN',flush=True)
        for chunk in [js[i:i+3800] for i in range(0,min(len(js),38000),3800)]:
            print(chunk,flush=True)
        print('SPONSOR_JS_DUMP_END',flush=True)
    except Exception as e:
        print('JS dump 失败:',type(e).__name__,flush=True)
    # 关闭按钮后：本页跳回 ramnaym，或新标签直接关闭 —— 两者都算流程走完
    try:
        sponsor.wait_for_url('https://ramnaymcloud.com/**',timeout=45000)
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


def run_flow(proxy_str,tag):
    """跑一遍完整流程。0=成功；1=有环节失败。camoufox 反指纹 +
    家宽代理（blitz-ly 的 Turnstile 12-09 实证：数据中心 IP + 裸
    Chromium 20+ 次坐标点击 token 永远不来，balkanpro 同款组合可过）。"""
    print(f"=== {tag} 模式 ===",flush=True)
    errors=[]
    proxy={"server":proxy_str} if proxy_str else None
    try:
        with Camoufox(headless=True,humanize=True,proxy=proxy,geoip=bool(proxy)) as browser:
            ctx=browser.new_context(viewport={"width":1366,"height":900},locale="en-US")
            page=ctx.new_page()
            try:
                login(page)
                for label,fn in [('renewal',renew),('power',ensure_running)]:
                    try:fn(page)
                    except Exception as e:
                        # Browser errors can include the one-time redirect URL; never print them.
                        message=str(e) if isinstance(e,RuntimeError) else type(e).__name__
                        print('FAILED',label,message,flush=True);errors.append(label)
            finally:
                ctx.close()
    except Exception as e:
        print(f'浏览器/隧道异常（{tag}）:',type(e).__name__,str(e)[:120],flush=True)
        return 2
    if errors:print('FAILED verification:',','.join(errors),flush=True);return 1
    print('Verified renewal and panel running state.',flush=True);return 0


def main():
    home=os.environ.get('HOME_PROXY','').strip()
    if home:
        rc=run_flow(home,'家宽')
        if rc==0:return 0
        print('家宽模式未成功，降级直连…',flush=True)
    else:
        print('HOME_PROXY 未设置，直接直连模式',flush=True)
    return run_flow(None,'直连')

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as e:
        print('FAILED:',str(e) if isinstance(e,RuntimeError) else type(e).__name__,flush=True);sys.exit(1)
