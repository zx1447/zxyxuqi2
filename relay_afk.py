#!/usr/bin/env python3
"""Open the real RelayHosting AFK page and verify the actual balance change."""
import os, re, sys, time
from urllib.parse import urlparse
import requests
from playwright.sync_api import TimeoutError as PlaywrightTimeout, Error as PlaywrightError
from camoufox.sync_api import Camoufox

DASH = 'https://dashboard.relayhosting.xyz'
DISCORD = 'https://discord.com/api/v10'
EXPECTED_USER = 'ajkvip'
CLIENT_ID = '1574885277577642034'
OAUTH = {'client_id': CLIENT_ID, 'redirect_uri': DASH + '/callback', 'response_type': 'code', 'scope': 'identify email guilds.join guilds'}


def parse_coins(text):
    m = re.search(r'\bCoins\s*:\s*([0-9]+)\b', text, re.I)
    if not m:
        raise RuntimeError('Coin balance missing from account menu')
    return int(m.group(1))


def callback_ok(location):
    p = urlparse(location)
    return p.scheme == 'https' and p.netloc == 'dashboard.relayhosting.xyz' and p.path == '/callback' and bool(p.query)


def oauth_login(token):
    headers = {'Authorization': token, 'Accept': 'application/json'}
    r = requests.get(DISCORD + '/users/@me', headers=headers, timeout=25, allow_redirects=False)
    if r.status_code != 200:
        raise RuntimeError(f'Discord identity HTTP {r.status_code}')
    if r.json().get('username', '').lower() != EXPECTED_USER:
        raise RuntimeError('Discord identity mismatch; refusing to authorize')
    r = requests.post(DISCORD + '/oauth2/authorize', params=OAUTH, headers=headers,
                      json={'authorize': True, 'permissions': '0'}, timeout=25, allow_redirects=False)
    if r.status_code != 200:
        raise RuntimeError(f'Discord authorization HTTP {r.status_code}')
    location = r.json().get('location', '')
    if not callback_ok(location):
        raise RuntimeError('Unexpected OAuth callback; stopping')
    return location


def retry_call(fn, tries=3, wait_s=5):
    """SPA 重渲染常让读取抛瞬时 playwright Error（context destroyed）；
    浏览器已关闭类错误不重试。"""
    for i in range(tries):
        try:
            return fn()
        except PlaywrightTimeout:
            raise
        except Exception as e:  # noqa: BLE001
            if i + 1 >= tries or 'closed' in str(e).lower():
                raise
            print(f'  浏览器瞬时错误 {type(e).__name__}，重试 {i + 2}/{tries}', flush=True)
            time.sleep(wait_s)


def require_afk(page):
    u = urlparse(page.url)
    if u.scheme != 'https' or u.netloc != 'dashboard.relayhosting.xyz' or u.path != '/afk':
        raise RuntimeError('Not on authenticated RelayHosting AFK page')
    text = retry_call(lambda: page.locator('body').inner_text(timeout=12000))
    if 'Verification required' in text or 'Verification failed' in text:
        raise RuntimeError('RelayHosting security verification required')
    if 'AFK Page' not in text or 'Websocket status: Connected!' not in text:
        match = re.search(r'Websocket status\s*:\s*([A-Za-z !-]{1,32})', text, re.I)
        status = match.group(1).strip() if match else 'not shown'
        flags = [word for word in ('cloudflare', 'verify', 'verification', 'captcha', 'forbidden', 'blocked', 'error', 'advert', 'adblock', 'rate limit', 'not eligible', 'unavailable') if word in text.lower()]
        raise RuntimeError(f'AFK WebSocket not connected (heading={"AFK Page" in text}, status={status}, flags={flags})')
    return text


def balance(page):
    item = page.get_by_text(EXPECTED_USER, exact=True).first
    item.wait_for(state='visible', timeout=15000)
    item.click(timeout=10000)
    try:
        retry_call(lambda: page.wait_for_function("() => /Coins\\s*:\\s*\\d+/.test(document.body.innerText)", timeout=15000))
        return parse_coins(retry_call(lambda: page.locator('body').inner_text()))
    finally:
        # 关菜单失败不能丢掉已读到的余额（12-22 实证：humanize 下页面重渲染
        # 会让第二次点击抛 playwright Error，吞掉成功的返回值）
        try:
            item.click(timeout=5000)
        except Exception:  # noqa: BLE001 — 菜单可能已自动收起
            pass


def afk_fingerprint(page):
    """403 时只记录风控指纹（标题+关键词），不打印页面正文（可能含会话信息）。"""
    try:
        title = page.title(timeout=8000)[:80]
    except Exception:  # noqa: BLE001
        title = '(no title)'
    try:
        body = page.locator('body').inner_text(timeout=8000)[:400].lower()
    except Exception:  # noqa: BLE001
        body = ''
    flags = [word for word in ('cloudflare', 'turnstile', 'captcha', 'verify', 'access denied',
                               'forbidden', 'vpn', 'proxy', 'datacenter', 'rate limit', 'blocked')
             if word in body or word in title.lower()]
    return title, flags


def cf_challenge(page):
    """当前页是否为 Cloudflare 挑战页（区别于真实 AFK 页和站点自己的 verification 页）。"""
    try:
        body = page.locator('body').inner_text(timeout=8000)[:600].lower()
    except Exception:  # noqa: BLE001
        body = ''
    if 'verification required' in body or 'verification failed' in body:
        return False  # 站点自己的校验页，交给 require_afk 报错
    if 'afk page' in body or 'websocket status' in body:
        return False  # 真实 AFK 页已加载
    if 'just a moment' in body or 'cloudflare' in body or 'turnstile' in body or 'verify you are human' in body:
        return True
    try:
        title = (page.title(timeout=5000) or '').lower()
    except Exception:  # noqa: BLE001
        title = ''
    return 'just a moment' in title or 'attention required' in title


def open_afk(page, attempts=3, wait_s=25, challenge_wait_s=90):
    """进入 /afk：UI 导航优先（直跳更容易被风控 403），403 带指纹重试。

    2026-12-22 实证：/afk 直跳首请求硬 403（无挑战页，边缘 ACL），等 25s
    重试即返回 200——但那是 Cloudflare 挑战页；有头模式下托管挑战常在
    数十秒内放行，所以 200 后还要轮询等挑战结束，再如实放弃。
    返回最后一次 HTTP 状态（SPA 内部路由时为 200）。
    """
    last_status = None
    for attempt in range(attempts):
        if attempt:
            print(f'等待 {wait_s}s 后重试 ({attempt + 1}/{attempts})…', flush=True)
            page.wait_for_timeout(wait_s * 1000)
        if urlparse(page.url).path != '/afk':
            try:
                link = page.get_by_role('link', name=re.compile(r'\bafk\b', re.I)).first
                link.wait_for(state='visible', timeout=8000)
                link.click(timeout=8000)
                page.wait_for_load_state('domcontentloaded', timeout=20000)
            except Exception:  # noqa: BLE001 — 没有 AFK 链接或点击失败，回退直跳
                pass
        if urlparse(page.url).path != '/afk':
            response = page.goto(DASH + '/afk', wait_until='domcontentloaded', timeout=45000)
            last_status = response.status if response else None
        else:
            last_status = 200  # SPA 内部路由进入，无独立 HTTP 响应
        print('AFK page HTTP:', last_status, flush=True)
        if last_status == 403:
            title, flags = afk_fingerprint(page)
            print('403 fingerprint: title=', title, '; flags=', flags, flush=True)
            continue
        deadline = time.monotonic() + challenge_wait_s
        cleared = False
        while time.monotonic() < deadline:
            if not cf_challenge(page):
                cleared = True
                break
            page.wait_for_timeout(10000)
        if cleared:
            return last_status
        title, flags = afk_fingerprint(page)
        print('Cloudflare challenge not cleared within', challenge_wait_s, 's: title=', title, '; flags=', flags, flush=True)
    return last_status


def run(mode):
    token = os.environ.get('RELAY_DISCORD_TOKEN', '')
    if not token:
        raise RuntimeError('RELAY_DISCORD_TOKEN missing')
    location = oauth_login(token)
    print('Discord identity: ajkvip; authorized RelayHosting.', flush=True)
    # camoufox 反指纹 + 家宽代理：12-22 实证数据中心 IP 下 /afk 首请求硬 403，
    # 重试拿到的 200 也是 CF 挑战页（90s 不放行）；ramnaym 同款组合已实证过 CF/Turnstile。
    proxy_str = os.environ.get('HOME_PROXY', '').strip()
    proxy = {'server': proxy_str} if proxy_str else None
    if not proxy_str:
        print('HOME_PROXY 未设置，直连模式（大概率仍被 CF 拦）', flush=True)
    with Camoufox(headless=True, humanize=True, proxy=proxy, geoip=bool(proxy)) as browser:
        context = browser.new_context(viewport={'width': 1366, 'height': 900}, locale='en-US')
        page = context.new_page()
        try:
            response = page.goto(location, wait_until='domcontentloaded', timeout=45000)
            print('OAuth callback HTTP:', response.status if response else 'no response', flush=True)
            page.wait_for_timeout(10000)
            print('Callback landing host/path:', urlparse(page.url).hostname, urlparse(page.url).path, flush=True)
            title = page.title().lower()
            if 'just a moment' in title or 'attention required' in title:
                raise RuntimeError('Cloudflare challenge on dashboard callback')
            # The callback runs JavaScript to establish the actual panel session.
            page.wait_for_url(re.compile(r'^https://dashboard\.relayhosting\.xyz/(?:dashboard|afk)(?:[/?#]|$)'), timeout=45000)
            afk_status = open_afk(page)
            if afk_status == 403:
                raise RuntimeError('AFK page returned HTTP 403 after UI-navigation retries; site security verification blocked this runner')
            try:
                page.wait_for_function("() => /Websocket status: Connected!|Verification required|Verification failed/i.test(document.body.innerText)", timeout=30000)
            except PlaywrightTimeout:
                pass
            require_afk(page)
            before = balance(page)
            print('Balance before:', before, '; websocket connected', flush=True)
            if mode in ('smoke', 'chain-test'):
                deadline = time.monotonic() + 85
            elif mode == 'continuous':
                job_deadline = int(os.environ.get('RELAY_DEADLINE_EPOCH', '0'))
                remaining = job_deadline - time.time()
                if remaining < 90:
                    raise RuntimeError('Not enough job time remains to verify rewards')
                deadline = time.monotonic() + remaining
            else:
                raise RuntimeError('Unknown mode')
            print('AFK running until the job deadline, with verification reserve.', flush=True)
            next_report = time.monotonic() + 600
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                page.wait_for_timeout(min(30000, int(left * 1000)))
                require_afk(page)
                if time.monotonic() >= next_report:
                    print('AFK page and WebSocket still connected.', flush=True)
                    next_report = time.monotonic() + 600
            # The displayed menu is initially populated once; reload to fetch real current balance.
            try:
                page.reload(wait_until='domcontentloaded', timeout=45000)
            except PlaywrightError:
                # 12-22 camoufox 实证：AFK 页有活动 WebSocket 时 Firefox reload
                # 会 NS_BINDING_ABORTED；直接 goto 等价地址兜底。
                page.goto(DASH + '/afk', wait_until='domcontentloaded', timeout=45000)
            page.wait_for_timeout(6000)
            require_afk(page)
            after = balance(page)
            print('Balance after:', after, '; change:', after - before, flush=True)
            if after <= before:
                raise RuntimeError('No increase confirmed; AFK reward not verified')
            print('Verified real coin increase.', flush=True)
        finally:
            context.close()


def main():
    mode = os.environ.get('RELAY_MODE', 'continuous')
    try:
        run(mode)
    except (Exception, KeyboardInterrupt) as e:
        # OAuth codes live in callback URLs; strip query strings before printing.
        if isinstance(e, RuntimeError):
            safe = str(e)
        elif isinstance(e, PlaywrightError):
            safe = re.sub(r'https?://\S+', lambda m: m.group(0).split('?')[0], str(e))[:200]
        else:
            safe = type(e).__name__
        print('FAILED:', safe, flush=True)
        sys.exit(1)

if __name__ == '__main__':
    main()
