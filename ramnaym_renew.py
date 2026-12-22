#!/usr/bin/env python3
"""Use the real renewal flow for one RamNaym Cloud project.

续期机器已提取到 renewal_flow.py（通用赞助页续期方法）；本文件只剩
RamNaym 站点适配：登录、manage 页选择器、到期/状态读取、续期入口文案
和 SPONSOR_CFG。测试契约不变：parse_expiry / state_from_text /
wait_for_sponsor_page 可直接导入，on_manage / state 可 patch，
ensure_running 经模块全局在调用时解析（故留在本文件）。
"""
import os,sys
from urllib.parse import urlparse
from playwright.sync_api import TimeoutError as BrowserTimeout
import renewal_flow as flow

BASE='https://ramnaymcloud.com'
PROJECT=2214
MANAGE=f'{BASE}/manage/{PROJECT}'
SPONSOR_HOST='blitz-ly.com'
SPONSOR_PATH='/ramnaym-renew'


def parse_expiry(value):
    return flow.utc_expiry(value)


def state_from_text(s):
    return flow.panel_state(s)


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


def wait_for_sponsor_page(page,timeout=20):
    """测试与兼容入口；真实实现见 renewal_flow.wait_sponsored_page。"""
    return flow.wait_sponsored_page(page,host=SPONSOR_HOST,path=SPONSOR_PATH,timeout=timeout)


def open_renew_entry(page):
    page.get_by_role('link',name='Renew Free for 24 hours').first.click(timeout=15000)


# 站点差异全部集中在这一个 dict；通用机器见 renewal_flow.sponsored_pass。
SPONSOR_CFG={
    'sponsor_host':SPONSOR_HOST,
    'sponsor_path':SPONSOR_PATH,
    'return_glob':f'{BASE}/**',
    'countdown_id':'continueMain',
    'sponsor_btn_id':'sponsorBtn',
    'status_id':'renewStatus',
    'close_id':'closeInter',
    'container_id':'renewVerification',
    'card_sel':'.inter-card',
    'widget_var':'widgetId',
    'render_fn':'renderRenewWidget',
    'dump_kw':'closeInter|continueMain|event|sponsor|renew',
    'diag':diag_dump,
}


def renew(page):
    flow.renew_by_sponsor(page,enter=open_renew_entry,read_expiry=expiry,
        navigate=on_manage,config=SPONSOR_CFG,on_fail_dump=diag_dump)


def sponsored_pass(page,attempt):
    """兼容入口；真实实现见 renewal_flow.sponsored_pass。"""
    return flow.sponsored_pass(page,attempt,config=SPONSOR_CFG)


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
    """跑一遍完整流程。0=成功；1=有环节失败；2=浏览器/隧道异常。
    camoufox 反指纹 + 家宽代理（blitz-ly 的 Turnstile 12-09 实证：数据中心 IP +
    裸 Chromium 20+ 次坐标点击 token 永远不来，balkanpro 同款组合可过）。"""
    return flow.run_renewal_flow(proxy_str,tag=tag,login=login,
        steps=[('renewal',renew),('power',ensure_running)],
        success_msg='Verified renewal and panel running state.')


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
