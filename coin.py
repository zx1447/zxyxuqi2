"""Collect free coins with bounded retries and state reconciliation."""
import os
import time
from html.parser import HTMLParser
from urllib.parse import urlparse
import requests

BASE = 'https://www.nova-x.store/'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
RETRY_DELAYS = (15, 30, 60)

class StateParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.current=None; self.depth=0; self.values={}
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if self.current: self.depth+=1
        elif a.get('id') in ('user-coin-balance','daily-coin-count'):
            self.current=a['id']; self.depth=1; self.values[self.current]=''
    def handle_data(self,data):
        if self.current: self.values[self.current]+=data
    def handle_endtag(self,tag):
        if self.current:
            self.depth-=1
            if self.depth==0: self.current=None

def get_with_retry(s, url):
    for attempt in range(len(RETRY_DELAYS)+1):
        try:
            r=s.get(url,timeout=25)
            if r.status_code in (429,500,502,503,504):
                if attempt==len(RETRY_DELAYS): r.raise_for_status()
                try: server_delay=int(r.headers.get('Retry-After','0'))
                except ValueError: server_delay=0
                if server_delay>120: raise RuntimeError('Server asks for long cooldown; stop')
                delay=max(RETRY_DELAYS[attempt],server_delay)
            else:
                r.raise_for_status(); return r
        except (requests.ConnectionError,requests.Timeout):
            if attempt==len(RETRY_DELAYS): raise
            delay=RETRY_DELAYS[attempt]
        print('Read connection unavailable; retrying after',delay,'seconds',flush=True)
        time.sleep(delay)
    raise RuntimeError('Read retry limit reached')

def state(s):
    r=get_with_retry(s,BASE+'dashboard')
    if urlparse(r.url).path!='/dashboard': raise RuntimeError('Dashboard login required')
    p=StateParser();p.feed(r.text)
    try:
        balance=int(p.values['user-coin-balance'].strip().replace(',',''))
        day,limit=map(int,p.values['daily-coin-count'].strip().split('/'))
    except (KeyError,ValueError) as e: raise RuntimeError('Cannot read coin balance and daily count') from e
    if balance<0 or not 0<=day<=limit or limit!=10: raise RuntimeError('Unexpected coin state or daily limit; stop safely')
    return balance,day,limit

def login():
    # Retry only transport errors. Invalid credentials or other explicit errors fail immediately.
    for attempt in range(3):
        s=requests.Session();s.headers['User-Agent']=UA
        try:
            get_with_retry(s,BASE+'login')
            r=s.post(BASE+'login.php',data={'action':'check_email','email':os.environ['HYPEX_EMAIL']},timeout=25);r.raise_for_status()
            if 'login_password' not in r.text: raise RuntimeError('Password login form absent')
            r=s.post(BASE+'login.php',data={'action':'login_password','password':os.environ['HYPEX_PASSWORD']},timeout=25,allow_redirects=False);r.raise_for_status()
            if r.status_code not in (301,302,303,307,308): raise RuntimeError('Login was not confirmed')
            state(s)  # Verify authentication, not merely a redirect.
            return s
        except (requests.ConnectionError,requests.Timeout):
            if attempt==2:raise
            print('Login connection failed; retrying safely',flush=True);time.sleep(RETRY_DELAYS[attempt])
    raise RuntimeError('Login retry limit reached')

def claim_one(s, before):
    balance,count,limit=before
    for attempt in range(3):
        time.sleep(11) # Match the site's 10-second wait for each attempt.
        uncertain=False; cooldown=0
        try:
            r=s.post(BASE+'dashboard.php',data={'act':'claim_free_coin'},timeout=25)
            if r.status_code in (429,500,502,503,504):
                try: cooldown=int(r.headers.get('Retry-After','0'))
                except ValueError: cooldown=0
                if cooldown>120: raise RuntimeError('Server asks for long cooldown; stop')
                uncertain=True
            else:
                r.raise_for_status()
                try: data=r.json()
                except ValueError: uncertain=True
                else:
                    if data.get('ok') is not True: raise RuntimeError('Claim rejected by site; stop')
        except (requests.ConnectionError,requests.Timeout):
            uncertain=True
        # Always reconcile before retrying: a dropped POST might have been accepted.
        after=state(s)
        print('Verified balance',balance,'->',after[0],'daily',count,'->',after[1],flush=True)
        if after==(balance+1,count+1,limit): return after
        if after!=before: raise RuntimeError('Unexpected state change; stop to avoid duplicate claims')
        if not uncertain: raise RuntimeError('Claim response said success but state did not change')
        if attempt==2: raise RuntimeError('Claim still unconfirmed after retries')
        delay=max(RETRY_DELAYS[attempt],cooldown)
        print('Claim unconfirmed; state unchanged, retrying after',delay,'seconds',flush=True)
        time.sleep(delay)
    raise RuntimeError('Claim retry limit reached')

def main():
    s=login(); current=state(s)
    print('Initial balance',current[0],'daily',current[1],'/',current[2],flush=True)
    while current[1]<current[2]: current=claim_one(s,current)
    print('Daily limit verified:',current[1],'/',current[2],flush=True)

if __name__=='__main__':main()
