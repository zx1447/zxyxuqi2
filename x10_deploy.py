#!/usr/bin/env python3
"""x10 deploy: headless-DA login -> FTP upload agent+config -> DA cron idempotent
revive. Node id57 uuid 1cf35238-... is reused so the agent reattaches to the
existing panel entry. Cron command does pgrep-guarded nohup start every 20 min
(no PHP involved: x10 disables exec-family in PHP)."""
import os, sys, json, time, socket
socket.setdefaulttimeout(30)

USER = os.environ['DA_USER']; PASS = os.environ['DA_PASS']
NZ_SECRET = 'BFbvpxSlBTUugp3gDzezVKkZ22BV0CeL'
NZ_UUID = '1cf35238-5797-4015-d139-a35c652e1eda'
DOM = 'maikeyy.x10.mx'
AGENTS = [
    'https://github.com/nezhahq/agent/releases/download/v2.4.0/nezha-agent_linux_amd64.zip',
]

from playwright.sync_api import sync_playwright
from ftplib import FTP

def ftp_connect():
    last = None
    for host in ('ftp.x10hosting.com', 'x14.x10hosting.com', 'maikeyy.x10.mx'):
        try:
            f = FTP()
            f.connect(host, 21, timeout=25)
            r = f.login(USER, PASS)
            print('FTP OK', host, r)
            try:
                f.prot_p()
            except Exception:
                pass
            return f
        except Exception as e:
            last = e
            print('FTP fail', host, str(e)[:80])
    raise SystemExit(f'FTP all failed: {last}')

def ftp_list(f, path=''):
    files = []
    try:
        f.retrlines('LIST ' + path, files.append)
    except Exception as e:
        print('LIST', repr(path), 'err:', str(e)[:100])
    return files

f = ftp_connect()
print('FTP pwd:', f.pwd())
home = f.pwd()
print('--- FTP root ---')
for l in ftp_list(f): print(l[:150])
pub = 'domains/' + DOM + '/public_html'
print('--- ' + pub + ' ---')
for l in ftp_list(f, pub): print(l[:150])

# upload config + starter regardless
cfg = f'client_secret: "{NZ_SECRET}"\ndebug: true\ndisable_auto_update: true\ndisable_force_update: true\nserver: "nz.zxydk1715.dpdns.org:443"\ntls: true\nuuid: {NZ_UUID}\n'
import io
f.storbinary('STOR ' + pub + '/config.yml', io.BytesIO(cfg.encode()))
print('config.yml uploaded')

have_agent = False
for l in ftp_list(f, pub):
    if 'nezha-agent' in l and ('18' in l or '185' in l):
        have_agent = True
if not have_agent:
    import urllib.request, zipfile, gzip, io as _io
    print('agent binary missing - downloading official v2.4.0 ...')
    zipurl = AGENTS[0]
    req = urllib.request.Request(zipurl, headers={'User-Agent': 'Mozilla/5.0'})
    data = urllib.request.urlopen(req, timeout=120).read()
    print('zip bytes:', len(data))
    zf = zipfile.ZipFile(_io.BytesIO(data))
    name = [n for n in zf.namelist() if n.endswith('nezha-agent') or 'nezha-agent' in n][0]
    raw = zf.read(name)
    print('agent bytes:', len(raw))
    f.storbinary('STOR ' + pub + '/nezha-agent', _io.BytesIO(raw))
    # site exec via FTP not possible; chmod via site command
    try:
        print('SITE CHMOD:', f.sendcmd('SITE CHMOD 755 ' + pub + '/nezha-agent'))
    except Exception as e:
        print('chmod err:', e)
else:
    print('agent binary already on server')
print('--- after upload ---')
for l in ftp_list(f, pub): print(l[:150])
f.quit()

# DA login via playwright (JS challenge), then create cron job via same-origin API
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(args=['--no-sandbox'])
    ctx = b.new_context(user_agent='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36')
    pg = ctx.new_page()
    try:
        pg.goto('https://x14.x10hosting.com:2222/evo/login', wait_until='domcontentloaded', timeout=45000)
    except Exception as e:
        print('goto err:', e)
    pg.wait_for_timeout(9000)
    pg.fill('input[name=username]', USER)
    pg.fill('input[name=password]', PASS)
    pg.locator('button[type=submit]').first.click()
    pg.wait_for_timeout(10000)
    print('logged in ->', pg.title())

    real_home = '/home/' + USER
    cron_cmd = (f"cd {real_home}/domains/{DOM}/public_html && (pgrep -f 'nezha-agent -c' >/dev/null 2>&1 "
                f"|| nohup ./nezha-agent -c config.yml >> nz_agent.log 2>&1 &) ; true")
    def da_post(params):
        return pg.evaluate("""async ps => {
            const r = await fetch('/CMD_API_CRON_JOBS', {
                method: 'POST',
                body: new URLSearchParams(ps).toString(),
                headers: {'Content-Type': 'application/x-www-form-urlencoded'}
            }); return await r.text(); }""", params)
    print('CRON delete:', str(da_post({'action': 'delete', 'select0': '000'}))[:400])
    body = {
        'action': 'create', 'command': cron_cmd,
        'minute': '*/20', 'hour': '*', 'dayofmonth': '*', 'month': '*', 'dayofweek': '*',
        'date_created': '', 'json': 'yes', 'prevent_mass_deletion': '1',
    }
    print('CRON create:', str(da_post(body))[:500])
    r2 = pg.evaluate("fetch('/CMD_API_CRON_JOBS').then(r=>r.text())")
    import urllib.parse as _up
    print('CRON list:', _up.unquote(str(r2))[:500])
    print('CRON list:', str(r2)[:600])
    b.close()
print('DEPLOY DONE')
