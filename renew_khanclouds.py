#!/usr/bin/env python3
"""Renew one designated Khan Clouds service only after a zero-cost preview."""
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urlparse

import requests

BASE = 'https://dashboard.khanclouds.net'

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.page = None
    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if 'data-page' in d:
            self.page = json.loads(d['data-page'])

def page(response):
    response.raise_for_status()
    p = PageParser()
    p.feed(response.text)
    if p.page is None:
        raise RuntimeError('Expected panel page missing; login or verification may be required')
    return p.page

def dt(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(timezone.utc)

def is_zero(value):
    try:
        if value is None or isinstance(value, bool):
            return False
        v = Decimal(str(value))
        return v.is_finite() and v == 0
    except (InvalidOperation, ValueError):
        return False

def verify_zero_preview(preview, service):
    if not all(is_zero(preview.get(k)) for k in ('price', 'subtotal', 'setup_fee')):
        raise RuntimeError('Renewal price is nonzero or unknown')
    tax = preview.get('tax_preview')
    if tax not in (None, {}) and not is_zero(tax):
        raise RuntimeError('Tax preview is nonzero or ambiguous')
    if tax in (None, {}) and service.get('product', {}).get('is_taxable') is not False:
        raise RuntimeError('Tax status is unknown')
    if preview.get('billing_cycle') != 'monthly':
        raise RuntimeError('Unexpected billing cycle')

def next_renewal(service):
    last_renewed = service.get('last_renewed')
    if not last_renewed:
        raise RuntimeError('Last renewal time is unavailable; cannot enforce 24-day interval')
    return dt(last_renewed) + timedelta(days=24)

def run():
    email, password, sid = (os.getenv(k, '').strip() for k in ('KHAN_EMAIL', 'KHAN_PASSWORD', 'KHAN_SERVICE_ID'))
    if not email or not password or not sid.isdigit():
        raise RuntimeError('Set KHAN_EMAIL, KHAN_PASSWORD and numeric KHAN_SERVICE_ID')
    session = requests.Session()
    login_page = page(session.get(BASE + '/login', timeout=30))
    token = login_page['props']['csrf_token']
    resp = session.post(BASE + '/login', data={'email': email, 'password': password, 'remember': '0', '_token': token}, headers={'Referer': BASE + '/login'}, timeout=30)
    signed_in = page(resp)
    if not (signed_in.get('props', {}).get('auth') or {}).get('user'):
        raise RuntimeError('Login failed or additional verification required')
    management = page(session.get(f'{BASE}/service/{sid}/manage', timeout=30))
    props = management['props']
    service = props.get('service') or {}
    head = props.get('serviceHeader') or {}
    if str(service.get('id')) != sid or not head.get('is_owner'):
        raise RuntimeError('Service identity or ownership could not be confirmed')
    old = dt(service['due_date'])
    next_time = next_renewal(service)
    print(f'Service {sid}: billing status={service.get("status")}, due={old.isoformat()}, next eligible={next_time.isoformat()}')
    if datetime.now(timezone.utc) < next_time:
        print('24 days have not elapsed since the last renewal; no change')
        return
    if not head.get('can_renew') or service.get('billing_cycle') != 'monthly':
        raise RuntimeError('Renewal not available or billing cycle changed')
    headers = {'X-CSRF-TOKEN': props['csrf_token'], 'Accept': 'application/json', 'Referer': f'{BASE}/service/{sid}/manage'}
    response = session.post(f'{BASE}/services/{sid}/calculate-price', json={'billing_cycle': 'monthly'}, headers=headers, timeout=30)
    response.raise_for_status()
    verify_zero_preview(response.json(), service)
    if os.getenv('KHAN_DRY_RUN', '0') == '1':
        print('Zero-cost preview confirmed; dry run, no renewal submitted')
        return
    # Never automatically retry this POST: a timeout could hide a successful renewal.
    response = session.post(f'{BASE}/services/{sid}/renew', json={'billing_cycle': 'monthly', 'payment_gateway': 'none'}, headers=headers, timeout=45)
    response.raise_for_status()
    result = response.json()
    if result.get('success') is not True:
        raise RuntimeError('Renewal was not confirmed by the service')
    check = session.get(f'{BASE}/services/{sid}/renewal-info', headers=headers, timeout=30)
    check.raise_for_status()
    renewed = check.json()['service']
    new = dt(renewed['due_date'])
    if str(renewed.get('id')) != sid or new <= old:
        raise RuntimeError('Renewal response succeeded, but due date increase was not verified')
    print(f'Renewal verified: {old.isoformat()} -> {new.isoformat()}; invoice={result.get("invoice_id")}')

if __name__ == '__main__':
    try:
        run()
    except (requests.RequestException, KeyError, ValueError, RuntimeError) as exc:
        # Avoid logging HTTP bodies, credentials or session information.
        print(f'ERROR: {type(exc).__name__}: {str(exc)[:250]}', file=sys.stderr)
        sys.exit(1)
