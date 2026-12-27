#!/usr/bin/env python3
"""Renew one LismoCloud free service when one day remains in its 12-day cycle."""
import datetime as dt
import json
import os
import re
import sys

import requests
from bs4 import BeautifulSoup

BASE = 'https://lismo.cloud'
ID = os.environ.get('LISMO_SERVICE_ID', '')


def parse_service(html, target):
    matches = []
    for node in BeautifulSoup(html, 'html.parser').find_all('script'):
        script = node.string or ''
        m = re.search(r'self\.__next_f\.push\((\[.*\])\)\s*$', script, re.S)
        if not m:
            continue
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        if len(data) < 2 or not isinstance(data[1], str):
            continue
        stream = data[1]
        for x in re.finditer(r'"service"\s*:\s*\{', stream):
            try:
                obj, _ = json.JSONDecoder().raw_decode(stream[x.end()-1:])
                if isinstance(obj, dict) and obj.get('id') == target:
                    matches.append(obj)
            except ValueError:
                pass
    if len(matches) != 1:
        raise ValueError(f'Could not uniquely identify service in page ({len(matches)} matches)')
    return matches[0]


def validate(s, html, target):
    if s.get('id') != target or s.get('status') not in ('Active', 'Suspended'):
        raise ValueError('Unexpected service ID or status')
    if s.get('coinCost') != 0 or s.get('durationDays') != 12:
        raise ValueError('Plan is no longer free or the cycle length changed')
    if any(s.get(k) != 0 for k in ('addonRamMb', 'addonCpuPercent', 'addonDiskMb')):
        raise ValueError('Add-ons present or missing add-on information; refusing possible charge')
    text = ' '.join(BeautifulSoup(html, 'html.parser').get_text(' ', strip=True).split())
    if 'Renewal total Free' not in text or 'Renewals locked' in text:
        raise ValueError('Page does not confirm free renewal or renewal is locked')
    expiry = dt.datetime.fromisoformat(s['expiresAt'].replace('Z', '+00:00'))
    if not expiry.tzinfo:
        raise ValueError('Expiry timezone missing')
    return expiry


def main():
    email, password = os.environ.get('LISMO_EMAIL'), os.environ.get('LISMO_PASSWORD')
    if not email or not password or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', ID):
        raise ValueError('Missing credentials or valid service ID')
    url = f'{BASE}/client/free-service/services/{ID}'
    session = requests.Session()
    session.headers.update({'User-Agent': 'Mozilla/5.0 LismoRenew/1.0'})
    r = session.get(BASE + '/api/auth/csrf', timeout=25); r.raise_for_status()
    r = session.post(BASE + '/api/auth/callback/credentials', data={
        'csrfToken': r.json()['csrfToken'], 'identifier': email, 'password': password,
        'json': 'true', 'callbackUrl': BASE + '/client',
    }, headers={'Origin': BASE, 'Referer': BASE + '/login', 'X-Auth-Return-Redirect': '1'},
       timeout=30, allow_redirects=False)
    r.raise_for_status()
    r = session.get(BASE + '/api/auth/session', timeout=25); r.raise_for_status()
    if not r.json().get('user', {}).get('id'):
        raise ValueError('Login not confirmed')
    r = session.get(url, timeout=30); r.raise_for_status()
    if r.url.split('?', 1)[0] != url:
        raise ValueError('Unexpected redirect from service page')
    before = parse_service(r.text, ID)
    expiry = validate(before, r.text, ID)
    now = dt.datetime.now(dt.timezone.utc)
    remaining = expiry - now
    print('Service status:', before['status'], '| expiry UTC:', expiry.isoformat(), '| remaining hours:', round(remaining.total_seconds()/3600, 2))
    # A 12-day non-stacking cycle minus 24 hours means at least 11 days
    # since the previous renewal when the provider resets expiry from renewal time.
    if remaining > dt.timedelta(hours=24):
        print('Not yet 11 days into the 12-day cycle; no renewal sent.')
        return
    try:
        r = session.post(BASE + '/api/free-service/renew', json={'serviceId': ID},
                         headers={'Origin': BASE, 'Referer': url}, timeout=35)
    except requests.RequestException:
        raise RuntimeError('Renewal response unknown; inspect the service before retrying') from None
    if not r.ok:
        raise RuntimeError(f'Renewal rejected with HTTP {r.status_code}; inspect account')
    try:
        result = r.json().get('service', {})
        new_expiry = dt.datetime.fromisoformat(result['expiresAt'].replace('Z', '+00:00'))
        if result.get('id') != ID or new_expiry <= expiry:
            raise ValueError('response does not confirm a later expiry')
    except (ValueError, KeyError, TypeError):
        raise RuntimeError('Renewal response unconfirmed; inspect service before retrying') from None
    r = session.get(url, timeout=30); r.raise_for_status()
    after = parse_service(r.text, ID)
    verified = validate(after, r.text, ID)
    if verified <= expiry:
        raise RuntimeError('Renewal not independently verified')
    print('Renewal verified. Status:', after['status'], '| new expiry UTC:', verified.isoformat())


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f'ERROR: {type(e).__name__}: {e}', file=sys.stderr)
        sys.exit(1)
