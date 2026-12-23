"""Opt-in live sandbox integration test. All writes use newly generated synthetic NDRs.
Set TMS_API_KEY to a disposable sandbox tenant key, never a production credential.
No credentials, identifiers, customer fields or payment URLs are printed.
"""
import asyncio, os, sys, uuid, time
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from tempfile import TemporaryDirectory
import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.config import Settings
from app.main import create_app
from app.store import operations
from sqlalchemy import select

BASE='https://d2fx6o52qv8n2b.cloudfront.net'

class DropFirstSuccessfulWrite(httpx.AsyncBaseTransport):
    """Real remote requests; deliberately discard one successful response."""
    def __init__(self):
        self.client=None; self.dropped=False; self.keys=[]
    async def handle_async_request(self,request):
        if self.client is None: self.client=httpx.AsyncClient(timeout=20,follow_redirects=False)
        response=await self.client.send(request)
        if request.method=='POST' and request.url.path.endswith('/reattempt'):
            self.keys.append(request.headers['Idempotency-Key'])
            if response.is_success and not self.dropped:
                self.dropped=True
                await response.aclose()
                raise httpx.ReadError('Synthetic dropped response after remote success',request=request)
        return response
    async def aclose(self):
        if self.client is not None: await self.client.aclose()

class ProbeFailure(RuntimeError): pass

def require(response,code,label):
    if response.status_code!=code: raise ProbeFailure(f'{label}: HTTP {response.status_code}')
    return response.json()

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
    headers={'Authorization':'Bearer '+key}
    with httpx.Client(base_url=BASE,headers=headers,timeout=25) as sandbox, TemporaryDirectory() as folder:
        fresh=require(sandbox.post('/v1/sandbox/ndr',json={'reason_code':'CUSTOMER_NOT_REACHABLE','language':'English','customer_name':'Synthetic Phase 2.1 Evaluator'}),201,'fixture creation')
        awb=fresh['awb']
        before=require(read_retry(sandbox,'/v1/shipments/'+awb),200,'initial shipment')
        transport=DropFirstSuccessfulWrite()
        cfg=Settings(database_url='sqlite:///'+folder+'/test.db',redis_url='',encryption_key=Fernet.generate_key().decode(),fingerprint_key='f'*40,admin_token='a'*40,allow_local_limiter=True,eval_enabled=True,retry_window_seconds=120,rpm=28,tms_url=BASE)
        with TestClient(create_app(cfg,transport)) as api:
            start=require(api.post('/api/eval/conversations',json={'awb':awb,'tms_api_key':key}),200,'eval start')
            assert set(start)=={'conversation_id','messages'} and start['messages'] and set(start['messages'][0])=={'text'}
            path='/api/eval/conversations/'+start['conversation_id']+'/messages'
            day=datetime.now(ZoneInfo('Asia/Kolkata')).date()+timedelta(days=1)
            day+=timedelta(days=day.weekday()==6)
            first=require(api.post(path,json={'text':str(day)+' evening'}),200,'proposal')
            assert set(first)=={'messages'} and 'confirm' in first['messages'][0]['text'].lower()
            result=require(api.post(path,json={'text':'yes'}),200,'confirmation')
            assert set(result)=={'messages'} and 'successfully' in result['messages'][0]['text']
            assert transport.dropped and len(transport.keys)>=2 and len(set(transport.keys))==1
            again=require(api.post(path,json={'text':'yes'}),200,'duplicate confirmation')
            assert again=={'messages':[]}
            with api.app.state.service.store.tx() as db:
                rows=db.execute(select(operations)).mappings().all()
                assert len(rows)==1 and rows[0]['status']=='APPLIED'
        after=require(read_retry(sandbox,'/v1/shipments/'+awb),200,'verified shipment')
        assert after['status']=='REATTEMPT_SCHEDULED' and after['next_attempt']=={'date':str(day),'slot':'evening'}
        assert len(after['timeline'])==len(before['timeline'])+1
        print('PASS: exact evaluator hooks, real TMS write, forced lost response, same-key replay, duplicate confirmation, one remote timeline mutation.')

if __name__=='__main__':
    try: main()
    except Exception as exc:
        # Never log exception messages that could contain raw customer identifiers.
        print('FAIL: '+(str(exc) if isinstance(exc,ProbeFailure) else type(exc).__name__));sys.exit(1)
