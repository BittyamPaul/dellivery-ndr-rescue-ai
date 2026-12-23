"""Optional integration tests; use a disposable PostgreSQL database and Redis instance.
Run with TEST_DATABASE_URL and TEST_REDIS_URL configured. No FLUSH or existing schema deletion.
"""
import asyncio, os, uuid
import httpx, pytest
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text, select
from sqlalchemy.engine import make_url
from app.config import Settings
from app.main import create_app
from app.store import operations
from app.limiter import RedisLimiter
from test_backend import MockTMS, start, turn, date_slot, ADMIN

def test_postgres_concurrent_confirmation_and_restart():
    url=os.environ.get('TEST_DATABASE_URL')
    if not url: pytest.skip('Set TEST_DATABASE_URL to disposable PostgreSQL instance')
    schema='phase21_'+uuid.uuid4().hex
    engine=create_engine(url,hide_parameters=True)
    opts=make_url(url).update_query_dict({'options':'-csearch_path='+schema})
    with engine.begin() as c: c.execute(text('CREATE SCHEMA "'+schema+'"'))
    try:
        m=MockTMS();m.lost=True
        cfg=Settings(database_url=opts.render_as_string(hide_password=False),redis_url=os.environ.get('TEST_REDIS_URL',''),encryption_key=Fernet.generate_key().decode(),fingerprint_key=uuid.uuid4().hex+'f'*8,admin_token='a'*40,allow_local_limiter=not bool(os.environ.get('TEST_REDIS_URL')),eval_enabled=True,retry_window_seconds=120)
        from concurrent.futures import ThreadPoolExecutor
        with TestClient(create_app(cfg,httpx.MockTransport(m))) as api:
            cid=start(api);turn(api,cid,date_slot())
            with ThreadPoolExecutor(max_workers=2) as pool: list(pool.map(lambda _:turn(api,cid,'yes'),range(2)))
            assert len(m.applied)==1 and len(set(k for k,_,_ in m.writes))==1
        with TestClient(create_app(cfg,httpx.MockTransport(m))) as api:
            assert turn(api,cid,'yes')==[]
            with api.app.state.service.store.tx() as db:
                rows=db.execute(select(operations)).mappings().all()
                assert len(rows)==1 and rows[0]['status']=='APPLIED'
            assert api.get('/api/admin/conversations/'+cid+'/timeline',headers=ADMIN).status_code==200
    finally:
        with engine.begin() as c: c.execute(text('DROP SCHEMA "'+schema+'" CASCADE'))
        engine.dispose()

@pytest.mark.asyncio
async def test_redis_shared_key_limit_and_cooldown():
    url=os.environ.get('TEST_REDIS_URL')
    if not url: pytest.skip('Set TEST_REDIS_URL to disposable Redis instance')
    a,b=RedisLimiter(url,28),RedisLimiter(url,28)
    key,other=uuid.uuid4().hex,uuid.uuid4().hex
    try:
        await asyncio.gather(*( (a if i%2 else b).acquire(key) for i in range(28)))
        waiting=asyncio.create_task(a.acquire(key))
        await asyncio.sleep(.1); assert not waiting.done()
        await asyncio.wait_for(b.acquire(other),1)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError): await waiting
        cool=uuid.uuid4().hex; await a.cooldown(cool,.3)
        candidate=asyncio.create_task(b.acquire(cool)); await asyncio.sleep(.05);assert not candidate.done()
        await asyncio.wait_for(candidate,2)
    finally:
        await a.close();await b.close()

def test_postgres_phase4_channel_and_metrics():
    url=os.environ.get('TEST_DATABASE_URL')
    if not url:pytest.skip('Set TEST_DATABASE_URL to disposable PostgreSQL instance')
    schema='phase4_'+uuid.uuid4().hex
    engine=create_engine(url,hide_parameters=True)
    opts=make_url(url).update_query_dict({'options':'-csearch_path='+schema})
    with engine.begin() as c:c.execute(text('CREATE SCHEMA "'+schema+'"'))
    try:
        cfg=Settings(database_url=opts.render_as_string(hide_password=False),redis_url=os.environ.get('TEST_REDIS_URL',''),encryption_key=Fernet.generate_key().decode(),fingerprint_key=uuid.uuid4().hex+'f'*8,admin_token='a'*40,allow_local_limiter=not bool(os.environ.get('TEST_REDIS_URL')),eval_enabled=True,retry_window_seconds=120)
        m=MockTMS()
        with TestClient(create_app(cfg,httpx.MockTransport(m))) as api:
            cid=start(api)
            from test_phase4 import invite
            a=invite(api,cid)
            assert api.get('/api/chat',headers=a).json()['id']==cid
            assert api.post('/api/chat/messages',headers=a,json={'text':date_slot()}).json()['state']=='AWAITING_CONFIRMATION'
            assert api.post('/api/chat/messages',headers=a,json={'text':'yes'}).json()['state']=='RESOLVED'
            assert api.get('/api/admin/metrics',headers=ADMIN).json()['rescued']==1
            assert len(m.applied)==1
    finally:
        with engine.begin() as c:c.execute(text('DROP SCHEMA "'+schema+'" CASCADE'))
        engine.dispose()

def test_postgres_brand_configuration_persists_across_restart():
    url=os.environ.get('TEST_DATABASE_URL')
    if not url:pytest.skip('Set TEST_DATABASE_URL to disposable PostgreSQL instance')
    schema='g2_'+uuid.uuid4().hex
    engine=create_engine(url,hide_parameters=True)
    opts=make_url(url).update_query_dict({'options':'-csearch_path='+schema})
    with engine.begin() as c:c.execute(text('CREATE SCHEMA "'+schema+'"'))
    try:
        cfg=Settings(database_url=opts.render_as_string(hide_password=False),redis_url=os.environ.get('TEST_REDIS_URL',''),encryption_key=Fernet.generate_key().decode(),fingerprint_key=uuid.uuid4().hex+'f'*8,admin_token='a'*40,allow_local_limiter=not bool(os.environ.get('TEST_REDIS_URL')),eval_enabled=True,retry_window_seconds=120)
        m=MockTMS()
        with TestClient(create_app(cfg,httpx.MockTransport(m))) as api:
            cid=start(api)
            from test_g2 import config
            p,b=config(api,cid,tone='formal',allowed_actions=['REATTEMPT'])
            assert p['revision']==1
        with TestClient(create_app(cfg,httpx.MockTransport(m))) as api:
            d=api.get('/api/admin/conversations/'+cid,headers=ADMIN).json()
            assert d['brand_policy']['tone']=='formal' and d['brand_policy']['allowed_actions']==['REATTEMPT']
            assert 'support specialist' in turn(api,cid,'prepaid')[0]['text'] and not m.writes
    finally:
        with engine.begin() as c:c.execute(text('DROP SCHEMA "'+schema+'" CASCADE'))
        engine.dispose()

def test_postgres_voice_callbacks_survive_restart():
    url=os.environ.get('TEST_DATABASE_URL')
    if not url:pytest.skip('Set TEST_DATABASE_URL to disposable PostgreSQL instance')
    schema='voice_'+uuid.uuid4().hex
    engine=create_engine(url,hide_parameters=True)
    opts=make_url(url).update_query_dict({'options':'-csearch_path='+schema})
    with engine.begin() as c:c.execute(text('CREATE SCHEMA "'+schema+'"'))
    try:
        from test_voice import ACCOUNT,TOKEN,NUMBER,FROM,BASE,VoiceMock,initiate,signed
        cfg=Settings(database_url=opts.render_as_string(hide_password=False),redis_url=os.environ.get('TEST_REDIS_URL',''),encryption_key=Fernet.generate_key().decode(),fingerprint_key=uuid.uuid4().hex+'f'*8,admin_token='a'*40,allow_local_limiter=not bool(os.environ.get('TEST_REDIS_URL')),eval_enabled=True,retry_window_seconds=120,voice_enabled=True,voice_sid=ACCOUNT,voice_token=TOKEN,voice_from=FROM,voice_public_base=BASE,voice_allowlist=NUMBER)
        m=MockTMS();vm=VoiceMock()
        with TestClient(create_app(cfg,httpx.MockTransport(m),voice_transport=httpx.MockTransport(vm))) as api:
            cid=start(api);ident=initiate(api,cid)
            assert signed(api,ident,'start').status_code==200
            assert signed(api,ident,'turn/0',{'Digits':'1'}).status_code==200
            r=signed(api,ident,'turn/1',{'SpeechResult':date_slot()});assert r.status_code==200 and not m.writes
        with TestClient(create_app(cfg,httpx.MockTransport(m),voice_transport=httpx.MockTransport(vm))) as api:
            assert signed(api,ident,'turn/2',{'Digits':'1'}).status_code==200
            assert signed(api,ident,'turn/2',{'Digits':'1'}).status_code==200
            assert len(m.applied)==1 and len(vm.requests)==1
            assert signed(api,ident,'status',{'CallStatus':'completed'}).status_code==204
            assert api.get('/api/admin/voice/calls/'+cid,headers=ADMIN).json()['call']['status']=='completed'
    finally:
        with engine.begin() as c:c.execute(text('DROP SCHEMA "'+schema+'" CASCADE'))
        engine.dispose()

def test_postgres_managed_dsn_and_redis_maintenance(tmp_path):
    url=os.environ.get('TEST_DATABASE_URL')
    redis=os.environ.get('TEST_REDIS_URL')
    if not url or not redis:pytest.skip('Disposable PG and Redis required')
    schema='release_'+uuid.uuid4().hex
    engine=create_engine(url,hide_parameters=True)
    opts=make_url(url).update_query_dict({'options':'-csearch_path='+schema})
    with engine.begin() as c:c.execute(text('CREATE SCHEMA "'+schema+'"'))
    try:
        # Managed Postgres vendors issue plain postgresql://; the app must select psycopg3.
        uri=opts.render_as_string(hide_password=False).replace('postgresql+psycopg://','postgresql://')
        cfg=Settings(database_url=uri,redis_url=redis,encryption_key=Fernet.generate_key().decode(),fingerprint_key=uuid.uuid4().hex+'f'*8,admin_token='a'*40,eval_enabled=True,maintenance_token='m'*40)
        m=MockTMS()
        with TestClient(create_app(cfg,httpx.MockTransport(m))) as api:
            cid=start(api)
            assert api.get('/healthz').status_code==200
            assert api.post('/api/maintenance/tick',headers={'Authorization':'Bearer '+'m'*40}).json()['status']=='ok'
            # A pre-existing lease prevents duplicate multi-instance scheduled work.
            import redis as redis_client
            r=redis_client.Redis.from_url(redis)
            assert r.set('ndr:maintenance:lease','test-owner',nx=True,ex=20)
            try:assert api.post('/api/maintenance/tick',headers={'Authorization':'Bearer '+'m'*40}).json()['status']=='busy'
            finally:r.delete('ndr:maintenance:lease');r.close()
    finally:
        with engine.begin() as c:c.execute(text('DROP SCHEMA "'+schema+'" CASCADE'))
        engine.dispose()
