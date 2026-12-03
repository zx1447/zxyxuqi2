#!/usr/bin/env python3
"""Every four hours, inspect GemHost servers and start only those offline."""
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = 'https://panel.gemhost.pl'
TIMEOUT = 25
USER_AGENT = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36'


class Client:
    def __init__(self):
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def csrf(self):
        return next((c.value for c in self.cookies if c.name == 'gemhost_csrf'), '')

    def call(self, path, method='GET', data=None):
        headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json',
                   'Content-Type': 'application/json', 'Origin': BASE, 'Referer': BASE + '/'}
        body = None if data is None else json.dumps(data).encode()
        if method == 'POST' and path != '/api/auth/login':
            token = self.csrf()
            if not token: raise RuntimeError('Missing CSRF token; refusing power action')
            headers['X-CSRF-Token'] = token
        request = urllib.request.Request(BASE + path, headers=headers, data=body, method=method)
        try:
            with self.opener.open(request, timeout=TIMEOUT) as r:
                u = urllib.parse.urlparse(r.geturl())
                if u.scheme != 'https' or u.hostname != 'panel.gemhost.pl':
                    raise RuntimeError('Unexpected response origin')
                raw = r.read()
                status = r.status
        except urllib.error.HTTPError as e:
            status = e.code
            raw = e.read()
        try: obj = json.loads(raw) if raw else {}
        except (ValueError, UnicodeDecodeError): obj = {}
        if not isinstance(obj, dict): raise RuntimeError('Unexpected API response')
        return status, obj

    def login(self):
        email, password = os.getenv('GEMHOST_EMAIL'), os.getenv('GEMHOST_PASSWORD')
        if not email or not password: raise RuntimeError('Missing GEMHOST_EMAIL or GEMHOST_PASSWORD')
        status, _ = self.call('/api/auth/login', 'POST', {'email': email, 'password': password})
        if status != 200 or not any(c.name == 'gemhost_access' for c in self.cookies) or not self.csrf():
            raise RuntimeError('Login failed or required cookies missing (HTTP ' + str(status) + ')')
        print('Login successful; session stays in memory', flush=True)

    def servers(self):
        status, body = self.call('/api/servers/list')
        if status != 200 or not isinstance(body.get('servers'), list):
            raise RuntimeError('Server list unavailable (HTTP ' + str(status) + ')')
        if not body['servers']: raise RuntimeError('No servers returned; refusing to report success')
        return body['servers']

    def status(self, sid):
        status, body = self.call('/api/servers/' + sid + '/status')
        if status != 200 or not isinstance(body.get('status'), str):
            raise RuntimeError('Server status unavailable (HTTP ' + str(status) + ')')
        return body

    def start(self, sid):
        # Never replay a potentially non-idempotent power request on a timeout.
        return self.call('/api/servers/' + sid + '/power', 'POST', {'action':'start'})


def describe(sid, d):
    session = d.get('free_session') or {}
    rem = session.get('remaining_ms')
    minutes = round(rem / 60000, 1) if isinstance(rem, (float, int)) and not isinstance(rem, bool) else None
    print('SERVER', sid, 'state', d.get('status'), 'suspended', d.get('is_suspended'),
          'free_session_end', session.get('ends_at'), 'remaining_minutes', minutes, flush=True)


def wait_running(client, sid, seconds=150):
    end = time.monotonic() + seconds
    last = None
    while time.monotonic() < end:
        time.sleep(6)
        data = client.status(sid); last = data['status'].lower(); describe(sid, data)
        if data.get('is_suspended'): raise RuntimeError('Server suspended while waiting')
        if last == 'running': return
        if last not in ('starting', 'offline'): break
    raise RuntimeError('Running not confirmed; last state=' + str(last))


def process(client, sid):
    data = client.status(sid); describe(sid, data)
    state = data['status'].lower()
    if data.get('is_suspended'):
        raise RuntimeError('Suspended; no power action')
    if state == 'running':
        print('Already running; no power action', flush=True); return
    if state == 'starting':
        print('Already starting; wait without sending another start', flush=True)
        wait_running(client, sid); return
    if state != 'offline':
        raise RuntimeError('Not confirmed offline (' + state + '); no power action')
    try:
        code, result = client.start(sid)
        print('Start HTTP', code, 'result code', result.get('code'), flush=True)
        if not 200 <= code < 300:
            raise RuntimeError('Start request rejected (HTTP ' + str(code) + ', code ' + str(result.get('code')) + ')')
    except (urllib.error.URLError, TimeoutError):
        print('Start outcome uncertain; checking state without replaying', flush=True)
    wait_running(client, sid)
    print('Start verified running', flush=True)


def run(client):
    client.login()
    servers = client.servers(); print('Servers found', len(servers), flush=True)
    failed = []
    for row in servers:
        sid = str(row.get('id', '')) if isinstance(row, dict) else ''
        if not sid.isdigit():
            failed.append('Invalid server id'); continue
        try: process(client, sid)
        except Exception as e:
            print('SERVER ERROR', sid, type(e).__name__, str(e)[:250], flush=True)
            failed.append(sid)
    if failed: raise RuntimeError('Failed to verify servers: ' + ','.join(failed))


def main():
    try:
        run(Client());print('GemHost check completed', flush=True);return 0
    except Exception as e:
        print('GemHost check failed', type(e).__name__, str(e)[:250], flush=True);return 1

if __name__ == '__main__': sys.exit(main())
