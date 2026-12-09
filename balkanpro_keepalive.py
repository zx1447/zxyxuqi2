#!/usr/bin/env python3
"""BalkanPro (balkanpro.rs) Discord Free 服务保活。

机制（2026-12 实测）：
  - 服务到期前 24h 内才允许续期：POST /services/{id}/renew
  - 太早 → 422 {"error_code":"free_renew_too_early","unlock_at":...} → 今天不用续，正常跳过
  - 窗口内 → success，到期时间 +4 天（产品页明示"每 4 天免费续一次"）
  - 全站 Cloudflare 盾（curl 过不去），所以用真浏览器跑

登录策略：优先 Discord OAuth（BALKANPRO_DISCORD_TOKEN 注入 localStorage），
失败回退邮箱密码。

代理策略：HOME_PROXY（atushosting 订阅家宽，geoip=True 对齐地理指纹）→
WARP(40001) → 直连，逐级降级；geoip 需 workflow 里装 camoufox[geoip]。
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


def log(*a):
    print(*a, flush=True)


def shot(page, name):
    try:
        page.screenshot(path=f"/tmp/{name}.png", full_page=False)
        log(f"截图: /tmp/{name}.png")
    except Exception as e:
        log("截图失败:", e)


def solve_cf(page, max_sec=280):
    """等 CF interstitial 过去。
    旧形态：复选框内联主文档（input/role=checkbox）→ 直接点。
    新形态（2026-12-08 截图实证）：Turnstile 整个 widget（含 "Verify you are
    human" 文本）探测不到选择器/iframe src，但渲染位置固定 —— 1366x900 下
    widget (235,305)-(534,367)，复选框中心 ≈(255,336) → 按固定几何节奏点击。"""
    deadline = time.time() + max_sec
    clicked = 0
    last_click = 0.0
    last_reload = 0
    while time.time() < deadline:
        try:
            title = page.title()
        except Exception:
            title = ""
        if title and "just a moment" not in title.lower():
            return True
        # 形态 1：主文档复选框
        try:
            cb = page.locator('input[type="checkbox"], [role="checkbox"]').first
            if cb.count():
                cb.click(timeout=5000)
                clicked += 1
                last_click = time.time()
                log(f"已点 CF 复选框（第 {clicked} 次，主文档）")
                time.sleep(6)
                continue
        except Exception:
            pass
        # 形态 2：跨域 iframe → 坐标点击
        try:
            box = None
            for sel in ('iframe[src*="challenges.cloudflare.com"]',
                        '[class*="turnstile"]', '[data-sitekey]'):
                loc = page.locator(sel).first
                try:
                    if loc.count():
                        b = loc.bounding_box()
                        if b and b.get("height", 0) > 20 and b.get("width", 0) > 60:
                            box = b
                            break
                except Exception:
                    continue
            if box:
                x = box["x"] + 30
                y = box["y"] + box["height"] / 2
                page.mouse.click(x, y)
                clicked += 1
                last_click = time.time()
                log(f"已坐标点击 Turnstile @({x:.0f},{y:.0f})（第 {clicked} 次）")
        except Exception as e:
            if clicked == 0 and int(time.time()) % 30 == 0:
                log("Turnstile 坐标点击异常:", str(e)[:90])
        # 形态 2b：主文档有 "Verify you are human" 文本 → 复选框在其左侧 ~25px
        if box is None:
            try:
                t = page.locator('text=Verify you are human').first
                if t.count():
                    tb = t.bounding_box()
                    if tb:
                        x, y = tb["x"] - 25, tb["y"] + tb["height"] / 2
                        page.mouse.click(x, y)
                        clicked += 1
                        last_click = time.time()
                        log(f"已按文本定位点击 @({x:.0f},{y:.0f})（第 {clicked} 次）")
                        time.sleep(6)
                        continue
            except Exception:
                pass
        # 形态 3：全探测不到 → 按截图实证坐标稳定盲点（9 秒一次，三点轮换抗微小位移）
        if box is None and time.time() - last_click > 9:
            x, y = ((255, 336), (259, 338), (252, 335))[clicked % 3]
            try:
                page.mouse.click(x, y)
                clicked += 1
                last_click = time.time()
                log(f"盲点 ({x},{y})（第 {clicked} 次；widget 渲染但 DOM 探测不到）")
            except Exception as e:
                log("盲点异常:", str(e)[:80])
        if clicked == 0 and time.time() - last_reload > 70:
            try:
                frames = [f.url[:70] for f in page.frames if f.url != page.url]
                log("当前 frames:", frames[:5] if frames else "无")
            except Exception:
                pass
            log("70s 未点到任何验证控件，重载页面再试…")
            try:
                page.reload(wait_until="domcontentloaded", timeout=45000)
            except Exception as e:
                log("重载失败（疑似代理不通）:", str(e)[:90])
                return False
            last_reload = time.time()
        time.sleep(6)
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

        if "discord.com" not in cur:
            return "/login" not in cur

        if "/login" in cur or "/oauth2/authorize" in cur:
            body = ""
            try:
                body = page.evaluate("()=>document.body.innerText")
            except Exception:
                pass
            if "Log In" in body or ("Login" in body and "Authorize" not in body):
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

        for text in ("Authori", "Continue"):
            try:
                btn = page.locator(f'button:has-text("{text}")').first
                if btn.count() and btn.is_visible():
                    btn.click(timeout=8000)
                    log(f"已点授权按钮（{text}）")
                    break
            except Exception:
                continue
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


def email_login(page):
    """邮箱密码登录（2026-12-08 实测：Discord token 注入路径不稳，邮箱优先）。
    登录页可能有 CF 复核，登录后再验一次。"""
    log("邮箱密码登录…")
    if "balkanpro.rs" not in page.url or "/login" not in page.url:
        # Discord 失败后页面可能停在 discord.com —— 先回登录页
        page.goto(f"{BASE}/login", wait_until="domcontentloaded", timeout=60000)
        solve_cf(page, 90)
    page.fill('input[type="email"]', EMAIL, timeout=15000)
    page.fill('input[type="password"]', PASSWORD, timeout=15000)
    page.click('button:has-text("Sign In")', timeout=15000)
    try:
        page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
        time.sleep(3)
        solve_cf(page, 30)
        return "/login" not in page.url
    except Exception:
        shot(page, "bp_login_fail")
        return False


def login_if_needed(page):
    if "/login" not in page.url:
        return True
    if not (EMAIL and PASSWORD):
        if discord_login(page):
            log("Discord OAuth 登录成功")
            return True
        log("::error::未配置邮箱密码且 Discord 登录失败")
        return False
    if email_login(page):
        log("邮箱密码登录成功")
        return True
    log("邮箱登录失败，回退 Discord OAuth…")
    if discord_login(page):
        log("Discord OAuth 登录成功")
        return True
    return False


def run_flow(proxy_str, tag):
    """跑一遍完整流程。0=成功或窗口外跳过；非 0=失败（可降级重试）。"""
    proxy = {"server": proxy_str} if proxy_str else None
    log(f"=== {tag} 模式 ===")
    try:
        # geoip=True：按代理出口 IP 对齐时区/经纬度/locale（LeakWarning 建议；
        # 2026-12-08 家宽出口 DE 但指纹 en-US/UTC 时 CF 一直循环不过）
        with Camoufox(headless=True, humanize=True, proxy=proxy,
                      geoip=bool(proxy)) as browser:
            ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US")
            page = ctx.new_page()
            log("打开", MANAGE_URL)
            try:
                page.goto(MANAGE_URL, wait_until="domcontentloaded", timeout=60000)
            except Exception as e:
                log(f"::error::{tag} 页面加载失败（代理隧道不通?）: {str(e)[:120]}")
                return 2
            if not solve_cf(page):
                shot(page, f"bp_cf_stuck_{tag}")
                log(f"::error::Cloudflare 挑战未通过（{tag}）")
                return 1
            log("CF 已过，当前:", page.url)
            if not login_if_needed(page):
                log(f"::error::登录失败（{tag}）")
                return 1
            if "/service/" not in page.url:
                page.goto(MANAGE_URL, wait_until="domcontentloaded")
                solve_cf(page, 30)

            expiry_before = page.evaluate(
                r"()=>{const m=document.documentElement.innerHTML.match(/expires_at(.|\n){0,60}?([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+)/);return m?m[2]:null}")
            log("续期前 expires_at:", expiry_before)

            res = page.evaluate(
                """async (sid)=>{
                    const out={steps:[]};
                    const html=document.documentElement.innerHTML;
                    // 服务端合法枚举（12-09 实测）：weekly/monthly/quarterly/yearly/
                    // lifetime/custom_*。免费 4 天套餐 monthly 会报 not available
                    // → 本服务的真实 cycle 大概率是页面里埋的 custom_* plan ID
                    const customs=[...new Set(html.match(/custom_[a-zA-Z0-9_\-]+/g)||[])].slice(0,6);
                    out.customs=customs;
                    // 点页面上自己的 Renew 按钮，让真实表单/弹窗渲染出来
                    const btn=[...document.querySelectorAll('button,a')]
                        .find(e=>/renew/i.test(e.innerText||''));
                    if (btn){ btn.click();
                        out.steps.push('clicked renew btn');
                        await new Promise(r=>setTimeout(r,2500)); }
                    out.selects=[...document.querySelectorAll('select')].map(s=>({
                        name:s.name||s.id, value:s.value,
                        options:[...s.options].map(o=>o.value)}));
                    const pick=n=>{const s=document.querySelector(`select[name="${n}"]`);
                        return s?(s.value||s.options?.[s.selectedIndex]?.value||''):''};
                    const csrf=document.querySelector('meta[name="csrf-token"]')?.content||'';
                    const bcSel=pick('billing_cycle');
                    // 候选：页面 custom_* → 弹窗 select 真实值 → 合法枚举兜底
                    const cands=[...customs];
                    if (bcSel && !cands.includes(bcSel)) cands.push(bcSel);
                    for(const c of ['lifetime','weekly','quarterly','yearly','monthly'])
                        if(!cands.includes(c)) cands.push(c);
                    const gw=pick('payment_gateway')||'free';
                    let last=null;
                    for(const bc of cands){
                        const r=await fetch(`/services/${sid}/renew`,{method:'POST',credentials:'include',
                            headers:{'Content-Type':'application/json','X-CSRF-TOKEN':csrf,
                                     'X-Requested-With':'XMLHttpRequest',Accept:'application/json'},
                            body:JSON.stringify({billing_cycle:bc,payment_gateway:gw})});
                        const b=await r.text();
                        last={status:r.status, body:b.slice(0,400), sent:{billing_cycle:bc, payment_gateway:gw}};
                        out.steps.push(`${bc} -> ${r.status}`);
                        if (r.status===200) break;
                        if (r.status!==422) break;
                        if (/free_renew_too_early/i.test(b)) break;
                    }
                    out.resp=last;
                    return out;
                }""", SERVICE_ID)
            log("renew 响应:", json.dumps(res, ensure_ascii=False)[:700])

            status = res.get("resp", {}).get("status", 0)
            body = res.get("resp", {}).get("body", "")
            if status != 200 and "free_renew_too_early" not in body:
                # 没成功 → dump 真实表单结构，下一轮照着改
                diag = page.evaluate(
                    """()=>{const f=document.querySelector('form[action*="renew"]');
                        const sels=[...document.querySelectorAll('select')].map(s=>({
                            name:s.name||s.id, value:s.value,
                            options:[...s.options].map(o=>o.value)}));
                        return JSON.stringify({form:f?f.outerHTML.slice(0,800):null, selects:sels});}""")
                log("表单诊断:", diag)
            if status == 422 and "free_renew_too_early" in body:
                unlock = ""
                try:
                    unlock = json.loads(body).get("unlock_at", "")
                except Exception:
                    pass
                log(f"::notice::未到续期窗口（到期前24h才可续），unlock_at={unlock} —— 今天跳过")
                return 0
            if status == 200:
                time.sleep(3)
                page.reload(wait_until="domcontentloaded")
                solve_cf(page, 20)
                expiry_after = page.evaluate(
                    r"()=>{const m=document.documentElement.innerHTML.match(/expires_at(.|\n){0,60}?([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+)/);return m?m[2]:null}")
                log(f"::notice::续期成功！expires_at: {expiry_before} -> {expiry_after}")
                return 0
            shot(page, f"bp_renew_fail_{tag}")
            log(f"::error::renew 未按预期（{tag}）:", status, body[:200])
            return 1
    except Exception as e:
        log(f"::error::{tag} 模式异常: {type(e).__name__}: {str(e)[:150]}")
        return 2


def main():
    home = os.environ.get("HOME_PROXY", "").strip()
    if home:
        code = run_flow(home, "家宽")
        if code == 0:
            return 0
        log(f"⚠️ 家宽模式未成功（exit={code}），降级 WARP…")
    if os.environ.get("WARP_OK") == "1":
        code = run_flow("socks5://127.0.0.1:40001", "WARP")
        if code == 0:
            return 0
        log(f"⚠️ WARP 模式未成功（exit={code}），降级直连…")
    else:
        log("WARP_OK!=1 且无家宽，直接直连模式")
    return run_flow(None, "直连")


if __name__ == "__main__":
    sys.exit(main())
