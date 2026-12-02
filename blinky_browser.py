#!/usr/bin/env python3
"""Baltic Host 真浏览器会话：过 M.E.O.W 盾后用页面内 fetch 打原有 API。

2026-11-30 实测：站点对直连和波兰住宅出口的纯 HTTP 一律 403（M.E.O.W
JS 盾："Psst! I see you hiding~"）；盾的放行凭证绑定浏览器自身的网络
栈（同 Cloudflare clearance 的思路，python-requests 带上 cookie 仍 403）。
参照 mcworldhost_cf.py 的成熟做法：
  - headed Chromium + Xvfb（headless 会被盾盯上、循环挑战）；
  - 所有站点交互都在页面里 page.evaluate(fetch(...))，绝不走 requests。
本模块提供 requests 兼容的极简 shim（.get/.post/.status_code/.text/.json()），
blinky_renew.py 的续期/电源/核验逻辑原样复用，一行不改。
"""
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request

BASE = "https://blinky.baltichost.online"


def _log(msg):
    print(msg, flush=True)


def _ensure_display() -> None:
    """CI 里没有 X 就起一块虚拟屏；headed Chromium 是过盾的关键。"""
    import os

    if os.environ.get("DISPLAY"):
        return
    try:
        subprocess.Popen(
            ["Xvfb", ":99", "-screen", "0", "1366x900x24", "-nolisten", "tcp"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        raise RuntimeError("DISPLAY is not set and Xvfb is not installed (apt-get install xvfb).")
    os.environ["DISPLAY"] = ":99"
    time.sleep(2)


def _try_click_turnstile(page) -> None:
    """盾里若嵌了 Turnstile 复选框，尽力点一下（没有也无害）。"""
    try:
        for frame in page.frames:
            if "challenge" in (frame.url or "") or "turnstile" in (frame.url or ""):
                box = frame.locator("input[type='checkbox'], label")
                if box.count() > 0:
                    box.first.click(timeout=3000)
                    return
    except Exception:
        pass


def _wait_login_form(page, wait_seconds: int) -> bool:
    """等到真正的登录表单渲染（盾页也可能有标题，用 password 输入框判定）。"""
    deadline = time.time() + wait_seconds
    reloaded = False
    last_click = 0.0
    while time.time() < deadline:
        try:
            title = page.title()
        except Exception:
            title = ""
        low = title.lower()
        if any(k in low for k in ("just a moment", "challenge", "meow", "checking")) and time.time() - last_click > 6:
            last_click = time.time()
            _try_click_turnstile(page)
        if not any(k in low for k in ("just a moment", "checking", "challenge")):
            try:
                page.wait_for_selector("input[type='password']", timeout=5000)
                return True
            except Exception:
                pass
        if not reloaded and time.time() > deadline - wait_seconds / 2:
            reloaded = True
            try:
                page.reload(wait_until="domcontentloaded")
            except Exception:
                pass
        time.sleep(3)
    return False


def open_browser(proxy=None, wait_seconds: int = 150):
    """启动 headed Chromium 并等到登录表单出现；返回 (pw, browser, page)。"""
    from playwright.sync_api import sync_playwright

    _ensure_display()
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(headless=False, args=["--no-sandbox"])
    except Exception:
        pw.stop()
        raise
    ctx_kwargs = {"locale": "en-US", "viewport": {"width": 1366, "height": 900}}
    if proxy:
        ctx_kwargs["proxy"] = {"server": proxy}
        _log(f"浏览器出口代理: {proxy}")
    context = browser.new_context(**ctx_kwargs)
    page = context.new_page()
    try:
        page.goto(f"{BASE}/auth/login/", wait_until="domcontentloaded", timeout=60000)
    except Exception:
        pass
    if not _wait_login_form(page, wait_seconds):
        try:
            last = page.title()
        except Exception:
            last = ""
        browser.close()
        pw.stop()
        raise RuntimeError(f"M.E.O.W 盾未放行（last title={last!r}）")
    return pw, browser, page


def sign_in(page, user: str, password: str, timeout: int = 90000) -> None:
    """填表提交登录（RSA 加密由页面自己的 JS 完成）。

    提交前等 JS 水合（networkidle+5s，v2 里过早提交被应用层 403 的嫌疑之一）。
    成功判据（任一即可）：URL 离开 /auth/login；或 /auth/validator 返回 200
    且面板接口可达（SPA 不跳 URL 的情况）。失败时把 validator 状态码打进
    日志——盾拦 POST(403) 和凭据错误(400/401) 要能区分开。
    """
    if "/auth/login" not in page.url:
        return  # 已经是登录态
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    time.sleep(5)
    try:
        form = page.locator("form").first
        form.locator("input[name*='user' i], input[type='text'], input:not([type='hidden']):not([type='password'])").first.fill(user, timeout=8000)
        form.locator("input[type='password']").first.fill(password, timeout=8000)
    except Exception:
        field = page.locator("input[name*='user' i], input[type='text'], input:not([type='hidden']):not([type='password'])").first
        field.fill(user, timeout=8000)
        page.locator("input[type='password']").first.fill(password, timeout=8000)
    seen = {}

    def _on_response(r):
        try:
            if "/auth/validator" in (r.url or ""):
                seen["status"] = r.status
        except Exception:
            pass

    page.on("response", _on_response)
    btn = page.locator("button[type='submit'], input[type='submit'], form button").first
    btn.click(timeout=10000)
    deadline = time.time() + timeout / 1000
    while time.time() < deadline:
        time.sleep(3)
        try:
            if "/auth/login" not in page.url:
                _log(f"✅ 登录跳转 → {page.url}")
                return
        except Exception:
            pass
        st = seen.get("status")
        if st is not None:
            if st == 200:
                try:
                    ok = page.evaluate(
                        "async()=>(await fetch('/api/dashboard-data?all=true',"
                        "{credentials:'include'})).status")
                    if ok == 200:
                        _log("✅ validator 200 + dashboard-data 200（SPA 未跳 URL），登录成功")
                        return
                except Exception:
                    pass
            elif st >= 400:
                why = "盾拦截了登录 POST" if st == 403 else "凭据或参数被拒"
                raise RuntimeError(f"/auth/validator HTTP {st}：{why}")
    try:
        body = page.locator("body").inner_text(timeout=5000)
        _log("登录失败时页面文本片段: " + " | ".join(body[:300].split()))
    except Exception:
        pass
    raise RuntimeError(f"登录 90s 未成功（validator={seen.get('status')}，url={page.url}）")


def sign_in_discord(page, discord_token: str, timeout: int = 90000) -> None:
    """Discord OAuth 登录（面板主打的就是 Continue with Discord）。

    流程：浏览器真导航 /auth/discord/login（过盾，面板把 state 存进
    SameSite=Strict 的 session），拦下 302 Location 里的 Discord 授权 URL；
    出发去 discord.com 前把 blinky cookie 的 SameSite 放宽为 Lax（只改自己
    浏览器的 cookie jar），否则从 discord.com 发起的回调导航不带 session，
    state 必校验失败；再用用户的 Discord token 调授权 API 换 code，打开回调
    完成登录。密码登录（应用层 "Login failed"）被绕开。
    """
    if "/auth/login" not in page.url and "/auth/discord" not in page.url:
        return  # 已经是登录态
    seen = {}

    def _on_response(r):
        try:
            if "/auth/discord/login" in (r.url or ""):
                seen["target"] = r.headers.get("location")
                seen["status"] = r.status
        except Exception:
            pass

    page.on("response", _on_response)
    deadline = time.time() + 120
    attempts = 0
    while time.time() < deadline and attempts < 10:
        attempts += 1
        try:
            page.goto(f"{BASE}/auth/discord/login", wait_until="domcontentloaded",
                      timeout=60000, referer=f"{BASE}/auth/login/")
        except Exception:
            pass
        if seen.get("status") == 302 and "discord.com" in (seen.get("target") or ""):
            break
        # 403：可能是盾的挑战页（要求 JS/Turnstile 后重试），或限流冷却
        try:
            body = page.locator("body").inner_text(timeout=5000)
            _log(f"⚠️ /auth/discord/login 第 {attempts} 次 HTTP {seen.get('status')}，页面: "
                 + " | ".join(body[:120].split()))
        except Exception:
            _log(f"⚠️ /auth/discord/login 第 {attempts} 次 HTTP {seen.get('status')}")
        _try_click_turnstile(page)
        time.sleep(5)
    target = seen.get("target") or ""
    if seen.get("status") != 302 or "discord.com" not in target or "state=" not in target:
        raise RuntimeError(
            f"面板 Discord 登录路由异常（HTTP {seen.get('status')}，"
            f"location={target[:90]}，尝试 {attempts} 次）")
    try:
        cookies = page.context.cookies([BASE])
        strict = sum(1 for c in cookies if c.get("sameSite") == "Strict")
        fixed = [dict(c, sameSite="Lax") if c.get("sameSite") == "Strict" else c
                 for c in cookies]
        page.context.add_cookies(fixed)
        _log(f"已放宽 {strict} 个 SameSite=Strict cookie → Lax（回调导航可带 session）")
    except Exception as exc:
        _log(f"⚠️ cookie SameSite 放宽失败: {type(exc).__name__}（state 校验可能失败）")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(target).query)
    client_id = q["client_id"][0]
    redirect_uri = q["redirect_uri"][0]
    scope = q["scope"][0]
    state = q["state"][0]
    _log(f"Discord OAuth: client_id={client_id} scope={scope} state={state[:10]}...")
    api_url = ("https://discord.com/api/v9/oauth2/authorize"
               f"?client_id={client_id}&response_type=code"
               f"&redirect_uri={urllib.parse.quote(redirect_uri, safe='')}"
               f"&scope={urllib.parse.quote(scope, safe='')}"
               f"&state={urllib.parse.quote(state, safe='')}")
    auth = page.context.request.post(
        api_url, data=json.dumps({"authorize": True, "permissions": "0"}),
        headers={"Authorization": discord_token,
                 "Content-Type": "application/json",
                 "Accept": "application/json",
                 # discord.com 在 Cloudflare 后面：python/默认 UA 直接 1010 拒掉
                 "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"},
        timeout=30000)
    if auth.status != 200:
        raise RuntimeError(f"Discord 授权 API HTTP {auth.status}: {auth.text()[:150]}")
    location = (auth.json() or {}).get("location")
    if not location:
        raise RuntimeError(f"Discord 授权未返回 location: {auth.text()[:150]}")
    _log("Discord 授权成功，打开面板回调（浏览器全程未离开 blinky 域）")
    cb_status = {}

    def _on_cb(r):
        try:
            if "/auth/discord/callback" in (r.url or ""):
                cb_status.setdefault("status", r.status)
        except Exception:
            pass

    page.on("response", _on_cb)
    try:
        page.goto(location, wait_until="domcontentloaded", timeout=60000)
    except Exception:
        pass
    deadline = time.time() + timeout / 1000
    while time.time() < deadline:
        time.sleep(3)
        url = page.url or ""
        if "/auth/login" not in url and "/auth/discord" not in url:
            _log(f"✅ Discord OAuth 登录跳转 → {url}")
            return
        if "/auth/login" in url:
            try:
                body = page.locator("body").inner_text(timeout=5000)
                _log("回调后仍在登录页，文本片段: " + " | ".join(body[:200].split()))
            except Exception:
                pass
            break
    try:
        text = " | ".join(page.locator("body").inner_text(timeout=5000)[:200].split())
    except Exception:
        text = ""
    raise RuntimeError(
        f"Discord OAuth 登录未完成（callback HTTP {cb_status.get('status')}，"
        f"页面文本: {text[:150]!r}），url={page.url}")


class _ShimResponse:
    """requests.Response 的最小影子：status_code / text / json()。"""

    def __init__(self, status_code: int, text: str):
        self.status_code = status_code
        self.text = text

    def json(self):
        return json.loads(self.text)


class BrowserSession:
    """requests.Session 的页面内 fetch 影子；blinky_renew.py 无感使用。"""

    def __init__(self, page):
        self.page = page

    def _fetch(self, url, method, body, headers, timeout):
        status, text = self.page.evaluate(
            """async ([u, method, body, hdrs]) => {
              const r = await fetch(u, {method, headers: hdrs || {},
                                        body, credentials: 'include'});
              return [r.status, await r.text()];
            }""",
            [url, method, body, headers or {}],
        )
        return _ShimResponse(status, text)

    @staticmethod
    def _merge(extra):
        # UA 由浏览器自己带；只补调用方语义头（CSRF、X-Requested-With…）
        return dict(extra or {})

    def get(self, url, timeout=30, headers=None, allow_redirects=True, **_):
        return self._fetch(url, "GET", None, self._merge(headers), timeout)

    def post(self, url, data=None, json=None, headers=None, timeout=60,
             allow_redirects=False, **_):
        body = None
        merged = self._merge(headers)
        if json is not None:
            body = json_dumps(json)
            merged.setdefault("Content-Type", "application/json")
        elif data is not None:
            body = urllib.parse.urlencode(data)
            merged.setdefault("Content-Type", "application/x-www-form-urlencoded")
        return self._fetch(url, "POST", body, merged, timeout)


def json_dumps(obj):
    return json.dumps(obj)


def new_session(user: str, password: str, egress: str = "xray"):
    """完整浏览器会话：过盾 → 登录 → requests 兼容 shim。

    egress='xray'：家宽出口（默认；站点对数据中心 IP 的 HTTP 一直 403）。
    egress='direct'：不挂代理直连——2026-12-01 v2 实测家宽出口的登录 POST
    被应用层 403（"Login failed"），换出口是最后的自试手段。
    返回 (session, close)；close() 幂等，收尾时调用。
    """
    import blinky_probe as bp

    proxy = None
    if egress == "xray":
        try:
            if bp.start_xray():
                proxy = "socks5://127.0.0.1:40000"
        except Exception as exc:
            _log(f"⚠️ xray 启动失败（{type(exc).__name__}），浏览器直连尝试")
    pw, browser, page = open_browser(proxy)
    state = {"done": False}

    def close():
        if state["done"]:
            return
        state["done"] = True
        try:
            browser.close()
            pw.stop()
        except Exception:
            pass

    try:
        discord_token = (os.environ.get("BLINKY_DISCORD_TOKEN") or "").strip()
        if discord_token:
            try:
                sign_in_discord(page, discord_token)
            except Exception as exc:
                _log(f"⚠️ Discord OAuth 登录失败: {type(exc).__name__}: {str(exc)[:160]}")
                if "/auth/login" not in (page.url or ""):
                    try:
                        page.goto(f"{BASE}/auth/login/", wait_until="domcontentloaded", timeout=60000)
                    except Exception:
                        pass
                _log("回退用户名/密码登录")
                sign_in(page, user, password)
        else:
            sign_in(page, user, password)
        _log(f"✅ 浏览器登录成功，当前页面 {page.url}")
        probe = BrowserSession(page)
        # 真实登录态核验：面板数据接口 200 才算数
        r = probe.get(f"{BASE}/api/dashboard-data?all=true", timeout=30)
        if r.status_code != 200:
            raise RuntimeError(f"登录后 dashboard-data HTTP {r.status_code}（盾仍拦 API？）")
        _log("✅ dashboard-data 200，盾对页面内 fetch 已放行")
        return BrowserSession(page), close
    except Exception:
        close()
        raise
