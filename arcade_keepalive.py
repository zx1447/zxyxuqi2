#!/usr/bin/env python3
"""ArcadeServers 免费服保活。

平台规则（2026-12 实测）：免费服 30 天内不启动一次就警告、随后连世界一起删除；
删除锚点 freeDeleteAt = lastStop + 30 天，"启动一次即重置计时"。

本脚本策略：距 lastStop ≥ ARCADE_CYCLE_DAYS（默认 4 天）才做一轮
  停止（若在运行）→ 等 ARCADE_STOP_WAIT_SEC（默认 120 秒）→ 再启动。
其余日子直接跳过，避免无谓地折腾服务器。

环境变量：
  ARCADE_SESSION      必填，api.arcadeservers.com 的 as_session cookie
  ARCADE_SERVER_ID    可选；不填则自动挑列表里第一台 freeTier 服务器
  ARCADE_CYCLE_DAYS   可选，默认 4
  ARCADE_STOP_WAIT_SEC 可选，默认 120
  ARCADE_FORCE        可选，"1" 时无视间隔强制跑一轮（workflow_dispatch 测试用）

零第三方依赖，仅 urllib。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.arcadeservers.com"
ORIGIN = "https://arcadeservers.com"

SESSION = os.environ.get("ARCADE_SESSION", "").strip()
SERVER_ID = os.environ.get("ARCADE_SERVER_ID", "").strip()
CYCLE_DAYS = float(os.environ.get("ARCADE_CYCLE_DAYS", "4"))
STOP_WAIT_SEC = int(os.environ.get("ARCADE_STOP_WAIT_SEC", "120"))
FORCE = os.environ.get("ARCADE_FORCE", "").strip() in ("1", "true", "yes")

IDLE_STATUSES = {"sleeping", "stopped", "deep_sleep", "offline", "suspended"}


def die(msg):
    print(f"::error::ArcadeServers keepalive: {msg}")
    sys.exit(1)


def call(method, path, body=None, timeout=30):
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": ORIGIN,
            "Referer": ORIGIN + "/",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) keepalive",
            "Cookie": "as_session=" + SESSION,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")[:300]
        return {"ok": False, "status": e.code, "error": {"code": "http_" + str(e.code), "message": raw}}


def pick_server():
    r = call("GET", "/servers")
    if not r.get("ok"):
        die(f"服务器列表拉取失败: {r}")
    servers = r["data"]["servers"]
    if SERVER_ID:
        for s in servers:
            if s["id"] == SERVER_ID:
                return s
        die(f"ARCADE_SERVER_ID={SERVER_ID} 不在账号服务器列表里")
    free = [s for s in servers if s.get("freeTier")]
    if not free:
        die("账号下没有 freeTier 服务器")
    return free[0]


def show(s):
    from datetime import datetime, timezone

    def f(ts):
        return datetime.fromtimestamp(ts / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if ts else None

    ls = s.get("lastStop") or {}
    print(f"服务器 {s['name']} ({s['id']}) status={s['status']} ready={s.get('ready')} "
          f"freeTier={s.get('freeTier')} hostClass={s.get('hostClass')}")
    print(f"lastStop={f(ls.get('at'))} reason={ls.get('reason')} freeDeleteAt={f(s.get('freeDeleteAt'))}")


def wait_for(pred, desc, max_sec, interval=15):
    deadline = time.time() + max_sec
    while time.time() < deadline:
        r = call("GET", f"/servers/{SERVER_ID}?live=1")
        if r.get("ok"):
            s = r["data"]
            if pred(s):
                return s
            time.sleep(interval)
        else:
            time.sleep(interval)
    return None


def main():
    global SERVER_ID
    if not SESSION:
        die("缺少 ARCADE_SESSION")
    s = pick_server()
    SERVER_ID = s["id"]

    ls = (s.get("lastStop") or {}).get("at")
    print("== 当前状态 ==")
    show(s)

    status = s["status"]
    if status in ("creating", "waking", "queued"):
        print("服务器正在创建/唤醒，等它落定后再算。本轮跳过。")
        wait_for(lambda d: d["status"] not in ("creating", "waking", "queued"), "落定", 600)
        return

    if status not in IDLE_STATUSES and not ls:
        print("服务器在运行且还没有 lastStop（新建服首启），无需保活循环。本轮跳过。")
        return

    age_days = (time.time() * 1000 - ls) / 86400000 if ls else 0
    if not FORCE and ls and age_days < CYCLE_DAYS:
        print(f"距上次停止仅 {age_days:.1f} 天 < {CYCLE_DAYS} 天，本轮跳过。")
        return
    if FORCE:
        print(f"FORCE=1，无视 {age_days:.1f} 天间隔强制跑一轮。")

    # 1) 停止（只在运行时需要停）
    if status not in IDLE_STATUSES:
        print("== 步骤1: 停止 ==")
        r = call("POST", f"/servers/{SERVER_ID}/power", {"action": "stop"})
        if not r.get("ok") and r.get("error", {}).get("code") != "power_busy":
            die(f"停止请求失败: {r}")
        st = wait_for(lambda d: d["status"] in IDLE_STATUSES, "停止完成", 300)
        if not st:
            print("::warning::5 分钟内没等到停止完成，继续往下走（等下一轮再修）")
        else:
            show(st)
    else:
        print("== 步骤1: 已是休眠/停止态，跳过停止 ==")

    # 2) 等 2 分钟
    print(f"== 步骤2: 停置 {STOP_WAIT_SEC} 秒 ==")
    time.sleep(STOP_WAIT_SEC)

    # 3) 启动（power_busy 重试；绝不接受 amd_offer 付费档）
    print("== 步骤3: 启动 ==")
    started = False
    for attempt in range(1, 4):
        r = call("POST", f"/servers/{SERVER_ID}/power", {"action": "start"})
        if not r.get("ok"):
            code = r.get("error", {}).get("code")
            print(f"第 {attempt} 次启动失败: {code} {r.get('error', {}).get('message', '')[:120]}")
            if code == "power_busy":
                time.sleep(60)
                continue
            die(f"启动失败（非 busy）: {r}")
        data = r.get("data") or {}
        st = data.get("status")
        if st == "amd_offer":
            print("::warning::免费 Intel 池无货，平台让用付费 AMD（43.5 jeton/时）——按约定不自动接受，本轮放弃")
            die("amd_offer 未接受，免费池暂满；等下次定时再试")
        print(f"启动受理: {st or json.dumps(data)[:120]}")
        started = True
        break
    if not started:
        die("启动重试 3 次仍失败")

    st = wait_for(lambda d: d.get("ready") or d["status"] in IDLE_STATUSES, "启动落定", 600, interval=20)
    if not st:
        die("10 分钟内服务器没落到 ready，需人工检查")
    print("== 启动后状态 ==")
    show(st)
    if st.get("ready") or st["status"] == "active":
        print(f"::notice::保活循环完成：{st['name']} 已启动并落定，30 天删除计时已重置")
    else:
        print(f"::notice::保活循环完成：服务器回到 {st['status']}（免费服无人会自动休眠，计时同样重置）")


if __name__ == "__main__":
    main()
