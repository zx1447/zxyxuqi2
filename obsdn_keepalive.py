#!/usr/bin/env python3
"""ObsdnHost (obsdnhost.com, Paymenter 面板) 免费服务保活。

机制（2026-12 实测）：
  - 登录 = Laravel Livewire v4 组件 auth.login（协议已用 HTTP 打通验证），
    但 captcha 属性必须填真实 Cloudflare Turnstile token → 必须真浏览器登录
  - 登录后进 /services，找 Renew 入口续期（Paymenter：续期生成发票，免费套餐 0 元自动支付）
  - obsdn 无 Cloudflare 边缘盾，但登录页在旧 Chromium 上会把渲染器卡死；
    Actions 用最新版 Playwright Chromium，风险更低

本脚本防御性较强：每步截图，找不到 Renew 时把可见按钮全部打出来方便排查。
"""
import json
import os
import re
import sys
import time

from camoufox.sync_api import Camoufox
from playwright.sync_api import TimeoutError as PWTimeout

BASE = "https://obsdnhost.com"
EMAIL = os.environ.get("OBSDN_EMAIL", "")
PASSWORD = os.environ.get("OBSDN_PASSWORD", "")


def log(*a):
    print(*a, flush=True)


def shot(page, name):
    try:
        page.screenshot(path=f"/tmp/{name}.png")
        log(f"截图: /tmp/{name}.png")
    except Exception as e:
        log("截图失败:", e)


def turnstile_token_len(page):
    """Turnstile token 是否已落到隐藏 input（>0 即有 token）。"""
    try:
        return page.evaluate(
            "()=>{const i=document.querySelector('input[name=\"cf-turnstile-response\"]');"
            "return (i && i.value) ? i.value.length : 0}")
    except Exception:
        return 0


def solve_turnstile(page, max_sec=45):
    """点 Turnstile 复选框：优先坐标点击（widget 容器内左侧），frame 定位器兜底，
    最后按截图实证坐标盲点（2026-12-08：Renewal 区复选框中心 ≈(1017,678)）。"""
    deadline = time.time() + max_sec
    clicked = False
    while time.time() < deadline and not clicked:
        try:
            box = page.locator('#cf-turnstile-login, [class*="turnstile"], [data-sitekey]').first.bounding_box()
            if box and box.get("height", 0) > 20:
                x = box["x"] + 30
                y = box["y"] + box["height"] / 2
                page.mouse.click(x, y)
                clicked = True
                log(f"已坐标点击 Turnstile 复选框 @({x:.0f},{y:.0f})")
                break
        except Exception as e:
            log("坐标点击尝试异常:", str(e)[:80])
        try:
            for f in page.frames:
                if "challenges.cloudflare.com" in (f.url or "") and not clicked:
                    try:
                        cb = f.locator('[role="checkbox"], input[type="checkbox"]').first
                        if cb.count() and cb.is_visible():
                            cb.click(timeout=3000)
                            clicked = True
                            log("已点 Turnstile 复选框（frame 内）")
                            break
                    except Exception:
                        pass
        except Exception:
            pass
        time.sleep(4)
    if not clicked:
        # 容器/frame 都探测不到 → 截图坐标盲点（widget 渲染但 DOM 探测不到，balkanpro 同款）
        for x, y in ((1017, 678), (1021, 680), (1013, 676), (1017, 678)):
            page.mouse.click(x, y)
            time.sleep(5)
        log("已按截图坐标盲点 Turnstile (1017,678) 附近")
    return clicked


def _run(use_proxy):
    if not (EMAIL and PASSWORD):
        log("::error::缺少 OBSDN_EMAIL/OBSDN_PASSWORD")
        return 1
    proxy = {'server': 'socks5://127.0.0.1:40001'} if use_proxy else None
    log("代理模式:", "WARP socks5" if use_proxy else "直连")
    with Camoufox(headless=True, humanize=True, proxy=proxy) as browser:
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US")
        page = ctx.new_page()

        log("打开登录页")
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)
        solve_turnstile(page)

        # 填表提交（Livewire：触发 input 事件让 wire:model 生效）
        try:
            page.fill('input[type="email"]', EMAIL)
            page.fill('input[type="password"]', PASSWORD)
            page.keyboard.press("Tab")
            page.click('form button[type=submit]:not([disabled])', timeout=10000)
        except Exception as e:
            log("常规选择器失败，用 JS 提交:", e)
            page.evaluate("()=>{const f=document.querySelector('form[wire\\\\:submit]'); if(f) f.requestSubmit();}")
        log("已提交登录，等待进入面板…")

        def logged_in():
            """Livewire 提交后 URL 可能停在 /login 一段时间才异步跳 /dashboard，
            甚至直接原地换内容。轮询 URL + 页面特征（Hello,/My Servers）双保险。"""
            try:
                if "/login" not in page.url:
                    return True
                body = page.evaluate("()=>document.body.innerText")
            except Exception:
                return False
            return ("Hello," in body) or ("My Servers" in body) or ("Personal Details" in body)

        deadline = time.time() + 90
        retried = False
        ok = False
        while time.time() < deadline:
            if logged_in():
                ok = True
                break
            if not retried and time.time() > deadline - 50:
                log("疑似未提交成功：再解一次 Turnstile 并重提交…")
                solve_turnstile(page, 20)
                time.sleep(4)
                page.evaluate("()=>{const f=document.querySelector('form[wire\\\\:submit]'); if(f) f.requestSubmit();}")
                retried = True
            time.sleep(4)
        if not ok:
            shot(page, "ob_login_fail")
            log("::error::登录未成功（Turnstile/凭据问题），当前:", page.url)
            diag = page.evaluate("""()=>JSON.stringify({
              captchaInPage: !!document.querySelector('[name*=cf-turnstile],[data-sitekey]'),
              iframes: [...document.querySelectorAll('iframe')].map(f=>f.src.slice(0,60)),
              body: document.body.innerText.slice(0,300)})""")
            log("诊断:", diag)
            return 1
        time.sleep(3)
        log("登录成功:", page.url)

        # 直达用户指定的续期页 /services/134（用户 2026-12-08 提供）
        service_id = os.environ.get("OBSDN_SERVICE_ID", "134")
        page.goto(f"{BASE}/services/{service_id}", wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)
        body = page.evaluate("()=>document.body.innerText")
        shot(page, "ob_service")
        log(f"服务 {service_id} 页文本（前 600）:", body.replace("\n", " ")[:600])
        if "/services/" not in page.url or "Sign" in body[:200]:
            log("服务页未直达，回退 /services 列表…")
            page.goto(f"{BASE}/services", wait_until="domcontentloaded", timeout=60000)
            time.sleep(6)
            body = page.evaluate("()=>document.body.innerText")
            shot(page, "ob_services")

        # 找 Renew 入口（按钮/链接，大小写不敏感）
        target = page.query_selector("button:has-text('Renew'), a:has-text('Renew'), "
                                     "button:has-text('renew'), a:has-text('renew')")
        if not target:
            btns = page.evaluate(
                "()=>[...document.querySelectorAll('button,a')].map(e=>e.innerText.trim()).filter(t=>t&&t.length<30)")
            log("页面上没有 Renew 按钮。全部可点元素:", json.dumps(btns[:40], ensure_ascii=False))
            log("::notice::未发现续期入口（可能不在续期窗口）。截图留存，退出 0")
            return 0

        # Renewal 区自带一个 Turnstile（2026-12-08 截图实证：widget 在页面右侧，
        # 复选框中心 ≈(1017,678)）。必须先拿 token 再点 Renew，否则报
        # "The CAPTCHA is required."（02:45 实测踩坑）
        log("解 Renewal 表单的 Turnstile…")
        solve_turnstile(page, 45)
        if not turnstile_token_len(page):
            log("容器点击后 token 未落地，按截图坐标补点…")
            for x, y in ((1017, 678), (1021, 680), (1013, 676)):
                page.mouse.click(x, y)
                time.sleep(6)
                if turnstile_token_len(page):
                    break
        log("Turnstile token:", "已拿到" if turnstile_token_len(page) else "未拿到")
        shot(page, "ob_renew_captcha")

        log("点击 Renew…")
        target.click()
        time.sleep(6)

        # token 没生效时的自动重试（再点一次 widget + 再提交一次）
        body_mid = page.evaluate("()=>document.body.innerText")
        if "CAPTCHA is required" in body_mid:
            log("仍提示 CAPTCHA required，重试一轮（点 widget → Renew）…")
            solve_turnstile(page, 30)
            if not turnstile_token_len(page):
                for x, y in ((1017, 678), (1021, 680)):
                    page.mouse.click(x, y)
                    time.sleep(6)
            t2 = page.query_selector("button:has-text('Renew'), a:has-text('Renew')")
            if t2:
                try:
                    t2.click(timeout=5000)
                    time.sleep(6)
                except Exception as e:
                    log("重试点 Renew 异常:", str(e)[:80])
        shot(page, "ob_after_renew_click")

        # 可能有确认弹窗
        confirm = page.query_selector("button:has-text('Confirm'), button:has-text('Pay'), "
                                      "button:has-text('Renew'), button:has-text('Yes')")
        if confirm and confirm.is_visible():
            log("确认弹窗，点确认…")
            confirm.click()
            time.sleep(6)

        body2 = page.evaluate("()=>document.body.innerText")
        shot(page, "ob_final")
        ok = re.search(r"(success|renewed|paid|invoice.*created|extend)", body2, re.I)
        log("::notice::续期流程执行完毕，结果提示匹配:", bool(ok))
        if not ok:
            log("最终页面文本（前 500）:", body2.replace("\n", " ")[:500])
        return 0


if __name__ == "__main__":
    def main():
        use_proxy = os.environ.get("WARP_OK", "") == "1"
        code = _run(use_proxy)
        if code == 0:
            return 0
        if use_proxy:
            log(f"⚠️ WARP 模式未成功（exit={code}），自动改直连重试一遍…")
            return _run(False)
        return code
    sys.exit(main())
