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

# --- HTTP/PHP trigger attempt (instant start, independent of cron) ---
import urllib.request
SITE = 'http://maikeyy.x10.mx/'

def http_get(u):
    try:
        rq = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(rq, timeout=25) as r:
            return r.status, r.read(300).decode('utf-8', 'replace')
    except Exception as e:
        return None, f'{type(e).__name__}: {str(e)[:150]}'

st, body = http_get(SITE)
print('site root:', st, '|', body[:120].replace('\n', ' '))

NZ_PHP = b'''<?php
// x10 self-heal entry. Idempotent spawn via proc_open (PHP 7.4).
$dir = __DIR__;
header('Content-Type: text/plain; charset=utf-8');
if (!function_exists('proc_open')) { echo "proc_open DISABLED\\n"; exit; }
$pid = @trim((string)@file_get_contents($dir . '/nz_agent.pid'));
if ($pid !== '' && ctype_digit($pid)) {
    $ph = @proc_open('kill -0 ' . $pid . ' 2>/dev/null && echo yes || echo no',
        [1 => ['pipe', 'w'], 2 => ['pipe', 'w']], $pipes, $dir);
    if (is_resource($ph)) {
        $alive = trim(fgets($pipes[1])) === 'yes';
        proc_close($ph);
        if ($alive) { echo "ALREADY RUNNING pid={$pid}\\n"; exit; }
        echo "stale pid {$pid}, respawning...\\n";
    }
}
$cmd = 'cd ' . escapeshellarg($dir)
     . ' && ./nezha-agent -c config.yml >> nz_agent.log 2>&1 & echo $!';
$ph = @proc_open('sh -c ' . escapeshellarg($cmd), [1 => ['pipe', 'w']], $pipes, $dir);
if (!is_resource($ph)) { echo "proc_open FAILED\\n"; exit; }
$newpid = trim(fgets($pipes[1]));
fclose($pipes[1]);
proc_close($ph);
@file_put_contents($dir . '/nz_agent.pid', $newpid);
usleep(900000);
$ph = @proc_open('kill -0 ' . $newpid . ' 2>/dev/null && echo yes || echo no',
    [1 => ['pipe', 'w']], $pipes, $dir);
$ok = false;
if (is_resource($ph)) { $ok = trim(fgets($pipes[1])) === 'yes'; proc_close($ph); }
echo ($ok ? "spawn ok" : "spawn FAILED") . " pid={$newpid}\\n";
echo substr((string)@file_get_contents($dir . '/nz_agent.log'), -300);
'''

testphp = b'<?php echo "PHP_OK_" . PHP_VERSION . "_proc_open_" . (function_exists("proc_open") ? "Y" : "N");'
f2 = ftp_connect()
f2.storbinary('STOR ' + pub + '/nz_test.php', io.BytesIO(testphp))
print('nz_test.php uploaded')
f2.quit()

st, body = http_get(SITE + 'nz_test.php')
print('nz_test.php result:', st, '|', body[:200])
if st and body and body.startswith('PHP_OK'):
    print('>>> PHP alive, uploading nz_start.php and triggering agent NOW')
    f3 = ftp_connect()
    f3.storbinary('STOR ' + pub + '/nz_start.php', io.BytesIO(NZ_PHP))
    f3.quit()
    st, body = http_get(SITE + 'nz_start.php')
    print('nz_start.php:', st, '|', body[:400])
else:
    print('>>> PHP not executable via HTTP (site suspended) - cron route only')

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
