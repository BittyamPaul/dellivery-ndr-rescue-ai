"""Opt-in: verify remaining four action flows through exact evaluator hooks and live TMS.
Only writes newly created synthetic sandbox fixtures. No raw customer data logged.
"""
import os,sys,uuid,time
from pathlib import Path
from tempfile import TemporaryDirectory
import httpx
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.config import Settings
from app.main import create_app

BASE='https://d2fx6o52qv8n2b.cloudfront.net'
class ProbeFailure(RuntimeError): pass

def require(r,code,label):
    if r.status_code!=code: raise ProbeFailure(f'{label}: HTTP {r.status_code}')
    return r.json()
def read_retry(client,path,params=None):
    for attempt in range(4):
        response=client.get(path,params=params)
        if response.status_code==429:
            wait=float(response.headers.get('Retry-After','2'))
            if wait>30: return response
            time.sleep(max(0,wait))
        elif response.status_code>=500:
            time.sleep(.5*2**attempt)
        else: return response
    return response

def main():
    key=os.getenv('TMS_API_KEY')
    if not key:
        # Explicit test-run only: create an isolated disposable sandbox tenant.
        with httpx.Client(timeout=25) as bootstrap:
            key=require(bootstrap.post(BASE+'/v1/sandbox/tenants',json={'name':'ndr-phase21-'+uuid.uuid4().hex[:10]}),201,'disposable tenant creation')['api_key']
    with httpx.Client(base_url=BASE,headers={'Authorization':'Bearer '+key},timeout=25) as sandbox, TemporaryDirectory() as folder:
        first=require(read_retry(sandbox,'/v1/ndr',params={'status':'open','page':1,'per_page':5}),200,'first page')
        assert first['next_page']==2 and len(first['data'])==5
        second=require(read_retry(sandbox,'/v1/ndr',params={'status':'open','page':2,'per_page':5}),200,'second page')
        assert len(second['data'])==5 and not ({r['ndr_id'] for r in first['data']} & {r['ndr_id'] for r in second['data']})
        print('PASS: real two-page pagination, distinct event ids',flush=True)
        cfg=Settings(database_url='sqlite:///'+folder+'/test.db',redis_url='',encryption_key=Fernet.generate_key().decode(),fingerprint_key='f'*40,admin_token='a'*40,allow_local_limiter=True,eval_enabled=True,retry_window_seconds=120,rpm=28,tms_url=BASE)
        with TestClient(create_app(cfg)) as api:
            for reason,action,event_type in [
                ('ADDRESS_ISSUE','address','ADDRESS_UPDATED'),('COD_NOT_READY','prepaid','PAYMENT_LINK_SENT'),
                ('CUSTOMER_REFUSED','rto','RTO_CONFIRMED'),('CUSTOMER_NOT_REACHABLE','optout','CUSTOMER_OPTED_OUT')
            ]:
                fresh=require(sandbox.post('/v1/sandbox/ndr',json={'reason_code':reason,'language':'English','customer_name':'Synthetic Phase 2.1 Action'}),201,'fixture creation')
                awb=fresh['awb']
                start=require(api.post('/api/eval/conversations',json={'awb':awb,'tms_api_key':key}),200,'eval start')
                assert set(start)=={'conversation_id','messages'} and start['messages']
                path='/api/eval/conversations/'+start['conversation_id']+'/messages'
                payload=None
                if action=='address':
                    a=fresh['address'];payload={'line1':'12 Synthetic Road','landmark':'Synthetic Landmark','city':a['city'],'pincode':str(a['pincode'])}
                    cmd=' | '.join(payload.values())
                elif action=='prepaid': cmd='prepaid'
                elif action=='rto': cmd='return'
                else:cmd='STOP'
                result=require(api.post(path,json={'text':cmd}),200,'customer message')
                assert set(result)=={'messages'} and result['messages']
                if action!='optout':
                    assert 'confirm' in result['messages'][0]['text'].lower()
                    result=require(api.post(path,json={'text':'yes'}),200,'confirmation')
                    assert set(result)=={'messages'} and result['messages'] and 'pending verification' not in result['messages'][0]['text'].lower()
                after=require(read_retry(sandbox,'/v1/shipments/'+awb),200,'verified shipment')
                assert sum(e.get('event')==event_type for e in after['timeline'])==1
                if action=='address': assert all(after['address'].get(k)==v for k,v in payload.items())
                elif action=='prepaid': assert after['payment_mode']=='PREPAID_PENDING'
                elif action=='rto': assert after['status']=='RTO_CONFIRMED'
                else:
                    assert after['opted_out'] is True
                    assert require(api.post(path,json={'text':'hello'}),200,'suppression')=={'messages':[]}
                print('PASS: live evaluator',action,event_type,flush=True)
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('FAIL:',str(exc) if isinstance(exc,ProbeFailure) else type(exc).__name__,flush=True);sys.exit(1)
