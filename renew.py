"""Renew Peaceful's zero-cost invoice, then check/start its game server."""
import json, os, time
from datetime import datetime
from urllib.parse import urlparse

SERVICE = 'cmw60xc2b02j601r1dqajtrkq'
BASE = f'/api/client/services/{SERVICE}'

def valid_invoice(invoice, invoice_id):
    amount = invoice.get('amount')
    return (invoice.get('id') == invoice_id and invoice.get('serviceId') == SERVICE
            and invoice.get('status') == 'PENDING' and not isinstance(amount, bool)
            and isinstance(amount, (int, float)) and amount == 0)

def timestamp(value):
    try: return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except (AttributeError, ValueError, TypeError): return None

def main():
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    opt=webdriver.ChromeOptions(); opt.page_load_strategy='eager'
    for arg in ('--no-sandbox','--disable-dev-shm-usage','--window-size=1366,900'): opt.add_argument(arg)
    d=webdriver.Chrome(options=opt); d.set_page_load_timeout(45); d.set_script_timeout(45)
    errors=[]
    try:
        d.get('https://antasia.cloud/login'); time.sleep(4)
        if urlparse(d.current_url).hostname != 'antasia.cloud': raise RuntimeError('Unexpected login host')
        WebDriverWait(d,20).until(lambda b:b.find_element(By.CSS_SELECTOR,'input[type=email]')).send_keys(os.environ['ANTASIA_EMAIL'])
        d.find_element(By.CSS_SELECTOR,'input[type=password]').send_keys(os.environ['ANTASIA_PASSWORD'])
        buttons=[e for e in d.find_elements(By.CSS_SELECTOR,'button[type=submit]') if e.is_displayed() and e.is_enabled()]
        if len(buttons)!=1: raise RuntimeError('Login submit not uniquely identified')
        buttons[0].click(); WebDriverWait(d,35).until(lambda b:urlparse(b.current_url).path!='/login'); time.sleep(3)
        u=urlparse(d.current_url)
        if u.hostname!='antasia.cloud' or u.path!='/dashboard': raise RuntimeError('Dashboard login not confirmed')
        def request(path, method='GET', data=None):
            if not path.startswith('/api/client/'): raise ValueError('Unexpected API path')
            return d.execute_async_script('''
            const [path,method,data,done]=arguments;
            fetch(path,{method,credentials:'same-origin',headers:data===null?{}:{'Content-Type':'application/json'},...(data===null?{}:{body:JSON.stringify(data)})})
            .then(async r=>{let j=null;try{j=await r.json()}catch{};done({http:r.status,body:j})})
            .catch(()=>done({http:0,body:null}));
            ''',path,method,data)
        def get_data(path):
            r=request(path); b=r.get('body') or {}
            if r['http']!=200 or not b.get('success') or not isinstance(b.get('data'),dict): raise RuntimeError(f'GET failed: {path} HTTP {r["http"]}')
            return b['data']
        def service(): return get_data(BASE)['service']
        before=service(); old=before.get('expiresAt'); print('Before:',before.get('status'),'expires',old,flush=True)
        try:
            sub=get_data(BASE+'/subscription'); pending=sub.get('pendingInvoice')
            if pending:
                iid=pending.get('id')
                if not isinstance(iid,str) or not iid.isalnum(): raise RuntimeError('Invalid invoice ID')
                detail=get_data('/api/client/invoices/'+iid); invoice=detail.get('invoice',detail)
                if not valid_invoice(invoice,iid): raise RuntimeError('Invoice is not a pending zero-cost invoice for Peaceful; no payment sent')
                print('Confirming zero-cost invoice',invoice.get('invoiceNumber'),flush=True)
                res=request('/api/client/invoices/'+iid+'/pay','POST',{'method':'balance'})
                print('Confirmation HTTP',res['http'],'success',bool((res.get('body') or {}).get('success')),flush=True)
                if not (res['http']==200 and (res.get('body') or {}).get('success')): errors.append('Free confirmation was rejected or unconfirmed')
                after=before
                for _ in range(8):
                    time.sleep(5); after=service()
                    if timestamp(after.get('expiresAt')) and timestamp(old) and timestamp(after.get('expiresAt'))>timestamp(old): break
                print('After:',after.get('status'),'expires',after.get('expiresAt'),flush=True)
                if not (timestamp(after.get('expiresAt')) and timestamp(old) and timestamp(after.get('expiresAt'))>timestamp(old)):
                    errors.append('Expiry did not advance after confirmation')
            else:
                print('No pending renewal invoice.',flush=True)
                if timestamp(old) is None or timestamp(old)<=time.time(): errors.append('Expired service has no pending invoice')
        except Exception as e:
            errors.append('Renewal check failed: '+str(e))
        # Even when renewal fails, inspect power state and attempt start if explicitly offline,
        # or if suspended and the panel cannot report state. Never stop/restart or modify files.
        try:
            svc=service(); state=None
            r=request(BASE+'/pterodactyl/console'); b=r.get('body') or {}
            if r['http']==200 and b.get('success'):
                state=((((b.get('data') or {}).get('resources') or {}).get('attributes') or {}).get('current_state'))
            print('Power before:',state or 'unknown','service:',svc.get('status'),'console HTTP',r['http'],flush=True)
            if state=='offline' or (not state and svc.get('status')=='SUSPENDED'):
                r=request(BASE+'/pterodactyl/console','POST',{'action':'power','signal':'start'})
                print('Start request HTTP',r['http'],'success',bool((r.get('body') or {}).get('success')),flush=True)
                state=None
                for _ in range(12):
                    time.sleep(5); r=request(BASE+'/pterodactyl/console'); b=r.get('body') or {}
                    if r['http']==200 and b.get('success'):
                        state=((((b.get('data') or {}).get('resources') or {}).get('attributes') or {}).get('current_state'))
                    if state=='running': break
                print('Power after:',state or 'unknown',flush=True)
            if state!='running': errors.append('Server is not confirmed running: '+str(state or 'unknown'))
        except Exception as e: errors.append('Power check failed: '+str(e))
        if errors: raise RuntimeError('; '.join(errors))
    finally: d.quit()
if __name__=='__main__': main()
