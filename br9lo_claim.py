#!/usr/bin/env python3
"""Br9lo daily free-credits check: no paid actions, no server actions."""
import os
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin, urlsplit
import requests
from bs4 import BeautifulSoup

BASE = 'https://client.br9lo.com'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36'
TIMEOUT = 30


def html(response):
    response.raise_for_status()
    u = urlsplit(response.url)
    if u.scheme != 'https' or u.netloc != 'client.br9lo.com':
        raise RuntimeError('Unexpected response host')
    response.encoding = 'utf-8'
    return BeautifulSoup(response.text, 'html.parser')


def get_token(form):
    node = form.find('input', attrs={'name': '_token'}) if form else None
    if not node or not node.get('value'):
        raise RuntimeError('Form CSRF token missing')
    return node['value']


def login(s, email, password):
    page = html(s.get(BASE + '/login', timeout=TIMEOUT))
    forms = [f for f in page.find_all('form') if urlsplit(urljoin(BASE, f.get('action', ''))).path == '/login']
    if len(forms) != 1:
        raise RuntimeError('Login form missing or ambiguous')
    r = s.post(BASE + '/login', data={'_token': get_token(forms[0]), 'email': email, 'password': password}, timeout=TIMEOUT)
    page = html(r)
    if urlsplit(r.url).path in ('/login', '/2fa') or page.select_one('input[name="password"]'):
        raise RuntimeError('Login failed or additional verification required')


def balance_from_page(page):
    boxes = [x for x in page.select('.info-box-content') if (label := x.select_one('.info-box-text')) and label.get_text(' ', strip=True).lower() == 'credits']
    if len(boxes) != 1 or not boxes[0].select_one('.info-box-number'):
        raise RuntimeError('Cannot determine wallet balance safely')
    raw = boxes[0].select_one('.info-box-number').get_text(' ', strip=True).replace(',', '')
    try:
        result = Decimal(raw)
    except InvalidOperation:
        raise RuntimeError('Invalid wallet balance') from None
    if not result.is_finite() or result < 0:
        raise RuntimeError('Invalid wallet balance')
    return result


def decide_claim(page, balance):
    forms = [f for f in page.find_all('form') if urlsplit(urljoin(BASE, f.get('action', ''))).path == '/renew/claim']
    disabled = [b for b in page.find_all('button', disabled=True) if 'Unlocks at' in b.get_text(' ', strip=True)]
    if not forms and disabled:
        return None
    if len(forms) != 1:
        raise RuntimeError('Unexpected claim form state')
    f = forms[0]
    dest = urlsplit(urljoin(BASE, f.get('action', '')))
    if dest.scheme != 'https' or dest.netloc != 'client.br9lo.com' or dest.path != '/renew/claim' or f.get('method', '').lower() != 'post':
        raise RuntimeError('Unexpected claim form target')
    button = f.find('button')
    label = button.get_text(' ', strip=True) if button else ''
    if not button or button.has_attr('disabled') or not re.fullmatch(r'Claim\s*\+50(?:\.00)?\s+Credits', label, re.I):
        raise RuntimeError('Unexpected free-claim button')
    if balance > Decimal('10.00'):
        print('Balance above 10; conservatively skipping claim', flush=True)
        return None
    return get_token(f)


def run(s):
    before = balance_from_page(html(s.get(BASE + '/home', timeout=TIMEOUT)))
    print('Credits before:', before, flush=True)
    page = html(s.get(BASE + '/renew', timeout=TIMEOUT))
    token = decide_claim(page, before)
    if token is None:
        print('Free claim unavailable or wallet above threshold; skipped.', flush=True)
        return
    # Exactly one POST per invocation. Never retry an uncertain claim.
    try:
        response = s.post(BASE + '/renew/claim', data={'_token': token}, timeout=TIMEOUT)
    except requests.RequestException:
        raise RuntimeError('Claim request failed or timed out; result unknown; not retrying') from None
    result = html(response)
    after = balance_from_page(html(s.get(BASE + '/home', timeout=TIMEOUT)))
    print('Credits after:', after, flush=True)
    if after <= before:
        alerts = [x.get_text(' ', strip=True) for x in result.select('.alert,[role="alert"]')]
        print('Claim did not increase wallet. Server alerts:', ' | '.join(alerts)[:300], flush=True)
        raise RuntimeError('Free claim not confirmed; no retry')
    if after - before > Decimal('50.00'):
        raise RuntimeError('Unexpected balance increase; inspect account')
    print('Free credit claim confirmed; increase:', after-before, flush=True)


def main():
    email = os.environ.get('BR9LO_EMAIL', '').strip()
    password = os.environ.get('BR9LO_PASSWORD', '')
    if not email or not password:
        raise RuntimeError('Missing Br9lo credentials')
    s = requests.Session()
    s.headers.update({'User-Agent': UA, 'Origin': BASE, 'Referer': BASE + '/login'})
    login(s, email, password)
    run(s)

if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, requests.RequestException) as exc:
        print('ERROR:', str(exc)[:300], flush=True)
        raise SystemExit(1)
