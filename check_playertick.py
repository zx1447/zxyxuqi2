#!/usr/bin/env python3
"""Check one designated PlayerTick server and start it only if it is offline."""
import json
import os
import sys
import time
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import requests
import websocket

API = 'https://api.playertick.com'

def validate_socket_url(value, sid):
    u = urlsplit(value)
    host = u.hostname or ''
    if (u.scheme != 'wss' or not host.endswith('.playertick.com') or
        u.username is not None or u.password is not None or
        u.query or u.fragment or u.port not in (None, 443, 8443) or
        u.path != f'/servers/{sid}/ws'):
        raise ValueError('Untrusted websocket endpoint')
    return value

def read_state(ws, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        ws.settimeout(min(5, max(0.1, end - time.monotonic())))
        try:
            message = json.loads(ws.recv())
        except websocket.WebSocketTimeoutException:
            continue
        except (ValueError, TypeError):
            continue
        if not isinstance(message, dict) or message.get('event') != 'stats':
            continue  # Never print console output or arbitrary event contents.
        args = message.get('args') or []
        if isinstance(args, list) and args and isinstance(args[0], dict):
            state = args[0].get('state')
            if isinstance(state, str) and state:
                return state.lower()
    raise RuntimeError('Timed out waiting for a live server status')

def choose_action(state):
    if state == 'offline': return 'start'
    if state in ('running', 'starting', 'stopping'): return 'wait'
    raise RuntimeError('Unknown server state; no action taken')

def api_get(session, path):
    response = session.get(API + path, timeout=25, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError(f'PlayerTick API returned HTTP {response.status_code}')
    data = response.json()
    if data.get('success') is not True:
        raise RuntimeError('PlayerTick API did not confirm success')
    return data

def run():
    key = os.environ.get('PLAYERTICK_API_KEY', '').strip()
    raw_id = os.environ.get('PLAYERTICK_SERVER_ID', '').strip()
    if not key:
        raise RuntimeError('PLAYERTICK_API_KEY is missing')
    try:
        sid = str(UUID(raw_id))
    except ValueError:
        raise RuntimeError('PLAYERTICK_SERVER_ID must be a UUID') from None
    session = requests.Session()
    session.headers.update({'Authorization': 'Bearer ' + key, 'Accept': 'application/json'})
    server = api_get(session, '/user/server/' + sid).get('server') or {}
    if server.get('uuid', '').lower() != sid:
        raise RuntimeError('Server identity not verified')
    installation = server.get('status')
    print('Installation status:', installation or 'unknown')
    if server.get('transferring') or installation == 'INSTALLING':
        raise RuntimeError('Server is transferring or installing; no power action taken')
    if installation == 'INSTALL_FAILED':
        print('Warning: the panel reports an installation failure; no reinstall will be attempted')
    info = api_get(session, '/user/server/' + sid + '/websocket').get('websocket') or {}
    socket = validate_socket_url(info.get('socket', ''), sid)
    token = info.get('token')
    if not isinstance(token, str) or not token:
        raise RuntimeError('Websocket authorization missing')
    # The panel uses a short-lived websocket token; never log the socket URL.
    ws = websocket.create_connection(socket + '?' + urlencode({'token': token}), timeout=20,
                                     origin='https://playertick.com', redirect_limit=0)
    try:
        state = read_state(ws, 35)
        print('Live process state:', state)
        action = choose_action(state)
        if action == 'wait':
            print('No start requested')
            return
        if os.getenv('PLAYERTICK_DRY_RUN', '0') == '1':
            print('Dry run: offline, start not sent')
            return
        # This is the same power event as the panel Start button; no restart/stop.
        ws.send(json.dumps({'event': 'set state', 'args': ['start']}))
        print('Start requested; waiting for live running state')
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            state = read_state(ws, min(20, max(0.1, deadline - time.monotonic())))
            if state == 'running':
                print('Verified running')
                return
            if state not in ('offline', 'starting'):
                raise RuntimeError('Unexpected state after start request')
        raise RuntimeError('Start requested but running state not verified in time')
    finally:
        ws.close()

if __name__ == '__main__':
    try:
        run()
    except Exception as exc:
        # Exception messages from networking libraries can contain websocket tokens.
        if isinstance(exc, (RuntimeError, ValueError)):
            print('ERROR:', str(exc), file=sys.stderr)
        else:
            print('ERROR:', type(exc).__name__, file=sys.stderr)
        sys.exit(1)
