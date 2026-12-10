"""Daily coins, 4-day read-only file visits, 2-day server checks."""
import datetime as dt
import os
import sys
import time
import requests

BASE = 'https://www.theberryhost.com/api/client'
SERVERS = (('26da6aab', '/eula.txt'), ('cb34a593', '/package.json'))
# UTC epoch-day of initial verified file and power checks.
ANCHOR_DAY = 20797

def now_utc(): return dt.datetime.now(dt.timezone.utc)
def epoch_day(): return int(time.time() // 86400)
def due(day, interval): return day >= ANCHOR_DAY and (day-ANCHOR_DAY) % interval == 0

def make_session():
    key=os.environ.get('THEBERRYHOST_API_KEY','')
    if not key: raise RuntimeError('Missing THEBERRYHOST_API_KEY')
    s=requests.Session();s.headers.update({'Authorization':'Bearer '+key,'Accept':'application/json','User-Agent':'TheBerryHostClient/1.0'})
    return s

def req(s, method, path, **kwargs):
    # Never place credentials in a URL and never log response bodies.
    r=s.request(method, BASE+path, timeout=30, allow_redirects=False, **kwargs)
    if not 200<=r.status_code<300: raise RuntimeError(f'{method} {path.split("?")[0]} returned HTTP {r.status_code}')
    return r

def free(s):
    j=req(s,'GET','/free').json()
    if not isinstance(j,dict) or not isinstance(j.get('account'),dict): raise RuntimeError('Unexpected free account response')
    return j

def parse_time(value):
    if not value:return None
    t=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None: raise RuntimeError('Time without timezone')
    return t

def daily(s):
    before=free(s);acc=before['account'];daily=acc.get('daily') or {}
    if not acc.get('active') or not acc.get('access',{}).get('ok'):raise RuntimeError('Free account is not active/eligible')
    if daily.get('available') is not True:raise RuntimeError('Daily coin feature unavailable')
    ready=parse_time(daily.get('ready_at'))
    balance=acc.get('coins');earned=acc.get('coins_earned');reward=daily.get('coins')
    if not all(isinstance(x,int) and not isinstance(x,bool) for x in (balance,earned,reward)) or reward<=0:raise RuntimeError('Invalid balance or daily reward')
    if ready and ready>now_utc():
        print('Daily coins already claimed; balance',balance,'next eligible',ready.isoformat(),flush=True);return
    # No blind repeat on ambiguous POST. A later run re-reads eligibility.
    req(s,'POST','/free/coins/daily')
    after=free(s)['account'];newdaily=after.get('daily') or {};new_ready=parse_time(newdaily.get('ready_at'))
    if after.get('coins_earned')!=earned+reward or not new_ready or new_ready<=now_utc():
        raise RuntimeError('Daily claim not confirmed by earned total and cooldown')
    print('Daily claim verified:',earned,'->',after['coins_earned'],'earned; balance',balance,'->',after.get('coins'),flush=True)

def visits(s):
    before={x.get('id'):x.get('pauses_at') for x in free(s).get('servers',[])}
    errors=[]
    for server,path in SERVERS:
        try:
            r=req(s,'GET',f'/servers/{server}/files/contents',params={'file':path})
            if not r.content:raise RuntimeError('Empty file response')
            print('File read OK',server,path,'bytes',len(r.content),flush=True)
        except Exception as e:
            errors.append(f'{server}: {type(e).__name__}');print('File read failed',server,type(e).__name__,flush=True)
    after={x.get('id'):x.get('pauses_at') for x in free(s).get('servers',[])}
    for server,_ in SERVERS:
        print('Inactive pause time',server,before.get(server),'->',after.get(server),flush=True)
    if errors:raise RuntimeError('File visits incomplete: '+', '.join(errors))

def get_state(s,server):
    j=req(s,'GET',f'/servers/{server}/resources').json();a=j.get('attributes') or {}
    state=a.get('current_state');suspended=a.get('is_suspended')
    if suspended is not False:raise RuntimeError(f'{server} suspended or suspension state unknown')
    if state not in ('running','offline','starting','stopping'):raise RuntimeError(f'{server} unknown power state: {state!r}')
    return state

def ensure_running(s,server):
    state=get_state(s,server);print('Server',server,'state',state,flush=True)
    if state=='running':return
    if state=='offline':
        req(s,'POST',f'/servers/{server}/power',json={'signal':'start'})
        print('Start requested',server,flush=True)
    elif state=='stopping':raise RuntimeError(f'{server} stopping; not issuing a start')
    # For offline or starting, verify running; do not issue duplicate starts.
    for _ in range(12):
        time.sleep(5);state=get_state(s,server)
        if state=='running':print('Start verified',server,flush=True);return
        if state=='stopping':raise RuntimeError(f'{server} transitioned to stopping')
    raise RuntimeError(f'{server} did not reach running (last: {state})')

def power(s):
    failures=[]
    for sid,_ in SERVERS:
        try:ensure_running(s,sid)
        except Exception as e:print('Power check failed',sid,type(e).__name__,str(e)[:180],flush=True);failures.append(sid)
    if failures:raise RuntimeError('Power checks incomplete: '+', '.join(failures))

def main():
    s=make_session();manual=os.getenv('GITHUB_EVENT_NAME')!='schedule';day=epoch_day()
    tasks=[('daily',daily)]
    if manual or due(day,4):tasks.append(('file visits',visits))
    else:print('File visits not due',flush=True)
    if manual or due(day,2):tasks.append(('power check',power))
    else:print('Power check not due',flush=True)
    failures=[]
    for name,fn in tasks:
        try:fn(s)
        except Exception as e:print('Task failed',name,type(e).__name__,str(e)[:200],flush=True);failures.append(name)
    if failures:raise RuntimeError('Incomplete tasks: '+', '.join(failures))
if __name__=='__main__':main()
