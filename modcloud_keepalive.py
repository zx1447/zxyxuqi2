#!/usr/bin/env python3
"""modcloud（dash.modcloud.dev，API=api.modvc.org）免费套餐 24h 会话续期。

机制（2026-12-08 实测）：
  - POST /auth/login {email,password} → {success:true, customToken}
  - customToken 经 Firebase identitytoolkit signInWithCustomToken 换 ID token（1h）
  - GET  /tier → {tier, expiresAt, slotUid, ...}（免费档剩余时长）
  - POST /renew-free → 200 续期成功（+24h）；400 EARLY_RENEWAL_BLOCKED = 剩余>2h 未解锁，
    正常跳过；429 = 限流，明确报错
  - 全 HTTP 纯协议，无浏览器、无依赖
"""
import base64
import json
import math
import re
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.modvc.org"
FB_KEY = "XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"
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


def read_status(token, slot_uid):
    try:
        code, data = req(f"{API}/status", token=token, slot_uid=slot_uid)
    except Exception as e:
        log(f"::error::应用状态读取失败: {type(e).__name__}")
        return None
    if code != 200 or not isinstance(data, dict) or not isinstance(data.get("status"), str):
        log(f"::error::应用状态不可确认（HTTP {code}）")
        return None
    log(f"应用状态: {data['status']}")
    return data


def wait_for_running(token, slot_uid, timeout=120, interval=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(interval)
        data = read_status(token, slot_uid)
        if data is None:
            return False
        state = data['status'].lower()
        if state == 'running':
            log("应用已运行（状态接口确认）")
            return True
        if state in ('purged', 'deleted', 'error', 'failed'):
            log(f"::error::应用未能启动，状态={state}")
            return False
    log("::error::等待启动超时，未确认 running")
    return False


def check_status(token, slot_uid):
    if not slot_uid:
        log("::error::没有取得槽位 ID，无法检查应用状态")
        return False
    data = read_status(token, slot_uid)
    if data is None:
        return False
    status = data['status'].lower()
    if status == 'running':
        log("应用已运行（状态接口确认）")
        return True
    if status in ('starting', 'building', 'queued', 'waiting'):
        log("应用正在启动或排队，不重复发送启动请求")
        return wait_for_running(token, slot_uid)
    if status not in ('idle', 'stopped', 'offline', 'sleeping'):
        log(f"::error::未知或不安全的应用状态 {status}，不启动")
        return False
    # Never create or redeploy an empty or previously purged project.
    try:
        code, contents = req(f"{API}/files", token=token, slot_uid=slot_uid)
    except Exception as e:
        log(f"::error::无法检查项目文件: {type(e).__name__}")
        return False
    files = contents if isinstance(contents, list) else contents.get('files') if isinstance(contents, dict) else None
    if code != 200 or not isinstance(files, list) or not files:
        log(f"::error::项目文件不可确认或为空（HTTP {code}），不启动")
        return False
    payload = {'command': data.get('startCommand') or 'auto',
               'buildCommand': data.get('buildCommand') or None,
               'runtime': data.get('savedRuntime') or 'auto'}
    log(f"检测到 {len(files)} 个项目条目，尝试启动现有应用")
    try:
        code, result = req(f"{API}/start", "POST", payload, token=token, slot_uid=slot_uid)
    except Exception as e:
        # One POST only: an ambiguous response must not create duplicate operations.
        log(f"::error::启动请求结果不明: {type(e).__name__}；复查状态，不重试 POST")
        return wait_for_running(token, slot_uid)
    if not 200 <= code < 300 or not isinstance(result, dict):
        detail = result.get('code') if isinstance(result, dict) else None
        log(f"::error::启动被拒 HTTP {code} code={detail}")
        return False
    if result.get('success') is False:
        log(f"::error::站点报告启动失败 code={result.get('code')}")
        return False
    if result.get('queued'):
        log("启动请求排队中，继续检查运行状态")
    else:
        log("启动请求已受理，继续检查运行状态")
    return wait_for_running(token, slot_uid)


def parse_date(value):
    from datetime import datetime
    if not isinstance(value, str):
        raise ValueError('missing expiry')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('expiry lacks timezone')
    return result


# Aim five minutes inside the provider's two-hour window, avoiding its boundary.
TARGET_BEFORE_EXPIRY = 115 * 60
MAX_WINDOW_WAIT = 5 * 60


def renewal_plan(expires_at, now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('current time lacks timezone')
    seconds_until_target = (parse_date(expires_at) - now).total_seconds() - TARGET_BEFORE_EXPIRY
    if seconds_until_target <= 0:
        return 'due', 0
    if seconds_until_target <= MAX_WINDOW_WAIT:
        return 'wait', math.ceil(seconds_until_target)
    return 'later', 0


def renew_when_due(token, slot, tier):
    """Wait only near the window; re-read tier before any renewal POST."""
    try:
        if str(tier.get('tier', '')).lower() != 'free':
            raise ValueError('not a free tier')
        before = tier.get('expiresAt')
        plan, delay = renewal_plan(before)
        if plan == 'later':
            log('尚未接近续期窗口；不发送续期请求')
            return True
        if plan == 'wait':
            log(f'即将进入续期窗口，等待 {delay} 秒；先检查应用')
            check_status(token, slot)
            time.sleep(delay)
            code, tier = req(f"{API}/tier", token=token)
            if code != 200 or not isinstance(tier, dict) or tier.get('slotUid') != slot or str(tier.get('tier', '')).lower() != 'free':
                raise ValueError('tier/slot could not be confirmed after wait')
            before = tier.get('expiresAt')
            plan, _ = renewal_plan(before)
            if plan != 'due':
                log('复查发现到期时间或窗口已变化；本次不续期')
                return True
        log('已进入续期窗口，尝试一次免费续期')
        code, result = req(f"{API}/renew-free", "POST", {}, token=token, slot_uid=slot)
        if code == 200 and isinstance(result, dict) and result.get('success') is True:
            code2, after = req(f"{API}/tier", token=token, slot_uid=slot)
            if code2 == 200 and isinstance(after, dict) and parse_date(after.get('expiresAt')) > parse_date(before):
                log(f"续期验证成功: expiresAt {before} -> {after['expiresAt']}")
                return True
            log('::error::无法验证续期后的到期时间是否延长')
            return False
        if code == 400 and isinstance(result, dict) and result.get('code') == 'EARLY_RENEWAL_BLOCKED':
            log('服务端判定尚未到续期窗口；等待下一次检查')
            return True
        detail = result.get('code') if isinstance(result, dict) else None
        log(f'::error::续期失败或结果未知 HTTP {code} code={detail}')
        return False
    except Exception as e:
        log(f'::error::续期检查失败或结果未知: {type(e).__name__}')
        return False


DYNAMIC_MARKER = '# MODCLOUD_DYNAMIC_CRON'
GH_REPOSITORY = 'zx1447/zxyxuqi2'
GH_WORKFLOW_PATH = '.github/workflows/modcloud_keepalive.yml'


def target_cron(expires_at, now=None):
    """Schedule daily UTC target; four-hour fallback remains independently active."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('current time lacks timezone')
    target = parse_date(expires_at).astimezone(timezone.utc) - timedelta(seconds=TARGET_BEFORE_EXPIRY)
    if target <= now + timedelta(minutes=1):
        target = now + timedelta(minutes=30)
    if target.second or target.microsecond:
        target = target.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return f'{target.minute} {target.hour} * * *'


def rewrite_dynamic_cron(content, cron):
    if not re.fullmatch(r'(?:[0-9]|[1-5][0-9]) (?:[0-9]|1[0-9]|2[0-3]) \* \* \*', cron):
        raise ValueError('invalid dynamic cron')
    pattern = r"(?m)^(\s*- cron: ')[^'\n]+(' +# MODCLOUD_DYNAMIC_CRON\s*)$"
    result, n = re.subn(pattern, lambda m: m.group(1) + cron + m.group(2), content)
    if n != 1:
        raise ValueError('dynamic marker missing or ambiguous')
    if "cron: '13 */4 * * *'" not in result:
        raise ValueError('four-hour fallback missing')
    return result


def update_dynamic_schedule(expires_at):
    """Update only the marked cron in the fixed main-branch workflow file."""
    token = os.environ.get('MODCLOUD_GH_TOKEN', '')
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    if not token or repo.lower() != GH_REPOSITORY.lower():
        log('::error::动态调度缺少仓库令牌或仓库不匹配')
        return False
    url = f'https://api.github.com/repos/{GH_REPOSITORY}/contents/{GH_WORKFLOW_PATH}'
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
               'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'ModCloud-scheduler'}
    try:
        cron = target_cron(expires_at)
        request = urllib.request.Request(url + '?ref=main', headers=headers)
        with urllib.request.urlopen(request, timeout=25) as response:
            info = json.load(response)
        if info.get('encoding') != 'base64' or not info.get('sha') or info.get('path') != GH_WORKFLOW_PATH:
            raise ValueError('unexpected workflow response')
        text = base64.b64decode(info['content']).decode('utf-8')
        updated = rewrite_dynamic_cron(text, cron)
        if updated == text:
            log(f'动态续期检查时间已是 UTC {cron}，无需修改')
            return True
        payload = json.dumps({'message':'Adjust ModCloud expiry-aware schedule [skip ci]',
                              'content':base64.b64encode(updated.encode()).decode(),
                              'sha':info['sha'],'branch':'main'}).encode()
        request = urllib.request.Request(url, data=payload, method='PUT', headers={**headers, 'Content-Type':'application/json'})
        with urllib.request.urlopen(request, timeout=25) as response:
            if response.status not in (200, 201):
                raise ValueError('workflow update rejected')
        log(f'已安排动态续期检查 UTC {cron}；四小时检查保留')
        return True
    except Exception as e:
        log(f'::error::无法更新动态续期检查: {type(e).__name__}；四小时检查保留')
        return False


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
    renewal_ok = renew_when_due(idt, slot, tier)
    # Check/start even if the renewal was skipped or failed.
    status_ok = check_status(idt, slot)
    scheduling_ok = True
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        # Re-read after renewal: the due time may have changed in this run.
        try:
            code, latest = req(f"{API}/tier", token=idt)
            if code != 200 or not isinstance(latest, dict) or latest.get('slotUid') != slot or str(latest.get('tier','')).lower() != 'free':
                raise ValueError('updated tier cannot be confirmed')
            scheduling_ok = update_dynamic_schedule(latest.get('expiresAt'))
        except Exception as e:
            log(f'::error::无法安排动态检查: {type(e).__name__}；四小时检查保留')
            scheduling_ok = False
    return 0 if renewal_ok and status_ok and scheduling_ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"::error::任务未完成: {type(e).__name__}")
        sys.exit(1)
