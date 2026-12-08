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


def req(url, method="GET", body=None, token=None, retries=3):
    data = json.dumps(body).encode() if body is not None else None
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


def main():
    if not (EMAIL and PASSWORD):
        log("::error::缺少 MODCLOUD_EMAIL/MODCLOUD_PASSWORD")
        return 1

    code, d = req(f"{API}/auth/login", "POST", {"email": EMAIL, "password": PASSWORD})
    if code != 200 or not d.get("customToken"):
        log(f"::error::登录失败 HTTP {code}: {json.dumps(d, ensure_ascii=False)[:200]}")
        return 1

    code, fb = req(
        f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key={FB_KEY}",
        "POST", {"token": d["customToken"], "returnSecureToken": True})
    if code != 200 or "idToken" not in fb:
        log(f"::error::Firebase 换 token 失败 HTTP {code}: {json.dumps(fb, ensure_ascii=False)[:200]}")
        return 1
    idt = fb["idToken"]
    log("登录成功（Firebase ID token，1h 有效）")

    code, tier = req(f"{API}/tier", token=idt)
    if code == 200:
        log(f"当前: tier={tier.get('tier')} expiresAt={tier.get('expiresAt')} "
            f"slot={tier.get('slotUid')} ({tier.get('slotName')})")

    code, r = req(f"{API}/renew-free", "POST", {}, token=idt)
    if code == 200:
        log(f"续期成功: {json.dumps(r, ensure_ascii=False)[:200]}")
        code, tier2 = req(f"{API}/tier", token=idt)
        if code == 200:
            log(f"复查: expiresAt={tier2.get('expiresAt')}")
        return 0
    if code == 400 and r.get("code") == "EARLY_RENEWAL_BLOCKED":
        log(f"未到续期窗口（剩余<2h才解锁）: {json.dumps(r, ensure_ascii=False)[:220]} —— 本次跳过")
        return 0
    if code == 429:
        log("限流（429），下次运行再试")
        return 0
    log(f"::error::renew-free 未按预期 HTTP {code}: {json.dumps(r, ensure_ascii=False)[:300]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
