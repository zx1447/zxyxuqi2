#!/usr/bin/env python3
"""x10 DirectAdmin probe via headless Chromium (passes the DA JS challenge
that blocks curl). Dumps login-page structure, attempts login with secrets
passed via env, then calls CMD_API_* same-origin through the page session."""
import os, sys, json

USER = os.environ['DA_USER']
PASS = os.environ['DA_PASS']

from playwright.sync_api import sync_playwright

def dump_inputs(pg, tag):
    try:
        fields = pg.evaluate("""() => Array.from(document.querySelectorAll('input,button')).map(e => ({
            tag: e.tagName, type: e.type, name: e.name, id: e.id,
            cls: (e.className||'').toString().slice(0,50)}))""")
        print(tag, 'fields:', json.dumps(fields)[:600])
    except Exception as e:
        print(tag, 'dump err:', e)

with sync_playwright() as p:
    b = p.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36')
    pg = ctx.new_page()
    try:
        pg.goto('https://x14.x10hosting.com:2222/evo/login', wait_until='domcontentloaded', timeout=45000)
    except Exception as e:
        print('goto err:', e)
    pg.wait_for_timeout(9000)  # let the JS challenge loader pass
    print('after challenge url:', pg.url)
    print('title:', pg.title())
    dump_inputs(pg, 'login-page')

    # try common DA/Evo login selectors
    ok = False
    for sel_u, sel_p, sel_s in [
        ('input[name=username]', 'input[name=password]', 'button[type=submit]'),
        ('#login_username', '#login_password', 'button[type=submit]'),
        ('input[name=user]', 'input[name=pass]', 'input[type=submit]'),
    ]:
        try:
            if pg.locator(sel_u).count() and pg.locator(sel_p).count():
                pg.fill(sel_u, USER)
                pg.fill(sel_p, PASS)
                pg.locator(sel_s).first.click()
                print('submitted with', sel_u)
                ok = True
                break
        except Exception as e:
            print('sel fail', sel_u, str(e)[:120])
    if not ok:
        print('NO KNOWN LOGIN SELECTOR - dumping page text')
        try:
            print(pg.inner_text('body')[:800])
        except Exception:
            pass
        sys.exit(0)

    pg.wait_for_timeout(10000)
    print('after login url:', pg.url)
    print('after login title:', pg.title())
    try:
        txt = pg.inner_text('body')[:500].replace('\n', ' | ')
        print('body text:', txt)
    except Exception:
        pass
    for c in ctx.cookies():
        print('cookie:', c['name'], '=', str(c['value'])[:24])

    # same-origin API calls with the browser session
    BASE = 'https://x14.x10hosting.com:2222'
    DOM = 'maikeyy.x10.mx'
    calls = [
        'CMD_API_FILE_MANAGER?path=%2Fhome%2Faauixdsi%2Fdomains%2F' + DOM + '%2Fpublic_html',
        'CMD_API_SHOW_PHP_VERSIONS',
        'CMD_API_CRON_JOBS',
        'CMD_API_SHOW_DOMAINS',
    ]
    for q in calls:
        try:
            r = pg.evaluate("u => fetch('/' + u).then(r => r.text())", q)
            print('API', q.split('?')[0], ':', str(r)[:900])
        except Exception as e:
            print('API', q.split('?')[0], 'err:', str(e)[:150])
    b.close()
