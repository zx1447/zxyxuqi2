#!/usr/bin/env python3
"""VolyxHost daily check-in and bounded AFK; no POST retries or proxy."""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
import http.cookiejar

BASE = 'https://claim.volyxhost.com'
UTC = dt.timezone.utc


def daily_due(value, now):
    if value is None:
        return True
    if not isinstance(value, str):
        raise ValueError('invalid last_daily_at')
    last = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if last.tzinfo is None:
        raise ValueError('last_daily_at lacks timezone')
    return now >= last + dt.timedelta(hours=24, seconds=30)


def usage(summary):
    e = summary.get('economy')
    if not isinstance(e, dict):
        raise ValueError('missing economy summary')
    used, limit, rate = (e.get(k) for k in ('afk_today_mins', 'afk_daily_limit_mins', 'afk_credits_per_min'))
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in (used, limit, rate)):
        raise ValueError('invalid AFK limits')
    if used < 0 or limit < 0 or rate <= 0 or used > limit:
        raise ValueError('invalid AFK values')
    return used, limit, rate


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(self, path, data=None):
        body = json.dumps(data).encode() if data is not None else None
        last = None
        for attempt in range(3):
            req = urllib.request.Request(BASE + path, data=body, headers={'Accept': 'application/json', 'Content-Type': 'application/json', 'Origin': BASE, 'Referer': BASE + '/afk', 'User-Agent': 'Mozilla/5.0'})
            try:
                with self.opener.open(req, timeout=40) as res:
                    result = json.loads(res.read())
                if not isinstance(result, dict):
                    raise ValueError('unexpected response')
                return result
            except urllib.error.HTTPError as e:
                # Do not print error bodies: they may contain personal data or challenges.
                # 5xx/429 are server-side blips (seen: 502 on login, 2026-12-08); retry them.
                if e.code in (408, 429, 500, 502, 503, 504) and attempt < 2:
                    last = RuntimeError(f'{path}: HTTP {e.code}')
                    time.sleep(10 * (attempt + 1))
                    continue
                raise RuntimeError(f'{path}: HTTP {e.code}') from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                # Transient network failure (seen: read timeout at AFK tick 157/180,
                # 2026-12-08). Retry; never let one blip kill a multi-hour AFK run.
                last = e
                if attempt < 2:
                    time.sleep(10 * (attempt + 1))
        raise RuntimeError(f'{path}: failed after retries: {type(last).__name__}') from last

    def user(self):
        obj = self.request('/api/auth/me').get('user')
        if not isinstance(obj, dict) or 'credits' not in obj or 'last_daily_at' not in obj:
            raise ValueError('incomplete account response')
        return obj


def run(ticks):
    if not 0 <= ticks <= 180:
        raise ValueError('tick count must be 0–180')
    email, password = os.environ.get('VOLYX_EMAIL'), os.environ.get('VOLYX_PASSWORD')
    if not email or not password:
        raise ValueError('missing VolyxHost secrets')
    c = Client()
    c.request('/api/auth/login', {'email': email, 'password': password})
    user = c.user()
    balance = user['credits']
    print(f'Login OK; balance {balance}', flush=True)
    if daily_due(user['last_daily_at'], dt.datetime.now(UTC)):
        res = c.request('/api/economy/daily', {})
        actual = c.user()
        if not isinstance(res.get('reward'), (int, float)) or actual.get('last_daily_at') == user['last_daily_at']:
            raise RuntimeError('daily claim not verified')
        print(f"Daily claimed {res['reward']}; balance {balance} -> {actual['credits']}", flush=True)
    else:
        print('Daily reward not yet due; skipped', flush=True)
    started = time.monotonic()
    for i in range(ticks):
        if time.monotonic() - started > 202 * 60:
            raise RuntimeError("AFK time budget exhausted before reaching requested ticks")
        summary = c.request('/api/economy/summary')
        used, limit, rate = usage(summary)
        print(f'AFK today {used}/{limit} min; rate {rate}/min', flush=True)
        if used >= limit:
            print('Daily cap reached; stop', flush=True)
            break
        # The page itself waits one minute before its first tick.
        time.sleep(61)
        # Another session may have consumed the remaining daily quota while we slept.
        used, limit, rate = usage(c.request('/api/economy/summary'))
        if used >= limit:
            print('Daily cap reached during wait; stop', flush=True)
            break
        before = c.user()['credits']
        result = c.request('/api/economy/afk/tick', {})
        after = c.user()['credits']
        newused, earned = result.get('afk_today_mins'), result.get('earned')
        if not isinstance(earned, (int, float)) or earned <= 0 or not isinstance(newused, (int, float)) or newused <= used:
            raise RuntimeError('AFK reward/usage not verified')
        print(f'Tick {i+1}: earned {earned}, balance {before} -> {after}, today {newused}/{result.get("afk_daily_limit_mins")}', flush=True)
        if after < before + earned:
            print('Warning: balance increase differs; other charges may have occurred', flush=True)
    print('Finished without chaining', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--ticks', type=int, default=180)
    args = parser.parse_args()
    try:
        run(args.ticks)
    except Exception as e:
        print(f'FAILED: {type(e).__name__}: {e}', file=sys.stderr, flush=True)
        sys.exit(1)
