#!/usr/bin/env python3
"""BalkanPro (balkanpro.rs) Discord Free 服务保活。

机制（2026-12 实测）：
  - 服务到期前 24h 内才允许续期：POST /services/{id}/renew
  - 太早 → 422 {"error_code":"free_renew_too_early","unlock_at":...} → 今天不用续，正常跳过
  - 窗口内 → success，到期时间 +4 天（产品页明示"每 4 天免费续一次"）
  - 全站 Cloudflare 盾（curl 过不去），所以用真浏览器跑

流程：浏览器开 manage 页 → 过 CF 托管挑战（需要时点复选框）→ 若跳 /login 则登录 →
页面上下文里 fetch POST renew → 按 422/success 分流。
"""
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = "https://balkanpro.rs"
SERVICE_ID = os.environ.get("BALKANPRO_SERVICE_ID", "37")
MANAGE_URL = f"{BASE}/service/{SERVICE_ID}/manage"
EMAIL = os.environ.get("BALKANPRO_EMAIL", "")
PASSWORD = os.environ.get("BALKANPRO_PASSWORD", "")


def log(*a):
    print(*a, flush=True)


def shot(page, name):
    try:
        page.screenshot(path=f"/tmp/{name}.png", full_page=False)
        log(f"截图: /tmp/{name}.png")
    except Exception as e:
        log("截图失败:", e)


def solve_cf(page, max_sec=120):
    """等 Cloudflare 挑战过去；出现复选框就点。"""
    deadline = time.time() + max_sec
    seen = set()
    while time.time() < deadline:
        title = page.title()
        if "just a moment" not in title.lower():
            return True
        try:
            for f in page.frames:
                if "challenges.cloudflare.com" in (f.url or ""):
                    try:
                        cb = f.locator('[role="checkbox"], input[type="checkbox"]').first
                        n = cb.count()
                        if n and (f.url not in seen):
                            seen.add(f.url)
                            log("发现挑战复选框, 尝试点击…")
                        if n:
                            cb.click(timeout=4000)
                            log("已点 CF 复选框")
                    except Exception as e:
                        pass
        except Exception:
            pass
        time.sleep(4)
    return "just a moment" not in page.title().lower()


def login_if_needed(page):
    if "/login" not in page.url:
        return True
    log("跳到了登录页，登录中…")
    page.fill('input[type="email"]', EMAIL)
    page.fill('input[type="password"]', PASSWORD)
    page.click('button:has-text("Sign In")')
    try:
        page.wait_for_url(lambda u: "/login" not in u, timeout=30000)
        return True
    except PWTimeout:
        shot(page, "bp_login_fail")
        return False


def main():
    if not (EMAIL and PASSWORD):
        log("::error::缺少 BALKANPRO_EMAIL/BALKANPRO_PASSWORD")
        return 1
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=False, args=[
                "--disable-blink-features=AutomationControlled", "--no-first-run"])
            log("用系统 Chrome")
        except Exception as e:
            log("系统 Chrome 不可用，回退 Playwright Chromium:", e)
            browser = pw.chromium.launch(headless=False, args=[
                "--disable-blink-features=AutomationControlled", "--no-first-run"])
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US")
        page = ctx.new_page()
        log("打开", MANAGE_URL)
        page.goto(MANAGE_URL, wait_until="domcontentloaded", timeout=60000)
        if not solve_cf(page):
            shot(page, "bp_cf_stuck")
            log("::error::Cloudflare 挑战 45 秒未通过")
            return 1
        log("CF 已过，当前:", page.url)
        if not login_if_needed(page):
            log("::error::登录失败")
            return 1
        if "/service/" not in page.url:
            page.goto(MANAGE_URL, wait_until="domcontentloaded")
            solve_cf(page, 20)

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
