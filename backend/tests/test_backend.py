import asyncio, json, time
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import httpx,pytest
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from sqlalchemy import select,update
from app.main import create_app
from app.config import Settings
from app.store import operations,conversations,messages
from app.limiter import LocalLimiter
from app.executor import valid_date

KEY='synthetic-test-key'; ADMIN={'Authorization':'Bearer '+'a'*40}; AWB='SYNTHETIC-AWB'; PHONE='9999990000'
class MockTMS:
    def __init__(self): self.writes=[]; self.applied={}; self.lost=False; self.evidence=False; self.unserviceable=False; self.pages=[]; self.fail_reads=0; self.second=False
    def event(self,awb=AWB,ndr='synthetic-ndr',reason='CUSTOMER_NOT_REACHABLE'):
        return {'ndr_id':ndr,'awb':awb,'reason_code':reason,'brand':'Synthetic','customer':{'phone':PHONE,'preferred_language':'English'},'attempt_no':1,'attempted_at':'2026-12-01T00:00:00Z'}
    def __call__(self,r):
        assert r.headers['Authorization']=='Bearer '+KEY
        p=r.url.path
        if p=='/v1/ndr':
            if self.fail_reads: self.fail_reads-=1; return httpx.Response(500,json={})
            page=int(r.url.params['page']); self.pages.append(page); awb=r.url.params.get('awb')
            events=[self.event(awb)] if awb else [self.event()] if page==1 else [self.event('SYNTHETIC-SECOND','second')]
            return httpx.Response(200,json={'events':events,'next_page':2 if not awb and page==1 else None})
        if p.startswith('/v1/pincodes/'): return httpx.Response(200,json={'serviceable':not self.unserviceable})
        if r.method=='GET': return httpx.Response(200,json={'awb':p.split('/')[-1],'timeline':[{'idempotency_key':k,'status':'applied'} for k in self.applied] if self.evidence else []})
        k=r.headers['Idempotency-Key']; self.writes.append((k,p,json.loads(r.content))); first=k not in self.applied; self.applied.setdefault(k,p)
        if self.lost and first: return httpx.Response(500,json={'error':'lost'})
        payload=json.loads(r.content); action=p.split('/')[-1]
        result={'awb':p.split('/')[-2],'status':'NDR','payment_mode':'COD','opted_out':False,'address':{}}
        if action=='reattempt': result.update(status='REATTEMPT_SCHEDULED',next_attempt={'date':payload['date'],'slot':payload['slot']})
        elif action=='address': result['address']=payload
        elif action=='payment-mode': result.update(payment_mode='PREPAID_PENDING',payment_link='https://example.invalid/test-payment')
        elif action=='rto': result['status']='RTO_CONFIRMED'
        elif action=='opt-out': result['opted_out']=True
        return httpx.Response(200,json=result)

def setup(tmp_path,mock,enabled=True,window=900):
    cfg=Settings(database_url='sqlite:///'+str(tmp_path/'test.db'),encryption_key=Fernet.generate_key().decode(),fingerprint_key='f'*40,admin_token='a'*40,allow_local_limiter=True,eval_enabled=enabled,retry_window_seconds=window,rpm=30)
    return TestClient(create_app(cfg,httpx.MockTransport(mock)))
def start(c,awb=AWB):
    r=c.post('/api/eval/conversations',json={'awb':awb,'tms_api_key':KEY}); assert r.status_code==200,r.text; assert set(r.json())=={'conversation_id','messages'}; return r.json()['conversation_id']
def turn(c,cid,text):
    r=c.post('/api/eval/conversations/'+cid+'/messages',json={'text':text}); assert r.status_code==200,r.text; assert set(r.json())=={'messages'}; return r.json()['messages']
def date_slot():
    d=datetime.now(ZoneInfo('Asia/Kolkata')).date(); d+=timedelta(days=int(d.weekday()==6)); return d.isoformat()+' evening'

def test_eval_gate(tmp_path):
    with setup(tmp_path,MockTMS(),False) as c:
        assert c.post('/api/eval/conversations',json={'awb':AWB,'tms_api_key':KEY}).status_code==404
        assert c.get('/api/admin/conversations').status_code==401

def test_confirm_and_duplicate(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c); assert start(c)==cid; assert turn(c,cid,date_slot()); assert not m.writes
        assert turn(c,cid,'yes'); assert len(m.applied)==1; assert turn(c,cid,'yes')==[]; assert len(m.writes)==1
        assert c.get('/api/admin/conversations/'+cid+'/timeline',headers=ADMIN).json()['events'][-1]['kind']=='CUSTOMER_MESSAGE'

def test_lost_response_replay(tmp_path):
    m=MockTMS(); m.lost=True
    with setup(tmp_path,m) as c:
        cid=start(c); turn(c,cid,date_slot()); assert 'successfully' in turn(c,cid,'yes')[0]['text']; assert len(m.applied)==1
        assert len(m.writes)==2; assert m.writes[0]==m.writes[1]; assert len(m.applied)==1

def test_lost_response_evidence(tmp_path):
    m=MockTMS(); m.lost=True; m.evidence=True
    with setup(tmp_path,m) as c:
        cid=start(c); turn(c,cid,date_slot()); assert 'successfully' in turn(c,cid,'yes')[0]['text']; assert len(m.writes)==1

def test_unknown_window_fails_closed(tmp_path):
    m=MockTMS(); m.lost=True
    with setup(tmp_path,m,window=0) as c:
        cid=start(c); turn(c,cid,date_slot()); turn(c,cid,'yes'); assert c.post('/api/admin/recover',headers=ADMIN).json()['statuses']==['NEEDS_REVIEW']; assert len(m.writes)==1

def test_pagination_dedup(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        for expected in (2,0):
            r=c.post('/api/admin/poll',headers=ADMIN,json={'tms_api_key':KEY,'max_pages':2}); assert r.json()['ingested']==expected
        assert m.pages==[1,2,1,2]; assert len(c.get('/api/admin/conversations',headers=ADMIN).json()['items'])==2

def test_cursor_resume(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        for expected in (2,None): assert c.post('/api/admin/poll',headers=ADMIN,json={'tms_api_key':KEY,'max_pages':1}).json()['next_page']==expected
        assert m.pages==[1,2]

def test_stop_suppresses_across_shipments(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c); assert turn(c,cid,'STOP'); assert m.writes[-1][1].endswith('/opt-out'); assert turn(c,cid,'hello')==[]
        r=c.post('/api/eval/conversations',json={'awb':'SYNTHETIC-SECOND','tms_api_key':KEY}); assert r.json()['messages']==[]
        r=c.post('/api/eval/conversations',json={'awb':AWB,'tms_api_key':KEY}); assert r.json()['messages']==[]

def test_pincode_check(tmp_path):
    m=MockTMS(); m.unserviceable=True
    with setup(tmp_path,m) as c:
        cid=start(c); turn(c,cid,'12 Synthetic Road | Test Landmark | Test City | 123456'); assert 'pincode' in turn(c,cid,'yes')[0]['text']; assert not m.writes

def test_takeover(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c); turn(c,cid,date_slot()); c.post('/api/admin/conversations/'+cid+'/takeover',headers=ADMIN); assert turn(c,cid,'yes')==[]; assert not m.writes

def test_reminder_once(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c); store=c.app.state.service.store
        with store.tx() as db: db.execute(update(conversations).where(conversations.c.id==cid).values(created=time.time()-3600))
        assert c.post('/api/admin/reminders',headers=ADMIN).json()['reminders_created']==1
        assert c.post('/api/admin/reminders',headers=ADMIN).json()['reminders_created']==0
        with store.tx() as db: db.execute(update(conversations).where(conversations.c.id==cid).values(reminded=time.time()-3600))
        assert c.post('/api/admin/reminders',headers=ADMIN).json()['handed_off']==1

def test_no_raw_pii_at_rest(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c); turn(c,cid,'my phone is '+PHONE); store=c.app.state.service.store
        with store.tx() as db:
            for r in db.execute(select(messages)).mappings(): assert PHONE not in r['redacted'] and PHONE not in r['text_enc']
    raw=(tmp_path/'test.db').read_bytes(); assert PHONE.encode() not in raw and KEY.encode() not in raw and AWB.encode() not in raw

def test_read_retry(tmp_path):
    m=MockTMS(); m.fail_reads=1
    with setup(tmp_path,m) as c: assert start(c)

@pytest.mark.asyncio
async def test_local_limiter():
    limiter=LocalLimiter(2,.05); t=time.monotonic(); await asyncio.gather(*(limiter.acquire('a') for _ in range(3))); assert time.monotonic()-t>=.045
    await limiter.cooldown('b',.04); t=time.monotonic(); await limiter.acquire('b'); assert time.monotonic()-t>=.035

def test_date_validation():
    assert valid_date(date_slot().split()[0]); assert not valid_date('2000-01-01'); assert not valid_date('bad')

def test_restart_after_remote_commit(tmp_path):
    m=MockTMS(); m.lost=True
    cfg=Settings(database_url='sqlite:///'+str(tmp_path/'restart.db'),encryption_key=Fernet.generate_key().decode(),fingerprint_key='f'*40,admin_token='a'*40,allow_local_limiter=True,eval_enabled=True,retry_window_seconds=900,rpm=30)
    with TestClient(create_app(cfg,httpx.MockTransport(m))) as c:
        cid=start(c); turn(c,cid,date_slot()); store=c.app.state.service.store
        # Simulate a process death after remote success but before committing local result.
        with store.tx() as db:
            cv,ep=store.context(db,cid,True); action,payload,_=store.vault.open(cv['proposal_enc']); op=store.enqueue(db,cv,ep,action,payload,cv['revision']); db.execute(update(conversations).where(conversations.c.id==cid).values(state='EXECUTING',proposal_enc=None))
        claimed=store.claim(op); m.applied[claimed['idem']]='/v1/shipments/'+AWB+'/reattempt'
        with store.tx() as db: db.execute(update(operations).where(operations.c.id==op).values(lease_until=time.time()-1))
    with TestClient(create_app(cfg,httpx.MockTransport(m))) as c:
        assert c.post('/api/admin/recover',headers=ADMIN).json()['statuses']==['APPLIED']; assert len(m.applied)==1; assert m.writes[0][0]==claimed['idem']

def test_concurrent_confirmations(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c); turn(c,cid,date_slot())
        with ThreadPoolExecutor(2) as pool: list(pool.map(lambda _:turn(c,cid,'yes'),range(2)))
        assert len(m.writes)==1

def test_write_429_retry(tmp_path):
    class Throttled(MockTMS):
        throttled=False
        def __call__(self,r):
            if r.method=='POST' and not self.throttled:
                self.throttled=True; self.throttle_key=r.headers['Idempotency-Key']; return httpx.Response(429,headers={'Retry-After':'0'},json={})
            return super().__call__(r)
    m=Throttled()
    with setup(tmp_path,m) as c:
        cid=start(c); turn(c,cid,date_slot()); assert 'successfully' in turn(c,cid,'yes')[0]['text']; assert m.writes[0][0]==m.throttle_key

def test_validation_error_no_secret_echo(tmp_path):
    with setup(tmp_path,MockTMS()) as c:
        r=c.post('/api/eval/conversations',json={'awb':'','tms_api_key':KEY,'extra':PHONE}); assert r.status_code==422; assert KEY not in r.text and PHONE not in r.text

def test_wrong_2xx_response_not_success(tmp_path):
    class WrongResponse(MockTMS):
        def __call__(self,r):
            response=super().__call__(r)
            if r.method=='POST': return httpx.Response(200,json={'awb':'OTHER-SHIPMENT','status':'REATTEMPT_SCHEDULED'})
            return response
    m=WrongResponse()
    with setup(tmp_path,m,window=0) as c:
        cid=start(c); turn(c,cid,date_slot())
        assert 'pending' in turn(c,cid,'yes')[0]['text'].lower()
        assert c.post('/api/admin/recover',headers=ADMIN).json()['statuses']==['NEEDS_REVIEW']

def test_success_body_matches_actual_write():
    from app.executor import write_confirmed
    assert write_confirmed({'awb':AWB,'status':'REATTEMPT_SCHEDULED','next_attempt':{'date':'2026-12-24','slot':'evening'}},AWB,'REATTEMPT',{'date':'2026-12-24','slot':'evening'})
    assert not write_confirmed({'awb':AWB,'status':'REATTEMPT_SCHEDULED','next_attempt':{'date':'2026-12-24','slot':'morning'}},AWB,'REATTEMPT',{'date':'2026-12-24','slot':'evening'})
    assert write_confirmed({'awb':AWB,'payment_mode':'PREPAID_PENDING','payment_link':'https://example.invalid/link'},AWB,'PREPAID',{'mode':'prepaid'})
    assert not write_confirmed({'awb':AWB,'payment_mode':'PREPAID_PENDING'},AWB,'PREPAID',{'mode':'prepaid'})
    address={'line1':'12 Test','landmark':'Test landmark','city':'Test city','pincode':'123456'}
    assert write_confirmed({'awb':AWB,'address':address},AWB,'ADDRESS',address)
    assert not write_confirmed({'awb':AWB,'address':{'pincode':'123456'}},AWB,'ADDRESS',address)
    assert write_confirmed({'awb':AWB,'status':'RTO_CONFIRMED'},AWB,'RTO',{})
    assert write_confirmed({'awb':AWB,'opted_out':True},AWB,'OPT_OUT',{})
    assert not write_confirmed({'awb':AWB,'opted_out':False},AWB,'OPT_OUT',{})

def test_timeline_spans_episodes_and_agent_events(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        first=start(c); store=c.app.state.service.store
        tenant=store.tenant(KEY)
        second,_=store.ingest(tenant,m.event(ndr='second-episode'),'English','Synthetic second opening')
        assert first!=second
        a=c.get('/api/admin/conversations/'+first+'/timeline',headers=ADMIN).json()['events']
        b=c.get('/api/admin/conversations/'+second+'/timeline',headers=ADMIN).json()['events']
        assert a==b and sum(e['kind']=='NDR_INGESTED' for e in a)==2 and sum(e['kind']=='AGENT_MESSAGE' for e in a)==2


def test_stop_can_write_while_unknown_reschedule_is_pending(tmp_path):
    class LostReschedule(MockTMS):
        def __call__(self,r):
            if r.method=='POST' and r.url.path.endswith('/reattempt'):
                k=r.headers['Idempotency-Key']; self.writes.append((k,r.url.path,json.loads(r.content)))
                return httpx.Response(500,json={'error':'ambiguous'})
            return super().__call__(r)
    m=LostReschedule()
    with setup(tmp_path,m,window=0) as c:
        cid=start(c);turn(c,cid,date_slot());assert 'pending' in turn(c,cid,'yes')[0]['text'].lower()
        assert turn(c,cid,'STOP');assert m.writes[-1][1].endswith('/opt-out')
        store=c.app.state.service.store
        # Enable bounded replay but customer has revoked autonomy before recovery.
        c.app.state.service.executor.replay_window=120
        r=c.post('/api/admin/recover',headers=ADMIN); assert r.json()['statuses']==['NEEDS_REVIEW']
        assert sum(path.endswith('/reattempt') for _,path,_ in m.writes)==1
        assert turn(c,cid,'hello')==[]
        with store.tx() as db:
            statuses={r['action']:r['status'] for r in db.execute(select(operations)).mappings()}
            assert statuses=={'REATTEMPT':'NEEDS_REVIEW','OPT_OUT':'APPLIED'}


def test_health_reports_dependency_failure(tmp_path):
    with setup(tmp_path,MockTMS()) as client:
        assert client.get('/healthz').json()=={'status':'ok','phase':4}
        async def unavailable(): raise RuntimeError('internal private details')
        client.app.state.service.tms.limiter.ping=unavailable
        response=client.get('/healthz')
        assert response.status_code==503 and response.json()=={'detail':'Backend dependency unavailable'}


def test_remote_timeline_import_dedup_and_redaction(tmp_path):
    with setup(tmp_path,MockTMS()) as c:
        cid=start(c); store=c.app.state.service.store
        snapshot={'awb':AWB,'timeline':[{'at':'2026-12-01T00:00:00Z','event':'DELIVERY_FAILED','detail':'customer private '+PHONE}]}
        store.sync_snapshot(cid,snapshot);store.sync_snapshot(cid,snapshot)
        items=c.get('/api/admin/conversations/'+cid+'/timeline',headers=ADMIN).json()['events']
        events=[e for e in items if e['kind']=='TMS_DELIVERY_FAILED']
        assert len(events)==1 and events[0]['detail']=='Remote event observed' and PHONE not in json.dumps(items)
