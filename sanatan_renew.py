#!/usr/bin/env python3
"""Renew one selected Sanatan server near expiry with earned coins only."""
import os,sys
from datetime import datetime,timezone,timedelta
from decimal import Decimal
import requests
BASE='https://freedash.sanatanhost.in'
def parse_time(v):
    return datetime.fromisoformat(v.replace('Z','+00:00')).astimezone(timezone.utc)
def target_server(data,sid):
    m=[x for x in data.get('servers',[]) if str(x.get('id'))==sid]
    if len(m)!=1:raise RuntimeError('Selected server missing or ambiguous')
    return m[0]
def need_renew(srv,now):
    if srv.get('status')=='deleted':raise RuntimeError('Server deleted; no renewal')
    return parse_time(srv['nextRenewalAt']) <= now+timedelta(hours=26)
def run():
    token=os.getenv('SANATAN_DASH_TOKEN','').strip();sid=os.getenv('SANATAN_SERVER_ID','').strip()
    if not token or not sid:raise RuntimeError('Missing dashboard token or server ID')
    s=requests.Session();s.headers.update({'Authorization':'Bearer '+token,'Accept':'application/json'})
    def get(path):
        r=s.get(BASE+path,timeout=30,allow_redirects=False)
        if r.status_code!=200:raise RuntimeError(f'{path} HTTP {r.status_code}')
        return r.json()
    config=get('/api/config/public');rule=config.get('renewal') or {}
    if rule.get('enabled') is not True or Decimal(str(rule.get('costCoins'))) != 50 or rule.get('periodDays')!=3:
        raise RuntimeError('Renewal rules changed; no renewal submitted')
    before=get('/api/auth/session')
    if before.get('authenticated') is not True:raise RuntimeError('Dashboard session expired')
    srv=target_server(before,sid);old=parse_time(srv['nextRenewalAt']);coins=Decimal(str(before['user']['coins']))
    print('Selected server:',srv.get('name'),'due UTC:',old.isoformat(),'coins:',coins,flush=True)
    if not need_renew(srv,datetime.now(timezone.utc)):
        print('More than 26 hours remain; no renewal',flush=True);return
    if coins<50:raise RuntimeError('Not enough coins for renewal')
    if os.getenv('SANATAN_RENEW_DRY_RUN')=='1':print('Dry run: renewal not sent',flush=True);return
    r=s.post(BASE+'/api/servers/'+requests.utils.quote(sid,safe='')+'/renew',timeout=60,allow_redirects=False)
    print('Renewal response HTTP',r.status_code,flush=True)
    if r.status_code!=200:raise RuntimeError('Renewal rejected; not retrying')
    after=get('/api/auth/session');new=parse_time(target_server(after,sid)['nextRenewalAt'])
    if new<=old:raise RuntimeError('Due-date extension not verified; no retry')
    print('Verified expiry extension:',old.isoformat(),'->',new.isoformat(),flush=True)
if __name__=='__main__':
    try:run()
    except Exception as e:
        print('ERROR:',str(e) if isinstance(e,RuntimeError) else type(e).__name__,file=sys.stderr,flush=True);sys.exit(1)
