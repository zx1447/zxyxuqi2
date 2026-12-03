"""MCWorldHost 看广告免费续期：/dashboard/extend → Start ad → +24h runtime。

2026-12-03 改版实证（run 47010334040 侦察）：
  · Watch a short ad → +24 hours of runtime — free, no coins
  · Today 0/8（每日 8 次），Cooldown ready/倒计时，视频区 30 秒后到期推进
  · 广告：2 个 /api/ad-slot + 1 个 /api/monetag-slider；banner 也计数
规则：每次续期必须用 RSC runtimeExpiresAt 前后对比核验，未推进不报成功；
不伪造广告状态；倒计时后出现明确的领奖按钮才允许补点一次。
"""
import json
import os
import re
import sys
import time

# 兼容两种布局：本脚本放 .github/legacy/（业务分支）或 .github/scripts/（旧位置）；
# mcworldhost_cf.py 在业务分支的 .github/scripts/ 下。
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(1, os.path.join(os.path.dirname(_HERE), "scripts"))
from mcworldhost_cf import open_session, sign_in, _debug_snapshot  # noqa: E402

BASE = "https://mcworldhost.de"
EXTEND_PAGE = "/dashboard/extend"
DEFAULT_BUDGET_MIN = 30
MAX_PER_RUN = 8

RSC_EXPIRY_JS = "async () => (await (await fetch('/dashboard')).text())"


def log(msg):
    print(msg, flush=True)


def read_expiry(page):
    """从 /dashboard 的 RSC payload 读 runtimeExpiresAt（ISO 字符串）或 None。"""
    try:
        html = page.evaluate(RSC_EXPIRY_JS) or ""
    except Exception as exc:
        log(f"RSC fetch failed: {type(exc).__name__}")
        return None
    m = re.search(r'runtimeExpiresAt\\?"?:\s*\\?"([^"\\]+)', html)
    return m.group(1) if m else None


def read_counters(page):
    """解析 extend 页可见文字：today_done/today_cap、cooldown 秒数或 ready。"""
    try:
        text = page.locator("body").inner_text(timeout=10000)
    except Exception:
        return None, None, None
    m = re.search(r"Today\s*\n?\s*(\d+)\s*/\s*(\d+)", text)
    today = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    cooldown = None  # None=读不到；'ready' 或剩余秒数
    m = re.search(r"Cooldown\s*\n?\s*(ready|Ready|(\d+)\s*s(?:ec(?:ond)?s?)?|(\d+)\s*min)", text, re.I)
    if m:
        if m.group(1).lower() == "ready":
            cooldown = "ready"
        elif m.group(2):
            cooldown = int(m.group(2))
        elif m.group(3):
            cooldown = int(m.group(3)) * 60
    return today[0], today[1], cooldown


def click_start_ad(page):
    btn = page.get_by_role("button", name=re.compile(r"^start\s*ad$|start\s*werbung|advertisement\s*start", re.I)).first
    if btn.count() == 0:
        return False
    btn.click(timeout=8000)
    return True


def wait_for_extension(page, before_expiry, poll_seconds=75):
    """轮询 RSC，等 runtimeExpiresAt 严格推进；返回新到期时间或 None。"""
    deadline = time.time() + poll_seconds
    last = before_expiry
    while time.time() < deadline:
        page.wait_for_timeout(6000)
        now = read_expiry(page)
        if now and last and now > last:
            return now
        if now:
            last = now
    return None


def maybe_click_reward_button(page):
    """倒计时结束后若站点要求手动确认，点一次语义明确的领奖按钮。"""
    try:
        btn = page.get_by_role("button", name=re.compile(r"claim|continue|collect|receive|get\s*reward|reward", re.I)).first
        if btn.count() and btn.is_enabled():
            log("发现领奖按钮，点击一次: " + (btn.text_content() or "").strip()[:40])
            btn.click(timeout=5000)
            return True
    except Exception:
        pass
    return False


def main():
    email = os.environ.get("MCWH_EMAIL", "").strip()
    password = os.environ.get("MCWH_PASSWORD", "")
    if not email or not password:
        log("缺少 MCWH_EMAIL / MCWH_PASSWORD")
        return 2
    budget_min = float(os.environ.get("MCWH_EXTEND_BUDGET_MIN", DEFAULT_BUDGET_MIN))
    max_per_run = int(os.environ.get("MCWH_EXTEND_MAX", MAX_PER_RUN))
    deadline = time.time() + budget_min * 60

    log(f"proxy: {os.environ.get('MCWH_PROXY') or '(直连 - 数据中心 IP，广告大概率不计)'}")
    pw, browser, page = open_session(BASE)
    try:
        sign_in(page, BASE, email, password)
        log("✅ 登录完成，url=" + page.url)
        before = read_expiry(page)
        log(f"基线到期: {before}")
        if not before:
            log("::error::读不到 runtimeExpiresAt，无法核验续期，放弃")
            return 2

        try:
            page.goto(f"{BASE}{EXTEND_PAGE}", wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            log(f"extend nav failed: {type(exc).__name__}")
        page.wait_for_timeout(8000)
        if EXTEND_PAGE not in page.url:
            log(f"::error::extend 页不可达（重定向到 {page.url}）——站点又改版了")
            _debug_snapshot(page, "extend_gone")
            return 2

        today, cap, cooldown = read_counters(page)
        log(f"Today {today}/{cap}, cooldown={cooldown}")
        verified = 0
        failed_attempts = 0
        while time.time() < deadline:
            today, cap, cooldown = read_counters(page)
            if today is not None and cap is not None and today >= cap:
                log(f"今日 {today}/{cap} 已满 -> 收工")
                break
            if cooldown is not None and cooldown != "ready":
                wait_s = cooldown if isinstance(cooldown, int) else 60
                if wait_s <= 150 and time.time() + wait_s < deadline:
                    log(f"冷却 {wait_s}s，等待后继续")
                    page.wait_for_timeout((wait_s + 3) * 1000)
                    continue
                log(f"冷却 {wait_s}s 超出本轮预算窗口 -> 收工（下次调度继续）")
                break
            if failed_attempts >= 2:
                log("连续两次未能核验推进 -> 停手，等下一轮")
                break

            log(f"第 {verified + 1} 条广告：点击 Start ad")
            if not click_start_ad(page):
                log("::error::找不到 Start ad 按钮（站点改版？）")
                _debug_snapshot(page, "extend_no_button")
                return 2
            # 站点说明 30 秒后推进；先固守 32 秒再轮询 RSC
            page.wait_for_timeout(32000)
            if not wait_for_extension(page, before, poll_seconds=45):
                # 允许一次明确的领奖按钮，再给 40 秒
                if maybe_click_reward_button(page) and wait_for_extension(page, before, poll_seconds=40):
                    pass
                else:
                    failed_attempts += 1
                    _debug_snapshot(page, f"extend_unverified_{failed_attempts}")
                    log("❌ 未能核验到期推进（不重复点击 Start ad）")
                    continue
            after = read_expiry(page)
            verified += 1
            failed_attempts = 0
            log(f"✅ 续期核验成功 #{verified}: {before} → {after}")
            before = after
            today, cap, cooldown = read_counters(page)
            log(f"Today {today}/{cap}, cooldown={cooldown}")
            page.wait_for_timeout(5000)

        final_expiry = read_expiry(page)
        today, cap, _ = read_counters(page)
        log("================ REPORT ================")
        log(f"本轮核验续期: {verified} 次")
        log(f"Today: {today}/{cap}")
        log(f"到期: {before} -> {final_expiry}")
        if verified == 0 and (today is None or (cap is not None and today < cap)) and cooldown == "ready":
            log("::error::冷却就绪且未满额，但 0 次核验成功")
            return 2
        return 0
    finally:
        try:
            browser.close()
            pw.stop()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
