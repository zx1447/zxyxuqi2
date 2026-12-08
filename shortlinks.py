#!/usr/bin/env python3
"""Claim up to nine no-external-link ShortLinks per job, spaced by 40 minutes."""
import datetime as dt
import os
import math
import sys
import time
from volyx import Client, UTC


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError('transaction timestamp missing')
    parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def remaining_wait(transactions, now):
    if not isinstance(transactions, list):
        raise ValueError('transaction list missing')
    cutoff = now - dt.timedelta(minutes=40)
    times = []
    for tx in transactions:
        if not isinstance(tx, dict):
            raise ValueError('invalid transaction')
        if tx.get('type') == 'shortlink':
            times.append(parse_time(tx.get('created_at')))
    if times and max(times) > cutoff:
        return max(1, math.ceil((max(times) + dt.timedelta(minutes=40) - now).total_seconds()))
    # API only returns 40 rows; when history does not span the cooldown, fail closed.
    if len(transactions) >= 40 and min(parse_time(x.get('created_at')) for x in transactions) > cutoff:
        raise ValueError('transaction history does not cover last 40 minutes')
    return 0


def ready(transactions, now):
    return remaining_wait(transactions, now) == 0


def pick_provider(providers):
    if not isinstance(providers, list):
        raise ValueError('provider list missing')
    for p in providers:
        if not isinstance(p, dict):
            raise ValueError('invalid provider')
        if p.get('name') != 'VolyxHost Link Boost':
            continue
        used, cap = p.get('claims_used'), p.get('max_claims')
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (used, cap)):
            raise ValueError('invalid provider quota')
        if not isinstance(p.get('id'), int):
            raise ValueError('invalid provider id')
        if p.get('url_template'):
            raise RuntimeError('External link is required; stopping rather than bypassing')
        return p if used < cap else None
    raise RuntimeError('Expected provider missing; stop for review')


def run():
    email, password = os.environ.get('VOLYX_EMAIL'), os.environ.get('VOLYX_PASSWORD')
    if not email or not password:
        raise ValueError('missing VolyxHost secrets')
    c = Client()
    c.request('/api/auth/login', {'email': email, 'password': password})
    user = c.user()
    summary = c.request('/api/economy/summary')
    txs = summary.get('transactions')
    wait = remaining_wait(txs, dt.datetime.now(UTC))
    if wait:
        print(f'Last ShortLink is too recent; wait {wait}s', flush=True)
        return ('wait', wait)
    p = pick_provider(summary.get('providers'))
    if p is None:
        print('Provider quota exhausted; stop', flush=True)
        return ('capped', 0)
    ids = {t.get('id') for t in txs}
    print(f"Provider {p['name']}: {p['claims_used']}/{p['max_claims']} used; balance {user['credits']}", flush=True)
    start = c.request('/api/economy/shortlinks/start', {'provider_id': p['id']})
    if start.get('external_url'):
        raise RuntimeError('External verification required; do not bypass')
    token = start.get('token')
    if not isinstance(token, str) or not token:
        raise ValueError('start response missing verification token')
    # UI itself requires a ten-second countdown before the claim button is enabled.
    time.sleep(11)
    result = c.request('/api/economy/shortlinks/claim', {'token': token})
    reward = result.get('reward')
    if isinstance(reward, bool) or not isinstance(reward, (int, float)) or reward <= 0:
        raise RuntimeError('claim response did not report a reward')
    after = c.user()
    later = c.request('/api/economy/summary')
    new_transactions = [x for x in later.get('transactions', []) if x.get('id') not in ids and x.get('type') == 'shortlink' and x.get('amount') == reward]
    if not new_transactions:
        raise RuntimeError('claim not verified in transaction ledger')
    print(f"Verified ShortLink reward +{reward}; balance {user['credits']} -> {after['credits']}", flush=True)
    return ('claimed', 0)


def loop(max_claims=9, budget_seconds=345 * 60):
    deadline = time.monotonic() + budget_seconds
    count = 0
    while count < max_claims:
        if time.monotonic() >= deadline:
            print(f'Time budget reached; completed {count} claims', flush=True)
            return
        state, wait = run()
        if state == 'capped':
            print(f'Completed {count} claims before provider cap', flush=True)
            return
        if state == 'claimed':
            count += 1
            if count == max_claims:
                print(f'Completed maximum {count} claims', flush=True)
                return
            wait = 40 * 60
        elif state != 'wait' or wait <= 0:
            raise RuntimeError('unexpected loop state')
        if time.monotonic() + wait + 60 > deadline:
            print(f'Not enough job time to wait; completed {count} claims', flush=True)
            return
        print(f'Waiting {wait}s before next check ({count}/{max_claims} claims)', flush=True)
        time.sleep(wait)


if __name__ == '__main__':
    try:
        loop()
    except Exception as e:
        print(f'FAILED: {type(e).__name__}: {e}', file=sys.stderr, flush=True)
        sys.exit(1)
