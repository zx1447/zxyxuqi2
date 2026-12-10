import os,requests,time
from html.parser import HTMLParser
from urllib.parse import urlparse

class StateParser(HTMLParser):
    def __init__(self):super().__init__();self.current=None;self.depth=0;self.values={}
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if self.current:self.depth+=1
        elif a.get('id') in ('user-coin-balance','daily-coin-count'):
            self.current=a['id'];self.depth=1;self.values[self.current]=''
    def handle_data(self,data):
        if self.current:self.values[self.current]+=data
    def handle_endtag(self,tag):
        if self.current:
            self.depth-=1
            if self.depth==0:self.current=None

def state(s):
    r=s.get('https://www.nova-x.store/dashboard',timeout=30);r.raise_for_status()
    if urlparse(r.url).path!='/dashboard':raise RuntimeError('Dashboard login required')
    p=StateParser();p.feed(r.text)
    try:
        balance=int(p.values['user-coin-balance'].strip().replace(',',''))
        day,limit=map(int,p.values['daily-coin-count'].strip().split('/'))
    except (KeyError,ValueError) as e:raise RuntimeError('Cannot read coin balance and daily count') from e
    if balance < 0 or not 0 <= day <= limit or limit != 10:
        raise RuntimeError('Unexpected coin state or daily limit; stop safely')
    return balance,day,limit

def main():
    b='https://www.nova-x.store/';s=requests.Session();s.headers['User-Agent']='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
    s.get(b+'login',timeout=30).raise_for_status()
    r=s.post(b+'login.php',data={'action':'check_email','email':os.environ['HYPEX_EMAIL']},timeout=30);r.raise_for_status()
    if 'login_password' not in r.text:raise RuntimeError('Password form absent')
    r=s.post(b+'login.php',data={'action':'login_password','password':os.environ['HYPEX_PASSWORD']},timeout=30);r.raise_for_status()
    if urlparse(r.url).path!='/dashboard':raise RuntimeError('Login was not confirmed')
    before,count,limit=state(s);print('Initial balance',before,'daily',count,'/',limit,flush=True)
    max_claims=int(os.getenv('HYPEX_MAX_CLAIMS','10'))
    if not 1 <= max_claims <= 10:raise ValueError('HYPEX_MAX_CLAIMS must be between 1 and 10')
    for _ in range(max_claims):
        if count>=limit:print('Daily limit reached');break
        time.sleep(11)
        r=s.post(b+'dashboard.php',data={'act':'claim_free_coin'},timeout=30);r.raise_for_status()
        try:res=r.json()
        except ValueError:raise RuntimeError('Claim response not JSON')
        if res.get('ok') is not True:raise RuntimeError('Claim refused; stopping')
        after,newcount,newlimit=state(s)
        print('Verified balance',before,'->',after,'daily',count,'->',newcount,flush=True)
        if after!=before+1 or newcount!=count+1:raise RuntimeError('Coin or daily count did not advance as expected')
        before,count,limit=after,newcount,newlimit
    print('Done')
if __name__=='__main__':main()
