"""MCWorldHost /dashboard/extend 改版侦察：只看不点，dump 页面结构。

2026-12-03 用户报告 extend 页变成了看广告续期。本探针记录：
  - /dashboard 与 /dashboard/extend 的 RSC 状态（runtimeExpiresAt 基线）
  - extend 页最终 URL / 文字 / 按钮 / 链接 / iframe / 广告脚本标记
  - 整页截图（mcwh_debug_extend_probe.png）
不点击任何按钮、不发起任何购买或观看动作。
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcworldhost_cf import open_session, sign_in, _debug_snapshot  # noqa: E402

BASE = "https://mcworldhost.de"


def log(msg):
    print(msg, flush=True)


def rsc_fetch(page, path):
    try:
        return page.evaluate("async (p) => (await (await fetch(p)).text())", path)
    except Exception as exc:
        log(f"fetch {path} failed: {type(exc).__name__}")
        return ""


def dump_state(page):
    for path in ("/dashboard", "/dashboard/extend"):
        html = rsc_fetch(page, path)
        log(f"---- RSC fetch {path}: {len(html)} bytes ----")
        for pat in (r'runtimeExpiresAt\\?"?:\s*\\?"([^"\\]+)',
                    r'isSuspended\\?"?:\s*(true|false)',
                    r'balance\\?"?:\s*(\d+)'):
            m = re.search(pat, html)
            if m:
                log(f"    {m.group(0)[:70]}")


def dump_dom(page):
    try:
        txt = page.locator("body").inner_text(timeout=10000)
        log("---- extend 页面文字 ----")
        log(txt[:3000])
    except Exception as exc:
        log(f"text dump failed: {type(exc).__name__}")
    for name, js in (
        ("buttons", "()=>Array.from(document.querySelectorAll('button')).map((b,i)=>i+': '+(b.textContent||'').trim().slice(0,80)+' disabled='+b.disabled)"),
        ("links", "()=>Array.from(document.querySelectorAll('a[href]')).map(a=>(a.getAttribute('href')||'')+' :: '+(a.textContent||'').trim().slice(0,60))"),
        ("iframes", "()=>Array.from(document.querySelectorAll('iframe')).map(f=>f.src||'(inline)')"),
    ):
        try:
            items = page.evaluate(js)
            log(f"---- {name} ({len(items)}) ----")
            for it in items[:40]:
                log("  " + str(it))
        except Exception as exc:
            log(f"{name} dump failed: {type(exc).__name__}")
    try:
        html = page.content()
        marks = re.findall(r"highperformanceformat[\w./-]*|invoke\.js|adsterra[\w./-]*|ad-status", html, re.I)
        log(f"ad markers in DOM ({len(marks)}): {sorted(set(marks))[:10]}")
        log(f"page bytes: {len(html)}")
    except Exception:
        pass


def main():
    email = os.environ.get("MCWH_EMAIL", "").strip()
    password = os.environ.get("MCWH_PASSWORD", "")
    if not email or not password:
        log("缺少 MCWH_EMAIL / MCWH_PASSWORD")
        return 2
    log(f"proxy: {os.environ.get('MCWH_PROXY') or '(直连 - 数据中心 IP，广告大概率不计)'}")
    pw, browser, page = open_session(BASE)
    try:
        sign_in(page, BASE, email, password)
        log("✅ 登录完成，url=" + page.url)
        dump_state(page)
        try:
            page.goto(f"{BASE}/dashboard/extend", wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            log(f"extend nav failed: {type(exc).__name__}")
        page.wait_for_timeout(10000)
        log(f"final url: {page.url}")
        try:
            log(f"title: {page.title()!r}")
        except Exception:
            pass
        dump_dom(page)
        _debug_snapshot(page, "extend_probe")
        return 0
    finally:
        try:
            browser.close()
            pw.stop()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
