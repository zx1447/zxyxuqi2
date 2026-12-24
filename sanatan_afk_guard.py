#!/usr/bin/env python3
"""Enforce >=1h between AFK jobs and at most four starts per Beijing day."""
import os,sys,time
from datetime import datetime,timedelta,timezone
import requests
BEIJING=timezone(timedelta(hours=8))

def timestamp(value):
    if not isinstance(value,str):raise RuntimeError('Missing job timestamp')
    return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)

def policy(jobs,now):
    today=now.astimezone(BEIJING).date();count=0;latest_end=None
    for job in jobs:
        if job.get('name')!='afk':continue
        started=job.get('started_at')
        if not started:continue
        if timestamp(started).astimezone(BEIJING).date()==today:count+=1
        if job.get('status')!='completed':raise RuntimeError('Previous AFK job still active; no overlap allowed')
        ended=timestamp(job.get('completed_at'))
        if latest_end is None or ended>latest_end:latest_end=ended
    remaining=max(0,(latest_end+timedelta(hours=1)-now).total_seconds()) if latest_end else 0
    return count,remaining

def run():
    token=os.getenv('GH_GUARD_TOKEN','').strip();repo=os.getenv('GITHUB_REPOSITORY','').strip();current=os.getenv('GITHUB_RUN_ID','').strip();output=os.getenv('GITHUB_OUTPUT','')
    if not token or not repo or not current or not output:raise RuntimeError('GitHub guard configuration missing')
    session=requests.Session();session.headers.update({'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'})
    base='https://api.github.com/repos/'+repo
    r=session.get(base+'/actions/workflows/sanatan_afk.yml/runs',params={'per_page':100},timeout=30,allow_redirects=False)
    if r.status_code!=200:raise RuntimeError('Cannot inspect previous runs; no AFK started')
    runs=r.json().get('workflow_runs')
    if not isinstance(runs,list):raise RuntimeError('Invalid workflow history')
    jobs=[];now=datetime.now(timezone.utc)
    if r.links.get('next') and runs and timestamp(runs[-1].get('created_at')) >= now-timedelta(days=4):
        raise RuntimeError('Too much recent workflow history to verify safely')
    for item in runs:
        if str(item.get('id'))==current:continue
        created=timestamp(item.get('created_at'))
        if created < now-timedelta(days=4):continue
        r=session.get(base+'/actions/runs/'+str(item['id'])+'/jobs',params={'per_page':100},timeout=30,allow_redirects=False)
        if r.status_code!=200:raise RuntimeError('Cannot inspect previous jobs; no AFK started')
        data=r.json().get('jobs')
        if not isinstance(data,list):raise RuntimeError('Invalid job history')
        jobs.extend(data)
    count,remaining=policy(jobs,now)
    print(f'Previous AFK starts today (Beijing): {count}; cooldown remaining: {int(remaining)} seconds',flush=True)
    if count>=4:
        print('Daily four-round limit reached; skip',flush=True);allowed=False
    else:
        if remaining>0:
            if remaining>3700:raise RuntimeError('Cooldown exceeds expected limit')
            print('Waiting until one full hour after previous AFK job',flush=True);time.sleep(remaining+2)
        count,_=policy(jobs,datetime.now(timezone.utc));allowed=count<4
        if not allowed:print('Daily four-round limit reached after cooldown; skip',flush=True)
    with open(output,'a',encoding='utf8') as f:f.write('allowed='+('true' if allowed else 'false')+'\n')
    print('Guard allowed:',allowed,flush=True)

if __name__=='__main__':
    try:run()
    except Exception as e:
        print('ERROR:',str(e) if isinstance(e,RuntimeError) else type(e).__name__,file=sys.stderr,flush=True);sys.exit(1)
