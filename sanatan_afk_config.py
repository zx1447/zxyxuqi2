#!/usr/bin/env python3
"""Check the provider's public AFK availability without starting a session."""
import sys
import requests

BASE = 'https://freedash.sanatanhost.in'

def require_afk_enabled(config):
    afk = config.get('afk') if isinstance(config, dict) else None
    if not isinstance(afk, dict) or not isinstance(afk.get('enabled'), bool):
        raise RuntimeError('AFK availability unknown: provider configuration missing or invalid')
    if not afk['enabled']:
        raise RuntimeError('AFK disabled by hosting provider; no AFK session was started')
    return True

def check_public_config():
    response = requests.get(BASE + '/api/config/public', timeout=30, allow_redirects=False,
                            headers={'Accept': 'application/json'})
    if response.status_code != 200:
        raise RuntimeError(f'AFK availability check failed: HTTP {response.status_code}')
    try:
        config = response.json()
    except ValueError:
        raise RuntimeError('AFK availability unknown: provider returned invalid JSON') from None
    require_afk_enabled(config)
    print('Provider AFK is enabled', flush=True)

if __name__ == '__main__':
    try:
        check_public_config()
    except Exception as e:
        print('ERROR:', str(e) if isinstance(e, RuntimeError) else type(e).__name__, file=sys.stderr, flush=True)
        sys.exit(1)
