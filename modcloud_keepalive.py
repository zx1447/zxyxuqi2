#!/usr/bin/env python3
"""modcloud（dash.modcloud.dev，API=api.modvc.org）免费套餐 24h 会话续期。

机制（2026-12-08 实测）：
  - POST /auth/login {email,password} → {success:true, customToken}
  - customToken 经 Firebase identitytoolkit signInWithCustomToken 换 ID token（1h）
  - GET  /tier → {tier, expiresAt, slotUid, ...}（免费档剩余时长）
  - POST /renew-free → 200 续期成功（+24h）；400 EARLY_RENEWAL_BLOCKED = 剩余>2h 未解锁，
    正常跳过；429 = 限流，跳过下次再试
  - 全 HTTP 纯协议，无浏览器、无依赖
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.modvc.org"
FB_KEY = "AIzaSyBONYuQnDHiL-4-sN_dwRx--ozyJhZj4qY"
ORIGIN = "https://dash.modcloud.dev"
EMAIL = os.environ.get("MODCLOUD_EMAIL", "")
PASSWORD = os.environ.get("MODCLOUD_PASSWORD", "")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36")


def log(*a):
    print(*a, flush=True)


def req(url, method="GET", body=None, token=None, retries=3, slot_uid=None):
    data = json.dumps(body).encode() if body is not None else None
    # A POST may have completed even if its response is lost; do not blindly repeat it.
    if method != "GET":
        retries = 1
    last = None
    for i in range(retries):
        headers = {
            "User-Agent": UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": ORIGIN,
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if slot_uid:
            headers["x-slot-id"] = slot_uid
        r = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                raw = resp.read().decode("utf-8", "replace")
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                return e.code, (json.loads(raw) if raw else {})
            except Exception:  # noqa: BLE001
                return e.code, {"raw": raw[:300]}
        except Exception as e:  # noqa: BLE001
            last = e
            log(f"  [网络重试 {i + 1}/{retries}] {type(e).__name__}: {e}")
            time.sleep(2 + i * 2)
    raise last


def check_status(token, slot_uid):
    if not slot_uid:
        log("::error::没有取得槽位 ID，无法检查应用状态")
        return False
    try:
        code, data = req(f"{API}/status", token=token, slot_uid=slot_uid)
    except Exception as e:
        log(f"::error::应用状态读取失败: {type(e).__name__}")
        return False
    if code != 200 or not isinstance(data, dict) or not isinstance(data.get("status"), str):
        log(f"::error::应用状态不可确认（HTTP {code}）")
        return False
    status = data["status"]
    log(f"应用状态: {status}")
    if status.lower() == "running":
        log("应用已运行（状态接口确认）")
        return True
    log("::warning::应用未确认运行；仅检查状态，不启动或修改项目")
    return False


def parse_date(value):
    from datetime import datetime
    if not isinstance(value, str):
        raise ValueError('missing expiry')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('expiry lacks timezone')
    return result


def main():
    if not (EMAIL and PASSWORD):
        log("::error::缺少 MODCLOUD_EMAIL/MODCLOUD_PASSWORD")
        return 1
    code, d = req(f"{API}/auth/login", "POST", {"email": EMAIL, "password": PASSWORD})
    if code != 200 or not d.get("customToken"):
        log(f"::error::登录失败 HTTP {code}")
        return 1
    code, fb = req(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key={FB_KEY}",
                   "POST", {"token": d["customToken"], "returnSecureToken": True})
    if code != 200 or "idToken" not in fb:
        log(f"::error::Firebase 换 token 失败 HTTP {code}")
        return 1
    idt = fb["idToken"]
    log("登录成功")
    code, tier = req(f"{API}/tier", token=idt)
    if code != 200 or not isinstance(tier, dict) or not tier.get("slotUid"):
        log(f"::error::无法读取槽位和到期信息 HTTP {code}")
        return 1
    slot = tier["slotUid"]
    before = tier.get("expiresAt")
    log(f"当前: tier={tier.get('tier')} expiresAt={before} slot={slot} ({tier.get('slotName')})")
    renewal_ok = False
    try:
        code, result = req(f"{API}/renew-free", "POST", {}, token=idt, slot_uid=slot)
        if code == 200 and result.get("success") is True:
            code2, after = req(f"{API}/tier", token=idt, slot_uid=slot)
            if code2 == 200 and parse_date(after.get("expiresAt")) > parse_date(before):
                log(f"续期验证成功: expiresAt {before} -> {after['expiresAt']}")
                renewal_ok = True
            else:
                log("::error::无法验证续期后的到期时间是否延长")
        elif code == 400 and result.get("code") == "EARLY_RENEWAL_BLOCKED":
            log("未到续期窗口，本次跳过续期")
            renewal_ok = True
        else:
            log(f"::error::续期失败或结果未知 HTTP {code} code={result.get('code')}")
    except Exception as e:
        log(f"::error::续期失败或结果未知: {type(e).__name__}")
    # Check even if the renewal was skipped or failed.
    status_ok = check_status(idt, slot)
    return 0 if renewal_ok and status_ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"::error::任务未完成: {type(e).__name__}")
        sys.exit(1)
