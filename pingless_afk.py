#!/usr/bin/env python3
"""PingLess AFK: UTC daily budget and cooldown, no self-dispatch."""
import json, os, re, time
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit
import requests

BASE = 'https://dash.pingless.org'
DAILY_SECONDS = 14 * 3600
COOLDOWN_SECONDS = 3600
MAX_ROUND_SECONDS = 350 * 60
SHORT_ROUND_SECONDS = 140 * 60
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36'
WORKFLOW = 'pingless_afk.yml'
STEP_NAME = 'Earn credits'

def parse_time(s):
    return datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(timezone.utc)

def compute_guard(now, intervals, requested):
    """Return safe seconds, conservative: entire GH step is charged to daily budget."""
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    used = 0.0
    last_end = None
    for start, end in intervals:
        if start > end or end > now + timedelta(minutes=2):
            raise ValueError('Invalid historical step times')
        last_end = end if last_end is None or end > last_end else last_end
        a, b = max(start, day_start), min(end, day_end, now)
        if b > a: used += (b-a).total_seconds()
    if last_end and (now-last_end).total_seconds() < COOLDOWN_SECONDS:
        return 0, used, 'cooldown has not completed'
    budget = min(requested, MAX_ROUND_SECONDS, DAILY_SECONDS-used, (day_end-now).total_seconds())
    # Time spent after this check is counted; reserve 30 seconds for shutdown/scheduling jitter.
    budget = int(budget)-30
    if budget < 60: return 0, used, 'daily budget or UTC day remaining below one minute'
    return budget, used, 'ready'

def historical_intervals():
    repo=os.environ['GITHUB_REPOSITORY']; token=os.environ['GH_TOKEN']; current=int(os.environ['GITHUB_RUN_ID'])
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo): raise RuntimeError('Invalid repository')
    gh=requests.Session();gh.headers.update({'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'})
    base='https://api.github.com/repos/'+repo
    since=(datetime.now(timezone.utc)-timedelta(days=2)).strftime('%Y-%m-%d')
    r=gh.get(base+'/actions/workflows/'+WORKFLOW+'/runs',params={'per_page':100,'created':'>='+since},timeout=30);r.raise_for_status();data=r.json()
    if data.get('total_count',0)>100: raise RuntimeError('Too many historical runs to safely enforce daily limit')
    intervals=[]
    for run in data.get('workflow_runs',[]):
        if run['id']==current: continue
        if run.get('status')!='completed':
            if run.get('status')=='in_progress': raise RuntimeError('Another AFK workflow is in progress')
            continue
        j=gh.get(base+'/actions/runs/'+str(run['id'])+'/jobs',params={'per_page':100},timeout=30);j.raise_for_status();body=j.json()
        if body.get('total_count',0)>100: raise RuntimeError('Too many jobs to safely enforce daily limit')
        for job in body.get('jobs',[]):
            for step in job.get('steps',[]):
                if step.get('name')!=STEP_NAME or not step.get('started_at'): continue
                if not step.get('completed_at'):raise RuntimeError('Previous AFK step has no completion timestamp')
                intervals.append((parse_time(step['started_at']),parse_time(step['completed_at'])))
    return intervals

def session_login():
    token=os.environ.get('PINGLESS_DISCORD_TOKEN','').strip()
    if not token:raise RuntimeError('Missing PINGLESS_DISCORD_TOKEN')
    s=requests.Session();s.headers.update({'User-Agent':UA,'Accept':'application/json, text/html;q=0.9'})
    r=s.get(BASE+'/api/auth/discord/authorize',allow_redirects=False,timeout=30);u=urlsplit(r.headers.get('location',''))
    from urllib.parse import parse_qs
    q=parse_qs(u.query)
    if u.scheme!='https' or u.hostname!='discord.com' or set(q.get('scope',[''])[0].split())!={'identify','email','guilds.join'}:raise RuntimeError('Unexpected OAuth scope or host')
    if urlsplit(q.get('redirect_uri',[''])[0]).hostname!='dash.pingless.org':raise RuntimeError('Unexpected OAuth callback')
    r=requests.post('https://discord.com/api/v9/oauth2/authorize?'+u.query,json={'permissions':'0','authorize':True,'integration_type':0,'guild_id':None,'channel_id':None,'captcha_key':None},headers={'Authorization':token,'User-Agent':UA},timeout=30)
    if r.status_code!=200:raise RuntimeError('Discord OAuth failed HTTP '+str(r.status_code))
    loc=r.json().get('location','')
    for _ in range(6):
        v=urlsplit(urljoin(BASE,loc))
        if v.scheme!='https' or v.hostname!='dash.pingless.org':raise RuntimeError('Unexpected callback host')
        r=s.get(v.geturl(),allow_redirects=False,timeout=40)
        if r.status_code not in (301,302,303,307,308):break
        loc=r.headers.get('location','')
        if not loc:raise RuntimeError('Callback redirect missing')
    if r.status_code>=400:raise RuntimeError('Callback HTTP '+str(r.status_code))
    return s

def read_status(s):
    r=s.get(BASE+'/api/client/pingless/earn/afk',allow_redirects=False,timeout=30)
    if r.status_code!=200:raise RuntimeError('AFK status HTTP '+str(r.status_code))
    d=r.json()
    if d.get('enabled') is not True:raise RuntimeError('AFK disabled or status invalid')
    return d

def run_afk_stream(connect, deadline, ws_module, clock=None, sleeper=None):
    """Reconnect normal socket drops with bounded backoff; never retry provider kicks."""
    clock = clock or time.monotonic
    sleeper = sleeper or time.sleep
    state_seen = False
    reward_seen = False
    cap_reached = False
    consecutive_failures = 0
    last_report = 0
    while clock() < deadline and not cap_reached:
        ws = None
        connected_at = clock()
        try:
            ws = connect()
            ws.settimeout(3)
            last_ping = clock()
            while clock() < deadline:
                now = clock()
                if now-last_ping >= 30:
                    ws.send(json.dumps({'type':'ping'})); last_ping = now
                try:
                    raw = ws.recv()
                except ws_module.WebSocketTimeoutException:
                    continue
                if not raw:
                    raise ws_module.WebSocketConnectionClosedException('socket closed')
                try:
                    msg = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                kind = msg.get('type')
                if kind == 'kicked':
                    raise RuntimeError('Provider actively kicked the AFK session; no reconnect')
                if kind == 'state':
                    state_seen = True
                    if clock()-last_report >= 300:
                        print('AFK state: balance',msg.get('balance'),'earned today',msg.get('earned_today'),
                              'multiplier',msg.get('multiplier'),'session seconds',msg.get('session_seconds'),flush=True)
                        last_report = clock()
                    cap = msg.get('daily_cap'); earned = msg.get('earned_today')
                    if isinstance(cap,(int,float)) and cap>0 and isinstance(earned,(int,float)) and earned>=cap:
                        print('Provider daily cap reached; stopping',flush=True)
                        cap_reached = True
                        break
                elif kind == 'reward':
                    reward_seen = True
                    consecutive_failures = 0
                    print('AFK reward: balance',msg.get('balance'),'fractional credits',msg.get('subcredit_centis'),
                          'multiplier',msg.get('multiplier'),flush=True)
        except (ws_module.WebSocketException, OSError) as exc:
            status = getattr(exc,'status_code',None)
            if isinstance(status,int) and 400 <= status < 500:
                raise RuntimeError(f'AFK WebSocket rejected HTTP {status}; no reconnect') from None
            if clock()-connected_at >= 120:
                consecutive_failures = 0
            consecutive_failures += 1
            if consecutive_failures > 5:
                raise RuntimeError('AFK connection failed repeatedly; stopping') from None
            delay = min(3 * (2 ** (consecutive_failures-1)), 30)
            print('AFK connection lost; retry',consecutive_failures,'after',delay,'seconds',flush=True)
            if deadline-clock() <= delay:
                break
            sleeper(delay)
        finally:
            if ws is not None:
                try: ws.close()
                except Exception: pass
    return state_seen, reward_seen, cap_reached

def main():
    start=datetime.now(timezone.utc); intervals=historical_intervals()
    try:
        with open(os.environ['GITHUB_EVENT_PATH'],encoding='utf-8') as f:event=json.load(f)
    except (OSError,ValueError):raise RuntimeError('Event context unavailable')
    schedule=event.get('schedule','')
    requested=SHORT_ROUND_SECONDS if schedule=='11 14 * * *' else MAX_ROUND_SECONDS
    budget,used,reason=compute_guard(start,intervals,requested)
    print('UTC daily used (conservative seconds):',round(used),'allowed seconds:',budget,'reason:',reason,flush=True)
    if budget<=0:return
    deadline=time.monotonic()+budget
    s=session_login();before=read_status(s)
    print('Before: balance',before.get('balance'),'earned today',before.get('earned_today'),'multiplier',before.get('multiplier'),'daily cap',before.get('daily_cap'),flush=True)
    cap=before.get('daily_cap');earned=before.get('earned_today')
    if isinstance(cap,(int,float)) and cap>0 and isinstance(earned,(int,float)) and earned>=cap:
        print('Provider daily cap reached; no AFK session started',flush=True);return
    import websocket
    cookies='; '.join(f'{c.name}={c.value}' for c in s.cookies if c.domain.lstrip('.') in ('dash.pingless.org','pingless.org'))
    if not cookies:raise RuntimeError('No dashboard session cookie')
    def connect():
        return websocket.create_connection('wss://dash.pingless.org/api/client/pingless/earn/afk/ws',
            cookie=cookies,origin=BASE,header=['User-Agent: '+UA],timeout=20,enable_multithread=True)
    state_seen,reward_seen,cap_reached = run_afk_stream(connect,deadline,websocket)
    if not state_seen:raise RuntimeError('No AFK state received')
    if not reward_seen and budget>=180 and not cap_reached:raise RuntimeError('No AFK reward observed during the session')
    after=read_status(s)
    print('After: balance',after.get('balance'),'earned today',after.get('earned_today'),flush=True)
    if reward_seen and after.get('balance')==before.get('balance') and after.get('earned_today')==before.get('earned_today'):
        raise RuntimeError('Reward messages observed but balance and daily earnings did not increase')

if __name__=='__main__':main()
