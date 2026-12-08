#!/usr/bin/env python3
"""BalkanPro (balkanpro.rs) Discord Free 服务保活。

机制（2026-12 实测）：
  - 服务到期前 24h 内才允许续期：POST /services/{id}/renew
  - 太早 → 422 {"error_code":"free_renew_too_early","unlock_at":...} → 今天不用续，正常跳过
  - 窗口内 → success，到期时间 +4 天（产品页明示"每 4 天免费续一次"）
  - 全站 Cloudflare 盾（curl 过不去），所以用真浏览器跑

登录策略（2026-12-08 起）：用户要求不走账号密码，优先 Discord OAuth：
  /login 点 "Continue with Discord" → discord.com 授权页 → 若 Discord 未登录，
  用 token 注入 localStorage（经典 token-login）登录 Discord → 回到授权页点 Authorize →
  回调 balkanpro.rs 完成会话。Discord 流程失败时回退邮箱密码登录。

代理策略：WARP 注册成功（WARP_OK=1）才走 socks5://127.0.0.1:40001；
否则直连（CF 挑战更硬，但比注册失败直接退出强）。
"""
import json
import os
import sys
import time

from camoufox.sync_api import Camoufox

BASE = "https://balkanpro.rs"
SERVICE_ID = os.environ.get("BALKANPRO_SERVICE_ID", "37")
MANAGE_URL = f"{BASE}/service/{SERVICE_ID}/manage"
EMAIL = os.environ.get("BALKANPRO_EMAIL", "")
PASSWORD = os.environ.get("BALKANPRO_PASSWORD", "")
DISCORD_TOKEN = os.environ.get("BALKANPRO_DISCORD_TOKEN", "")
USE_PROXY = os.environ.get("WARP_OK", "") == "1"


def log(*a):
    print(*a, flush=True)


def shot(page, name):
    try:
        page.screenshot(path=f"/tmp/{name}.png", full_page=False)
        log(f"截图: /tmp/{name}.png")
    except Exception as e:
        log("截图失败:", e)


def solve_cf(page, max_sec=240):
    """等 CF interstitial 过去；复选框内联在主文档，直接点；卡住超 75s 重载一次。"""
    deadline = time.time() + max_sec
    clicked = 0
    last_reload = 0
    while time.time() < deadline:
        try:
            title = page.title()
        except Exception:
            title = ""
        if title and "just a moment" not in title.lower():
            return True
        try:
            cb = page.locator('input[type="checkbox"], [role="checkbox"]').first
            if cb.count():
                cb.click(timeout=5000)
                clicked += 1
                log(f"已点 CF 复选框（第 {clicked} 次）")
        except Exception as e:
            if clicked == 0 and int(time.time()) % 30 == 0:
                log("CF 等待中，点击异常:", str(e)[:90])
        if time.time() - last_reload > 75 and clicked == 0:
            log("75s 未点击到复选框，重载页面再试…")
            try:
                page.reload(wait_until="domcontentloaded", timeout=45000)
            except Exception as e:
                log("重载失败:", str(e)[:80])
            last_reload = time.time()
        time.sleep(5)
    try:
        return "just a moment" not in page.title().lower()
    except Exception:
        return False


def discord_login(page):
    """走 Discord OAuth。成功返回 True。"""
    if not DISCORD_TOKEN:
        log("未配置 BALKANPRO_DISCORD_TOKEN，跳过 Discord 登录")
        return False
    try:
        link = page.locator('a[href*="discord.com/oauth2"], a[href*="/auth/discord"], '
                            'a:has-text("Discord"), button:has-text("Discord")').first
        if not link.count():
            log("登录页没有 Discord 入口")
            return False
        link.click(timeout=10000)
        log("已点 Discord 登录入口，等待跳转…")
        page.wait_for_url(lambda u: "discord.com" in u or "/api/auth/callback" in u
                          or ("/login" not in u and "balkanpro.rs" in u), timeout=45000)
        time.sleep(4)
        cur = page.url
        log("Discord 流程当前页面:", cur[:120])

        # 已回调回 balkanpro（此前已授权过 → 免点 Authorize）
        if "discord.com" not in cur:
            return "/login" not in cur

        # discord.com 授权页：先确保 Discord 已登录
        if "/login" in cur or "/oauth2/authorize" in cur:
            body = ""
            try:
                body = page.evaluate("()=>document.body.innerText")
            except Exception:
                pass
            if "Log In" in body or "Login" in body and "Authorize" not in body:
                log("Discord 未登录 → token 注入 localStorage…")
                page.evaluate(
                    """(t)=>{const f=document.createElement('iframe');
                        document.body.appendChild(f);
                        f.contentWindow.localStorage.setItem('token', JSON.stringify(t));}""",
                    DISCORD_TOKEN)
                time.sleep(2)
                auth_url = cur if "/oauth2/authorize" in cur else None
                page.goto("https://discord.com/app", wait_until="domcontentloaded", timeout=60000)
                time.sleep(8)
                if auth_url:
                    page.goto(auth_url, wait_until="domcontentloaded", timeout=60000)
                    time.sleep(5)
                log("注入后当前页面:", page.url[:120])

        # 点授权按钮（Authorize / Continue）
        for text in ("Authori", "Continue"):
            try:
                btn = page.locator(f'button:has-text("{text}")').first
                if btn.count() and btn.is_visible():
                    btn.click(timeout=8000)
                    log(f"已点授权按钮（{text}）")
                    break
            except Exception:
                continue
        # 等回调回 balkanpro
        try:
            page.wait_for_url(lambda u: "balkanpro.rs" in u and "discord.com" not in u,
                              timeout=45000)
        except Exception:
            pass
        time.sleep(5)
        cur = page.url
        log("回调后页面:", cur[:120])
        return "balkanpro.rs" in cur and "/login" not in cur
    except Exception as e:
        log("Discord 登录异常:", str(e)[:140])
        shot(page, "bp_discord_fail")
        return False


def login_if_needed(page):
    if "/login" not in page.url:
        return True
    if discord_login(page):
        log("Discord OAuth 登录成功")
        return True
    if not (EMAIL and PASSWORD):
        log("::error::Discord 登录失败且未配置邮箱密码回退")
        return False
    log("Discord 失败，回退邮箱密码登录…")
    page.fill('input[type="email"]', EMAIL)
    page.fill('input[type="password"]', PASSWORD)
    page.click('button:has-text("Sign In")')
    try:
        page.wait_for_url(lambda u: "/login" not in u, timeout=30000)
        return True
    except Exception:
        shot(page, "bp_login_fail")
        return False


def main():
    proxy = {"server": "socks5://127.0.0.1:40001"} if USE_PROXY else None
    log("代理模式:", "WARP socks5" if USE_PROXY else "直连（WARP 不可用）")
    with Camoufox(headless=True, humanize=True, proxy=proxy) as browser:
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US")
        page = ctx.new_page()
        log("打开", MANAGE_URL)
        page.goto(MANAGE_URL, wait_until="domcontentloaded", timeout=60000)
        if not solve_cf(page):
            shot(page, "bp_cf_stuck")
            log("::error::Cloudflare 挑战未通过（240s）")
            return 1
        log("CF 已过，当前:", page.url)
        if not login_if_needed(page):
            log("::error::登录失败")
            return 1
        if "/service/" not in page.url:
            page.goto(MANAGE_URL, wait_until="domcontentloaded")
            solve_cf(page, 30)

        # 续期前到期时间
        expiry_before = page.evaluate(
            "()=>document.documentElement.innerHTML.match(/expires_at\\\\?\":\\\\?\"([^\"\\\\]+)/)?.[1]||null")
        log("续期前 expires_at:", expiry_before)

        # 页面上下文发 renew（带 CSRF）
        res = page.evaluate(
            """async (sid)=>{
                const csrf=document.querySelector('meta[name="csrf-token"]')?.content||'';
                const r=await fetch(`/services/${sid}/renew`,{method:'POST',credentials:'include',
                    headers:{'Content-Type':'application/json','X-CSRF-TOKEN':csrf,
                             'X-Requested-With':'XMLHttpRequest',Accept:'application/json'}});
                let b=await r.text();
                return {status:r.status, body:b.slice(0,600)};
            }""", SERVICE_ID)
        log("renew 响应:", json.dumps(res, ensure_ascii=False)[:400])

        status = res["status"]
        body = res["body"]
        if status == 422 and "free_renew_too_early" in body:
            unlock = ""
            try:
                unlock = json.loads(body).get("unlock_at", "")
            except Exception:
                pass
            log(f"::notice::未到续期窗口（到期前24h才可续），unlock_at={unlock} —— 今天跳过")
            return 0
        if status == 200 and '"success":true' in body.replace(" ", ""):
            time.sleep(3)
            page.reload(wait_until="domcontentloaded")
            solve_cf(page, 20)
            expiry_after = page.evaluate(
                "()=>document.documentElement.innerHTML.match(/expires_at\\\\?\":\\\\?\"([^\"\\\\]+)/)?.[1]||null")
            log(f"::notice::续期成功！expires_at: {expiry_before} -> {expiry_after}")
            return 0
        shot(page, "bp_renew_fail")
        log("::error::renew 未按预期:", status, body[:200])
        return 1


if __name__ == "__main__":
    sys.exit(main())
