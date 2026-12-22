#!/usr/bin/env python3
"""通用"赞助页续期"方法（从 ramnaym_renew.py 提取，站点无关）。

六阶段方法：
  ① 会话   browser_session：camoufox 反指纹 + 家宽代理（可选）+ humanize
  ② 登录   站点适配器提供 login(page)
  ③ 入口   renew_by_sponsor：navigate→读到期→点续期入口（适配器提供回调）
  ④ 赞助页 wait_sponsored_page：等本页跳转或新标签，仅接受白名单 host/path
  ⑤ 过闸   sponsored_pass：倒计时轮询 → Turnstile token（自愈渲染 + shadow DOM
           坐标点击）→ force click + JS 兜底；全程记录 XHR/console，失败 dump
  ⑥ 验证   回 manage 页再读到期时间，必须前进才算成功

站点差异（host/path、元素 id、JS 全局名、文案正则）全部由 config dict 提供，
必需键：sponsor_host / sponsor_path / return_glob；其余有默认值。
参考适配器：ramnaym_renew.py（SPONSOR_CFG）。
"""
import json,re,time
from contextlib import contextmanager
from datetime import datetime,timezone
from urllib.parse import urlparse
from camoufox.sync_api import Camoufox

VALID_STATES=('running','offline','stopped','starting','building')

# 赞助页过闸的默认参数：选择器 id / JS 全局名 / 超时。站点在 config 里覆盖。
SPONSOR_DEFAULTS={
    'countdown_id':'continueMain',   # 倒计时结束后变 ready 的按钮
    'ready_kw':'ready',              # ready 状态的 class 关键字
    'sponsor_btn_id':'sponsorBtn',   # "看广告"按钮（很多流要求曝光后 continue 才生效）
    'status_id':'renewStatus',       # interstitial 状态文案元素
    'close_id':'closeInter',         # 拿到 token 前 disabled 的关闭/继续按钮
    'container_id':'renewVerification',  # Turnstile widget 容器
    'card_sel':'.inter-card',        # widget 自愈渲染时插容器的卡片元素
    'widget_var':'widgetId',         # 页面 JS 里存的 widget id 全局名
    'render_fn':'renderRenewWidget', # 页面 JS 的手动渲染函数名
    'dump_kw':'closeInter|continueMain|event|sponsor|renew',  # inline JS dump 过滤
    'countdown_s':150,
    'token_s':150,
    'ad_watch_s':9,
}

# ---- evaluate JS 模板（__TOKEN__ 由 config 替换；均为自有常量，无注入面）----

_COUNTDOWN_JS="""()=>{const e=document.getElementById('__COUNTDOWN__');
    return e?{cls:e.className.toString(),txt:(e.innerText||'').trim().slice(0,40)}:null}"""

_TOKEN_STATUS_JS="""()=>{const s=document.getElementById('__STATUS__');
    const b=document.getElementById('__CLOSE__');
    const w=document.getElementById('__CONTAINER__');
    const i=(w||{querySelector:()=>null}).querySelector('input[name="cf-turnstile-response"]');
    let wid=null,resp='';
    try{wid=(typeof __WVAR__!=='undefined')?__WVAR__:null;
        if (wid!==null && window.turnstile) resp=window.turnstile.getResponse(wid)||'';}catch(e){}
    return {status:s?s.textContent.slice(0,50):'',hasWidget:!!w,iframeN:w?w.querySelectorAll('iframe').length:0,
        wid:wid,resp:!!resp,token:i?!!i.value:false,disabled:b?b.disabled:null,
        tsApi:typeof window.turnstile,
        iframes:[...document.querySelectorAll('iframe')].map(f=>f.src.slice(0,60)).slice(0,6)}}"""

_RENDER_WIDGET_JS="""()=>{
    const c=document.querySelector('__CARD__');
    if (!document.getElementById('__CONTAINER__') && c){
        const d=document.createElement('div');
        d.id='__CONTAINER__'; c.insertBefore(d, document.getElementById('__CLOSE__'));
    }
    try{ if (typeof __RENDER__==='function'){__RENDER__();return 'rendered'}
         return 'no-fn'}catch(e){return 'err:'+String(e).slice(0,60)}}"""

_SPONSOR_JS_DUMP="""()=>{const out=[];
    const link=[...document.querySelectorAll('a')].find(a=>/__HOST_RE__/i.test(a.href||''));
    out.push('RENEW_LINK='+(link?link.href:'none').slice(0,300));
    [...document.querySelectorAll('script:not([src])')]
      .filter(s=>/__DUMP_KW__/i.test(s.textContent))
      .slice(0,3).forEach((s,i)=>out.push('SCRIPT'+i+'='+s.textContent.trim().slice(0,11000)));
    return out.join('\\n\\n')}"""


def utc_expiry(value):
    """'2026-12-06T05:36:08Z' → aware UTC datetime；缺 Z/缺时区/非法 → 异常。"""
    if not value or not value.endswith('Z'):
        raise RuntimeError('Missing or invalid UTC expiry')
    dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.tzinfo is None:raise RuntimeError('Expiry lacks timezone')
    return dt.astimezone(timezone.utc)


def panel_state(text,valid=VALID_STATES):
    """面板状态归一化；未知状态一律 'unknown'（调用方据此拒绝自动操作）。"""
    text=text.strip().lower()
    return text if text in valid else 'unknown'


@contextmanager
def browser_session(proxy_str,*,viewport=(1366,900),locale='en-US'):
    """camoufox 反指纹会话：proxy_str=None 直连；yield 出 page，退出自动清理。"""
    proxy={"server":proxy_str} if proxy_str else None
    with Camoufox(headless=True,humanize=True,proxy=proxy,geoip=bool(proxy)) as browser:
        ctx=browser.new_context(viewport={"width":viewport[0],"height":viewport[1]},locale=locale)
        page=ctx.new_page()
        try:
            yield page
        finally:
            ctx.close()


def run_renewal_flow(proxy_str,*,tag,login,steps,success_msg='Verified all renewal steps.',
                     viewport=(1366,900),locale='en-US'):
    """①+②+⑥的编排：登录后逐项执行 steps=[(label,fn(page))]，单项失败记录后继续。
    返回 0=成功；1=有环节失败；2=浏览器/隧道异常（login 失败也算 2，与原语义一致）。"""
    print(f"=== {tag} 模式 ===",flush=True)
    errors=[]
    try:
        with browser_session(proxy_str,viewport=viewport,locale=locale) as page:
            login(page)
            for label,fn in steps:
                try:fn(page)
                except Exception as e:
                    # Browser errors can include the one-time redirect URL; never print them.
                    message=str(e) if isinstance(e,RuntimeError) else type(e).__name__
                    print('FAILED',label,message,flush=True);errors.append(label)
    except Exception as e:
        print(f'浏览器/隧道异常（{tag}）:',type(e).__name__,str(e)[:120],flush=True)
        return 2
    if errors:print('FAILED verification:',','.join(errors),flush=True);return 1
    print(success_msg,flush=True);return 0


def wait_sponsored_page(page,*,host,path,timeout=20):
    """④ 等赞助页就绪：本页跳转或弹新标签都接受，但 host/path 必须精确匹配。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for candidate in list(page.context.pages):
            try:
                u = urlparse(candidate.url)
                if u.scheme == 'https' and u.hostname == host and u.path == path:
                    return candidate
            except Exception:
                pass
        page.wait_for_timeout(250)
    raise RuntimeError('Sponsored renewal page did not open on the expected host')


def force_click(loc,tag):
    """普通 click 常被 CF/ad 层的 actionability 检查挡住 → force click。"""
    try:
        loc.click(timeout=8000,force=True)
        print(f'{tag} force click OK',flush=True);return True
    except Exception as e:
        print(f'{tag} force click 失败:',type(e).__name__,flush=True);return False


def js_click(page,selector):
    """DOM 合成 click 兜底（12-09 实证：force click 无跳转时可用）。"""
    page.evaluate("()=>{const e=document.querySelector('"+selector+"'); if(e) e.click();}")


def sponsored_pass(page,attempt,config):
    """⑤ 赞助页过闸一轮。page 恒为 manage 页；赞助页可能是本页跳转，也可能是新标签。

    顺序（12-09 三轮实证）：探测点赞助页自己的 Turnstile → Open Sponsor 看广告 →
    continueMain 弹出 interstitial → 等 Turnstile token（自愈渲染容器 + shadow DOM
    坐标点复选框）→ closeInter（token 到手才 enable）→ 无跳转再 JS 兜底。
    全程记录请求与 console；倒计时/token 超时时经 config['diag'] dump 页面状态。
    """
    cfg={**SPONSOR_DEFAULTS,**config}
    diag=cfg.get('diag')
    sponsor=wait_sponsored_page(page,host=cfg['sponsor_host'],path=cfg['sponsor_path'])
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
            if cfg['sponsor_path'] in r.url or 'event' in r.url:
                resp_info.append(f'{r.status} {r.url[:110]}')
        except Exception:pass
    sponsor.on('response',_on_resp)
    console=[]
    def _on_console(m):
        try:
            if m.type in ('error','warning'):console.append(f'{m.type}:{m.text[:120]}')
        except Exception:pass
    sponsor.on('console',_on_console)
    # 1) 倒计时：#continueMain 的 class 出现 ready 才算真倒计时结束
    countdown_js=_COUNTDOWN_JS.replace('__COUNTDOWN__',cfg['countdown_id'])
    deadline=time.time()+cfg['countdown_s'];ready=False;last=''
    while time.time()<deadline:
        try:
            st=sponsor.evaluate(countdown_js)
        except Exception:
            st=None  # 页面跳转瞬间 evaluate 可能抛错；忽略继续轮询
        if st and cfg['ready_kw'] in (st.get('cls') or ''):
            ready=True;break
        prog=str(st)
        if prog!=last:print('countdown state:',prog,flush=True);last=prog
        time.sleep(3)
    if not ready:
        if diag:diag(sponsor,f'countdown_timeout_{attempt}')
        raise TimeoutError(f"#{cfg['countdown_id']} never became ready in {cfg['countdown_s']}s")
    # 2) 赞助页自己的 Turnstile（若有）→ 容器内复选框坐标点击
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
    # 3) 先看广告（Open Sponsor）——很多赞助流要求曝光后 continue 才生效
    try:
        sp=sponsor.locator('#'+cfg['sponsor_btn_id'])
        if sp.count() and sp.is_visible():
            try:sp.click(timeout=6000,force=True)
            except Exception:sp.evaluate("e=>e.click()")
            print('已点 Open Sponsor（看广告）…',flush=True)
            time.sleep(cfg['ad_watch_s'])
            for p in sponsor.context.pages:
                if p is not sponsor and cfg['sponsor_host'] not in (p.url or ''):
                    try:p.close()
                    except Exception:pass
            sponsor.bring_to_front()
    except Exception as e:
        print('Open Sponsor 流程异常:',type(e).__name__,flush=True)
    # 4) continueMain 弹出 interstitial（12-09 JS dump 实证机制：
    #    closeInter 在 Turnstile token 到手前是 disabled 的；widget 渲染在
    #    容器元素里（invisible 型自动出 token，visible 型要点复选框））
    if not force_click(sponsor.locator('#'+cfg['countdown_id']),cfg['countdown_id']):
        js_click(sponsor,'#'+cfg['countdown_id'])
    token_js=(_TOKEN_STATUS_JS.replace('__STATUS__',cfg['status_id'])
        .replace('__CLOSE__',cfg['close_id']).replace('__CONTAINER__',cfg['container_id'])
        .replace('__WVAR__',cfg['widget_var']))
    render_js=(_RENDER_WIDGET_JS.replace('__CARD__',cfg['card_sel'])
        .replace('__CONTAINER__',cfg['container_id']).replace('__CLOSE__',cfg['close_id'])
        .replace('__RENDER__',cfg['render_fn']))
    token_ok=False;last_click=0.0;last_log=0.0;deadline2=time.time()+cfg['token_s'];err_seen=set()
    while time.time()<deadline2 and not token_ok:
        try:
            st=sponsor.evaluate(token_js)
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
                    r=sponsor.evaluate(render_js)
                    print('widget 渲染:',r,flush=True)
                except Exception as e:
                    print('widget 渲染异常:',type(e).__name__,flush=True)
                last_click=time.time()
            # Turnstile 内容在 shadow DOM 里（iframeN 恒 0）→ 按容器 bbox 坐标点复选框
            if st.get('wid') is not None and time.time()-last_click>9:
                try:
                    tb=sponsor.locator('#'+cfg['container_id']).first.bounding_box()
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
        if diag:diag(sponsor,'no_turnstile_token')
        raise TimeoutError(f"interstitial Turnstile token not obtained in {cfg['token_s']}s")
    print(f"Turnstile token OK，点 {cfg['close_id']} 续期…",flush=True)
    # 5) closeInter（此时已 enable）；无跳转 → JS 兜底一次
    if force_click(sponsor.locator('#'+cfg['close_id']),cfg['close_id']):
        time.sleep(4)
        try:
            still=cfg['sponsor_host'] in (sponsor.url or '')
        except Exception:
            still=False
        if still:
            print('force click 后无跳转，JS click 兜底…',flush=True)
            js_click(sponsor,'#'+cfg['close_id'])
    else:
        try:
            js_click(sponsor,'#'+cfg['close_id'])
            print(cfg['close_id'],'JS click 兜底已发',flush=True)
        except Exception as e:
            print(cfg['close_id'],'JS click 失败:',type(e).__name__,flush=True)
    time.sleep(3)
    if seen:print('赞助页 XHR/POST:',json.dumps(seen[:12],ensure_ascii=False),flush=True)
    if resp_info:print('赞助页响应码:',json.dumps(resp_info[:10],ensure_ascii=False),flush=True)
    if console:print('赞助页 console:',json.dumps(console[:8],ensure_ascii=False),flush=True)
    # 6) 完整 dump 赞助页 inline JS（离线分析 closeInter/event 的真实逻辑）
    dump_js=(_SPONSOR_JS_DUMP.replace('__HOST_RE__',re.escape(cfg['sponsor_host']))
        .replace('__DUMP_KW__',cfg['dump_kw']))
    try:
        js=sponsor.evaluate(dump_js)
        print('SPONSOR_JS_DUMP_BEGIN',flush=True)
        for chunk in [js[i:i+3800] for i in range(0,min(len(js),38000),3800)]:
            print(chunk,flush=True)
        print('SPONSOR_JS_DUMP_END',flush=True)
    except Exception as e:
        print('JS dump 失败:',type(e).__name__,flush=True)
    # 关闭按钮后：本页跳回站点，或新标签直接关闭 —— 两者都算流程走完
    try:
        sponsor.wait_for_url(cfg['return_glob'],timeout=45000)
    except Exception:
        print('Sponsored page did not navigate back (likely closed); continuing on manage page.',flush=True)


def renew_by_sponsor(page,*,enter,read_expiry,navigate,config,attempts=2,on_fail_dump=None):
    """③+⑥ 通用续期与验证：navigate→读到期→enter 入口→sponsored_pass→navigate→再读。
    到期时间必须前进才算续期生效，否则抛 RuntimeError。返回 (before, after)。
    enter(page)=点续期入口；read_expiry(page)→aware datetime；navigate(page)=回 manage 页。"""
    navigate(page)
    before=read_expiry(page)
    print('Expiry before (UTC):',before.isoformat(),flush=True)
    for attempt in range(1,attempts+1):
        try:
            enter(page)
            page.wait_for_load_state('domcontentloaded',timeout=45000)
            sponsored_pass(page,attempt,config)
            break
        except Exception as e:
            if attempt==attempts:
                raise
            print(f'Sponsored pass {attempt} failed ({type(e).__name__}); reload and retry…',flush=True)
            if on_fail_dump:on_fail_dump(page,f'pass{attempt}_fail_{type(e).__name__}')
            navigate(page)
    navigate(page)
    after=read_expiry(page)
    print('Expiry after (UTC):',after.isoformat(),flush=True)
    if after<=before:
        if on_fail_dump:on_fail_dump(page,'no_expiry_change')
        raise RuntimeError('Expiry did not advance; renewal unverified')
    print('Verified expiry advanced by',int((after-before).total_seconds()),'seconds.',flush=True)
    return before,after
