"""MCWorldHost 每日签到 → 攒币 → 够 500 就买 7 天并启动服务器。

2026-11-30：站点在 2026-11-26 改版时把 AFK 挂机页整个下线（/dashboard/afk
307 回 /dashboard、侧边栏无入口），收入只剩每日签到，且随连签递增
（实证 +14/16/18/20）。本脚本策略：
  1. 每天签到（点击按钮，用刷新后的 claimed 状态核验）；
  2. 不买 24h 续命（会把攒向 500 的余额抽干；要开就 MCWH_BUY_24H_STOPGAP=1）；
  3. 余额到 500 且 7d 未锁 → 立买 runtime_7d，随后尽力启动已停机的服务器；
  4. 每轮 dump coins/shop 页文字，站点再改版能第一时间看出新赚币入口，
     并打印「按当前每日奖励估算还有几天能买 7 天」。
只买 runtime_7d / runtime_24h；不伪造任何状态。若站点日后恢复 AFK 页，
MCWH_AFK_ENABLED=true 会自动重新挂机。

2026-12-01：购买 409（Server Action unavailable）根因是站点升级后
server-action id 从 40 位变 42 位，旧 {40} 正则 0 命中 → 回落旧兜底 id。
正则已放宽到 {40,64} 并兼容 createServerReference)() 新形态。AFK 页仍未
恢复（307 回 /dashboard），收入只有每日签到；MCWH_BUY_24H_STOPGAP 建议
保持 0——24h 包 100 币 vs 日入约 22 币，买续命会把攒 500 的日期越推越远。
"""
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mcworldhost_cf import open_session, sign_in, _debug_snapshot  # noqa: E402

BASE = "https://mcworldhost.de"
COINS_PAGE = "/dashboard/coins"
AFK_PAGE = "/dashboard/afk"
RELOAD_EVERY = 240      # 站点要求每 5 分钟刷新一次以重新 arm
DEFAULT_MAX_MINUTES = 300
DAY_CAP = 500

# Next.js server-action id 是部署指纹的一部分：站点每次重新部署都会换 id
# （2026-11-26 实证：旧 id → claim 返回 HTTP 404）。所以运行时从页面 chunk
# 里自动发现；下面的值只是发现失败时的兜底（2026-11 版）。
FALLBACK_IDS = {
    "claimDailyLoginAction": "00db7bd04a2bd65c362187785705f27fc230af9819",
    "spendCoinsAction": "40a6b10028adbf9c211c7386e979767ebdfd1afdee",
}
ACTION_NAMES = ("claimDailyLoginAction", "spendCoinsAction")  # 语义键，供 ids dict 引用

_DISCOVER_JS = """
async () => {
  const urls = new Set();
  for (const u of performance.getEntriesByType('resource')) {
    if (u.name && u.name.includes('/_next/')) urls.add(u.name);
  }
  for (const path of ['/dashboard/coins', '/dashboard/shop']) {
    try {
      const html = await (await fetch(path)).text();
      for (const m of html.matchAll(/src="([^"]*\\/_next\\/[^"]+\\.js[^"]*)"/g)) {
        urls.add(new URL(m[1], location.origin).href);
      }
    } catch (e) {}
  }
  const pairs = [];
  const samples = [];
  let scanned = 0;
  for (const url of urls) {
    let js = '';
    try { js = await (await fetch(url)).text(); } catch (e) { continue; }
    scanned++;
    // 2026-12 起 id 长度 40→42（站点升级 Next.js），且新格式是
    // createServerReference)("id",callServer,void 0,findSourceMapURL,"nameAction")；
    // 旧 {40} 正则因此在 2026-12-01 实测 0 命中，兜底 id 全部过期 → 购买 409。
    for (const m of js.matchAll(/createServerReference\\)?\\("([0-9a-f]{40,64})"[^)]*?"([A-Za-z_$][A-Za-z0-9_$]*Action)"/g)) {
      pairs.push([m[2], m[1]]);
    }
    if (!js.match(/createServerReference\\)?\\(/)) {
      for (const m of js.matchAll(/"([0-9a-f]{40,64})"[^)]{0,220}?"([A-Za-z_$][A-Za-z0-9_$]*Action)"/g)) {
        pairs.push([m[2], m[1]]);
      }
    }
    let idx = js.indexOf('createServerReference');
    let n = 0;
    while (idx >= 0 && n < 6) {
      samples.push(url.slice(-40) + ' :: ' + js.slice(idx, idx + 200));
      n++;
      idx = js.indexOf('createServerReference', idx + 1);
    }
  }
  return {urls: urls.size, scanned: scanned, pairs: pairs, samples: samples.slice(0, 10)};
}
"""


def discover_action_ids(page):
    """扫页面 chunk：dump 当前部署全部 server-action (名字, id) 映射与原始样本，
    再按语义模糊匹配签到/购买动作——站点改版改名也不会 404。"""
    try:
        d = page.evaluate(_DISCOVER_JS) or {}
    except Exception as exc:
        log(f"action-id discovery failed: {type(exc).__name__}; using fallback ids")
        d = {}
    pairs = d.get("pairs") or []
    log(f"chunk scan: {d.get('scanned')}/{d.get('urls')} chunks, {len(pairs)} action pairs, {len(d.get('samples') or [])} samples")
    for s in (d.get("samples") or [])[:6]:
        log("  sample: " + s[:200].replace("\n", " "))
    found = {}
    for name, aid in pairs:
        found.setdefault(name, aid)
    if found:
        log("server actions seen: " + ", ".join(f"{n}={i[:10]}…" for n, i in sorted(found.items())[:12]))
    ids = dict(FALLBACK_IDS)
    claim = next((n for n in sorted(found) if re.search(r"claim|daily|login", n, re.I)), None)
    spend = next((n for n in sorted(found) if re.search(r"spend|buy|purchase|shop|coin", n, re.I)), None)
    if claim:
        ids["claimDailyLoginAction"] = found[claim]
        log(f"claim action -> {claim} = {found[claim][:12]}…")
    if spend:
        ids["spendCoinsAction"] = found[spend]
        log(f"spend action -> {spend} = {found[spend][:12]}…")
    return ids


def log(msg):
    print(msg, flush=True)


def call_action(page, path, action_id, args):
    """Fire a Next.js server action from inside the page (same-origin, cf_clearance present)."""
    js = """
    async ([path, id, args]) => {
      const r = await fetch(path, {
        method: 'POST',
        headers: {
          'Next-Action': id,
          'Accept': 'text/x-component',
          'Content-Type': 'text/plain;charset=UTF-8'
        },
        body: JSON.stringify(args)
      });
      const t = await r.text();
      return {status: r.status, body: t.slice(0, 6000)};
    }
    """
    return page.evaluate(js, [path, action_id, args])


def _page_html(page, path):
    try:
        return page.evaluate(
            "async (p) => (await (await fetch(p)).text())", path
        )
    except Exception as exc:
        log(f"fetch {path} failed: {type(exc).__name__}")
        return ""


def read_state(page):
    """Scrape balance/claim from /dashboard/coins, boost lock from /dashboard/shop,
    runtimeExpiresAt from /dashboard."""
    st = {}
    coins = _page_html(page, COINS_PAGE)
    m = re.search(r'\\?"balance\\?":\s*(\d+)', coins)
    if m:
        st["balance"] = int(m.group(1))
    m = re.search(r'\\?"claimedToday\\?":\s*(true|false)', coins)
    if m:
        st["claimed"] = m.group(1) == "true"

    shop = _page_html(page, "/dashboard/shop")
    m = re.search(r'\\?"id\\?":\s*\\?"runtime_7d\\?"(.{0,400}?)\\?"locked\\?":\s*(true|false)', shop, re.S)
    if m:
        st["runtime_7d_locked"] = m.group(2) == "true"

    dash = _page_html(page, "/dashboard")
    m = re.search(r'\\?"runtimeExpiresAt\\?":\s*\\?"([^"\\]+)', dash)
    if m:
        st["runtime_expires"] = m.group(1)
    m = re.search(r'\\?"isSuspended\\?":\s*(true|false)', dash)
    if m:
        st["suspended"] = m.group(1) == "true"
    m = re.search(r'\\?"dailyReward\\?":\s*(\d+),\s*\\?"streak', dash)
    if m:
        st["daily_reward"] = int(m.group(1))
    return st


NO_EARN_STRIKES = 2          # 连续 2 轮（约 8 分钟）没进账就判定「拿不到积分」


def farm(page, deadline):
    """挂机直到 deadline；连续 NO_EARN_STRIKES 轮没有 +币 就认输返回。

    返回 (本轮赚到多少, 退出原因, 期间见过的最大广告加载标记数)。
    认输前会 dump 第三方请求与 iframe —— 站点改版后靠这个找新的广告机制。
    """
    third_party = {}

    def _on_response(r):
        try:
            u = urllib.parse.urlsplit(r.url)
            if u.hostname and "mcworldhost.de" not in u.hostname:
                third_party[f"{u.hostname}{u.path[:60]}"] = r.status
        except Exception:
            pass

    page.on("response", _on_response)
    try:
        try:
            page.goto(f"{BASE}{AFK_PAGE}", wait_until="domcontentloaded")
        except Exception as exc:
            log(f"afk nav failed: {type(exc).__name__}")
            return 0, "nav-failed", 0
        page.wait_for_timeout(12000)
        try:
            page.wait_for_selector("text=Balance", timeout=20000)
        except Exception:
            pass
        # 广告包装器报 no-ad 时照站点规则继续挂着（不需要广告曝光），仅诊断
        try:
            if page.get_by_text(re.compile(r"no ad blocker", re.I)).count():
                log("ad wrapper reports no-ad - ignored (tab-open rule); clicking Check again")
                try:
                    page.get_by_role("button", name=re.compile(r"check again", re.I)).first.click(timeout=8000)
                except Exception:
                    pass
        except Exception:
            pass
        start, today0 = read_dom_counters(page)
        if start is None:
            # 站点改版后文字读数也拿不到时留证据再退，方便下一轮适配
            _debug_snapshot(page, "afk_no_balance_readout")
            try:
                txt = page.locator("body").inner_text(timeout=8000)
                log(f"AFK page text head: {txt[:400]!r}")
            except Exception:
                pass
            return 0, "no-balance-readout", 0
        log(f"AFK watch started: balance={start}, today={today0}/{DAY_CAP}")
        # 开跑就已经满额，直接收工，不用先耗一个周期去发现
        if today0 is not None and today0 >= DAY_CAP:
            log("今日 500 币已满 -> 本轮不挂机，等明天")
            return 0, "day-cap", 0

        last = start
        strikes = 0
        max_ad = 0
        while time.time() < deadline:
            remaining = deadline - time.time()
            if remaining <= 0:
                break
            page.wait_for_timeout(min(RELOAD_EVERY, remaining) * 1000)
            try:
                page.reload(wait_until="domcontentloaded")
            except Exception:
                pass
            if "/dashboard/afk" not in page.url:
                log("kicked off the AFK route; navigating back")
                try:
                    page.goto(f"{BASE}{AFK_PAGE}", wait_until="domcontentloaded")
                except Exception:
                    continue

            b, today = read_dom_counters(page)
            if today is not None and today >= DAY_CAP:
                log(f"DAILY CAP REACHED: {today}/{DAY_CAP} -> 停手，等明天")
                return last - start, "day-cap", max_ad

            if b is None:
                log("balance readout missing; retry next cycle")
                continue
            if b > last:
                if strikes:
                    log(f"earning recovered after {strikes} silent cycle(s)")
                strikes = 0
                log(f"balance {last} -> {b} (+{b - last})")
                last = b
            elif b < last:
                log(f"balance dropped {last} -> {b} (purchase elsewhere?)")
                last = b
                strikes = 0
            else:
                strikes += 1
                log(f"no coins this cycle ({strikes}/{NO_EARN_STRIKES}) - balance {b}")
                if strikes >= NO_EARN_STRIKES:
                    log("NO CREDIT -> give up this run, wait for the next scheduled one")
                    _debug_snapshot(page, "afk_nocredit")
                    log(f"third-party requests during AFK: {json.dumps(third_party)[:800]}")
                    try:
                        iframes = page.eval_on_selector_all("iframe", "els=>els.map(e=>e.src).filter(Boolean)")
                        log(f"iframes on AFK page: {json.dumps(iframes)[:500]}")
                    except Exception:
                        pass
                    try:
                        banner = page.locator("text=Checking ads").first
                        log(f"'Checking ads...' still visible: {banner.is_visible()}")
                    except Exception:
                        pass
                    if max_ad == 0:
                        log("ad script never appeared in the AFK page (proxy/CDN issue?)")
                    return last - start, "no-credit", max_ad
        return last - start, "time-up", max_ad
    finally:
        try:
            page.remove_listener("response", _on_response)
        except Exception:
            pass


def afk_state(page):
    """读 AFK 页服务端下发的权威额度字段（比抓页面文字可靠）。

    返回 dict：balance / earned_today / earned_hour / day_limit_reached /
    hour_limit_reached / max_earn_per_day。读不到时返回 {}。
    """
    try:
        html = page.evaluate(
            "async () => (await (await fetch('/dashboard/afk')).text())"
        )
    except Exception:
        return {}
    st = {}

    def grab(key, cast=int):
        m = re.search(r'\\?"%s\\?":\s*("?[^,}\\]+)' % key, html)
        if not m:
            return
        v = m.group(1).strip().strip('"')
        if cast is bool:
            st[key] = (v == "true")
        else:
            try:
                st[key] = cast(v)
            except Exception:
                pass

    grab("balance")
    grab("earnedToday")
    grab("earnedHour")
    grab("maxEarnPerDay")
    grab("dayLimitReached", bool)
    grab("hourLimitReached", bool)
    # 广告脚本加载标记：页面上应能看到 Adsterra 相关引用；连续为 0 说明
    # 广告脚本没加载出来（出口/CDN 问题），服务端不会计币。
    st["_ad_markers"] = len(re.findall(r"highperformanceformat|invoke\.js|adstatus|ad-status", html, re.I))
    return st


def afk_counters(page):
    """兼容旧调用：返回 (balance, earned_today)。"""
    st = afk_state(page)
    return st.get("balance"), st.get("earnedToday")


def read_dom_counters(page):
    """Balance/Today 从 AFK 页可见文字解析。

    2026-11-26 改版后 afk_state() 的 RSC 字段读不到了（实证 run#25：
    fetch /dashboard/afk 里 balance/earnedToday/ad 标记全无），但页面文字
    仍显示 Balance N / Today X/500。顺带兼容德语字段。
    """
    try:
        text = page.locator("body").inner_text(timeout=10000)
    except Exception:
        return None, None
    m = re.search(r"(?:Balance|Guthaben)\s+(\d+)", text)
    balance = int(m.group(1)) if m else None
    m = re.search(r"Today\s+(\d+)\s*/\s*%d" % DAY_CAP, text)
    today = int(m.group(1)) if m else None
    return balance, today


# 只允许购买的品类：运行时间延长。任何其它商品（RAM/CPU/磁盘/槽位/皮肤/置顶）
# 一律拒绝下单，避免脚本把币花在非续期的地方。
ALLOWED_ITEMS = {"runtime_7d", "runtime_24h"}


def ensure_server_started(page):
    """尽力启动已停机的服务器（过期后正常是 stopped）：dashboard → Manage → Start/Starten。"""
    try:
        page.goto(f"{BASE}/dashboard", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        page.get_by_role("button", name=re.compile(r"^manage$", re.I)).first.click(timeout=8000)
        page.wait_for_timeout(6000)
        page.get_by_role("button", name=re.compile(r"^(start|starten)$", re.I)).first.click(timeout=8000)
        page.wait_for_timeout(4000)
        log("server start clicked (best-effort).")
        return True
    except Exception as exc:
        log(f"server start skipped: {type(exc).__name__}: {str(exc)[:120]}")
        try:
            page.screenshot(path="mcwh_debug_server_start.png", full_page=True)
        except Exception:
            pass
        return False


def claim_daily_by_click(page) -> bool:
    """点 coins 页的签到按钮（页面自己的 JS 知道当前部署的 action id，
    比 POST 硬编码 id 耐改版）。返回是否点到了按钮。"""
    try:
        page.goto(f"{BASE}{COINS_PAGE}", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        btn = page.get_by_role("button", name=re.compile(r"claim|签到|reward|daily", re.I)).first
        if btn.count() == 0:
            log("no claim button visible on coins page")
            return False
        btn.click(timeout=5000)
        log("claim button clicked, waiting for state change...")
        page.wait_for_timeout(4000)
        return True
    except Exception as exc:
        log(f"claim click failed: {type(exc).__name__}: {str(exc)[:140]}")
        return False


def buy(page, item_id, ids, cost_cache=None):
    """Buy one runtime extension. Refuses anything outside ALLOWED_ITEMS."""
    if item_id not in ALLOWED_ITEMS:
        log(f"::error::refusing to buy {item_id!r} - only runtime extensions are allowed")
        return False, None
    res = call_action(page, "/dashboard/shop", ids["spendCoinsAction"], [item_id])
    body = (res.get("body") or "").replace('\\"', '"')
    if res.get("status") == 200 and '"ok":false' not in body:
        m = re.search(r'"balance":\s*(\d+)', body)
        return True, (int(m.group(1)) if m else None)
    log(f"purchase {item_id} FAILED: HTTP {res.get('status')} {body[:220]}")
    return False, None


def main():
    email = os.environ.get("MCWH_EMAIL", "").strip()
    password = os.environ.get("MCWH_PASSWORD", "")
    max_minutes = min(330.0, max(0.0, float(os.environ.get("MCWH_AFK_MAX_MINUTES", DEFAULT_MAX_MINUTES))))
    buy_at = int(os.environ.get("MCWH_BUY_7D_AT", "500"))
    afk_enabled = os.environ.get("MCWH_AFK_ENABLED", "true").strip().lower() in ("1", "true", "yes")
    if not email or not password:
        log("Missing MCWH_EMAIL / MCWH_PASSWORD.")
        return 2

    log(f"proxy: {os.environ.get('MCWH_PROXY') or '(none - datacenter IP, AFK will NOT credit)'}")
    pw, browser, page = open_session(BASE)
    try:
        sign_in(page, BASE, email, password)
        log("signed in.")
        ids = discover_action_ids(page)

        page.goto(f"{BASE}{COINS_PAGE}", wait_until="domcontentloaded")
        st = read_state(page)
        log(f"state: {json.dumps(st, ensure_ascii=False)}")
        before = st.get("balance")
        if before is None:
            log("could not read balance; aborting.")
            return 1

        # ---------- 1. daily login ----------
        if st.get("claimed") is True:
            log("daily login already claimed today.")
        else:
            clicked = claim_daily_by_click(page)
            if not clicked:
                log("falling back to POST claim...")
                res = call_action(page, COINS_PAGE, ids["claimDailyLoginAction"], [])
                if res.get("status") == 200:
                    log("claim POST returned 200 (verifying via state).")
                else:
                    log(f"daily claim failed: HTTP {res.get('status')} body={(res.get('body') or '')[:160]!r}")
            page.reload(wait_until="domcontentloaded")
            st = read_state(page)

        claim_verified = st.get("claimed") is True
        if claim_verified:
            log("✅ 今日签到已核验")
        else:
            log("::error::无法确认今日签到成功")
        balance = st.get("balance", before)
        log(f"balance after daily: {balance}")
        if balance < buy_at:
            reward = st.get("daily_reward") or 0
            if reward > 0:
                import math
                log(f"估算：当前每日奖励 {reward} 币，约 {math.ceil((buy_at - balance) / reward)} 天后可买 7 天"
                    "（连签递增只会更快）")

        # ---------- 2. renew at 500 ----------
        bought = None
        stopgap_bought = False
        import datetime as _dt
        try:
            expiry = _dt.datetime.fromisoformat(st["runtime_expires"].replace("Z", "+00:00"))
            hours_to_expiry = (expiry - _dt.datetime.now(_dt.timezone.utc)).total_seconds() / 3600
        except (KeyError, ValueError, TypeError):
            hours_to_expiry = None
        if balance >= buy_at and st.get("runtime_7d_locked") is False and hours_to_expiry is not None and hours_to_expiry <= 48:
            log(f"balance {balance} >= {buy_at}: buying 7 days extra runtime...")
            ok, bal = buy(page, "runtime_7d", ids)
            if ok:
                bought = bal if bal is not None else "?"
                log(f"bought runtime_7d OK, balance now {bought}")
                ensure_server_started(page)
            page.reload(wait_until="domcontentloaded")
            st = read_state(page)
            balance = st.get("balance", balance)
        elif balance >= buy_at:
            log(f"7d renewal skipped: expiry hours={hours_to_expiry}, locked={st.get('runtime_7d_locked')}; only renew within 48h when unlocked.")
        elif st.get("runtime_7d_locked"):
            log("a 7d runtime boost is already active; not buying again.")
        else:
            need = buy_at - balance
            log(f"balance {balance} < {buy_at}; need {need} more coins before renewing.")
            # 保命兜底：运行时间快耗尽又攒不到 500 时，先买 24h 续命（100 币），
            # 否则服务器到期会被停用，届时连签到和挂机都做不了。
            stopgap = os.environ.get("MCWH_BUY_24H_STOPGAP", "0").strip() == "1"
            exp = st.get("runtime_expires")
            if stopgap and exp and balance >= 100:
                import datetime as _dt
                try:
                    t = _dt.datetime.fromisoformat(exp.replace("Z", "+00:00"))
                    hours_left = (t - _dt.datetime.now(_dt.timezone.utc)).total_seconds() / 3600
                except Exception:
                    hours_left = 999
                if hours_left < 12:
                    log(f"runtime expires in {hours_left:.1f}h and balance<{buy_at}: buying 24h stopgap")
                    ok24, bal24 = buy(page, "runtime_24h", ids)
                    if ok24:
                        stopgap_bought = True
                        log(f"bought runtime_24h OK, balance now {bal24 if bal24 is not None else '?'}"
                            "；本轮稍后会探测 AFK 是否随 runtime 恢复")
                    page.reload(wait_until="domcontentloaded")
                    st = read_state(page)
                    balance = st.get("balance", balance)
            elif exp and balance >= 100:
                log("跳过 24h 续命（未开 MCWH_BUY_24H_STOPGAP；买它会抽干攒向 500 的余额），专心攒 7 天")

        exp = st.get("runtime_expires")
        if exp:
            log(f"runtime expires at {exp}")
            if buy_at - balance > 0:
                log("::warning::余额不足 500，未续期；运行时间耗尽后服务器会被停用")

        # ---------- 3. 赚币入口检查（AFK 页 2026-11-26 被站点下线） ----------
        afk_ok = True
        if afk_enabled:
            try:
                page.goto(f"{BASE}{AFK_PAGE}", wait_until="domcontentloaded")
                page.wait_for_timeout(6000)
            except Exception as exc:
                log(f"afk nav failed: {type(exc).__name__}")
            if "/dashboard/afk" not in page.url:
                log(f"AFK 页已下线（重定向到 {page.url}），收入只剩每日签到；若站点恢复挂机页会自动重新挂")
                if stopgap_bought:
                    log("::warning::刚买完 24h 但 AFK 页仍未恢复——该入口连过期账号的门都进不去，"
                        "请把 MCWH_BUY_24H_STOPGAP 改回 0 专心攒 500")
            else:
                log("AFK 页回来了！挂机开跑（标签页开着即计币）")
                deadline = time.time() + max_minutes * 60
                earned, why, max_ad = farm(page, deadline)
                log(f"AFK earned this run: +{earned} (exit: {why}, ad markers seen: {max_ad})")
                if why != "day-cap" and (why in ("nav-failed", "no-balance-readout", "no-credit") or earned <= 0):
                    log(f"::error::AFK did not show verified credit growth (ad markers seen in page: {max_ad})")
                    afk_ok = False
        else:
            log("AFK farming disabled (MCWH_AFK_ENABLED=false)")

        # ---------- 4. 攒够 500 → 立刻买 7 天并启动服务器（不等下一轮 cron） ----------
        st = read_state(page)
        balance = st.get("balance", balance)
        if bought is None and balance >= buy_at and st.get("runtime_7d_locked") is False:
            log(f"post-farm balance {balance} >= {buy_at}: buying 7 days runtime...")
            ok, bal = buy(page, "runtime_7d", ids)
            if ok:
                bought = bal if bal is not None else "?"
                log(f"bought runtime_7d OK, balance now {bought}")
                ensure_server_started(page)
            else:
                log("::warning::post-farm buy failed; AutoRenew patrol will retry in ≤6h")
            page.reload(wait_until="domcontentloaded")
            st = read_state(page)
            balance = st.get("balance", balance)

        # ---------- 5. 证据 dump：coins/shop 页文字（站点再改版能第一眼看出新赚币入口/价格） ----------
        for path in (COINS_PAGE, "/dashboard/shop"):
            try:
                page.goto(f"{BASE}{path}", wait_until="domcontentloaded")
                page.wait_for_timeout(4000)
                txt = page.locator("body").inner_text(timeout=10000)
                log(f"---- {path} 页面文字 ----")
                log(txt[:2400])
                # 链接清单：AFK 入口若搬家，新地址会出现在这里（2026-11-26 AFK
                # 页被下线后唯一的线索来源）。
                try:
                    links = page.evaluate(
                        "async()=>Array.from(document.querySelectorAll('a[href]'))"
                        ".map(a=>(a.getAttribute('href')||'')+' :: '+(a.textContent||'').trim().slice(0,60))"
                        ".slice(0,60)")
                    log(f"---- {path} links ({len(links)}) ----")
                    for l in links:
                        log("  " + str(l))
                except Exception as exc:
                    log(f"dump {path} links failed: {type(exc).__name__}")
            except Exception as exc:
                log(f"dump {path} failed: {type(exc).__name__}")

        final = read_state(page)
        log("================ REPORT ================")
        log(f"balance {before} -> {final.get('balance')}")
        log(f"daily claimed: {final.get('claimed')}")
        log(f"7d runtime bought this run: {bought or 'no'}")
        log(f"runtime expires: {final.get('runtime_expires')}")
        return 0 if claim_verified and afk_ok else 2
    finally:
        try:
            browser.close()
            pw.stop()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())

