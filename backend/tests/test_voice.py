import base64,hashlib,hmac,time,xml.etree.ElementTree as ET
from urllib.parse import parse_qs,urlencode,urlsplit
import httpx,pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from test_backend import MockTMS,setup,start,date_slot,turn,ADMIN
from app.config import Settings
from app.main import create_app
from app.store import voice_calls,voice_steps,conversations
from sqlalchemy import select,update
ACCOUNT='AC'+'1'*32;TOKEN='synthetic-voice-token-for-tests';CALL='CA'+'2'*32;NUMBER='+12025550100';FROM='+15005550006';BASE='https://voice.example.invalid'
class VoiceMock:
    def __init__(self,fail=False):self.requests=[];self.fail=fail
    def __call__(self,r):
        self.requests.append((r.url.path,parse_qs(r.content.decode())))
        assert r.url.host=='api.twilio.com' and r.url.path.endswith('/Calls.json')
        if self.fail:raise httpx.ReadTimeout('Synthetic lost call-create response',request=r)
        return httpx.Response(201,json={'sid':CALL,'status':'queued'})
def config(tmp_path,**kw):
    defaults=dict(database_url='sqlite:///'+str(tmp_path/'voice.db'),encryption_key=Fernet.generate_key().decode(),fingerprint_key='f'*40,admin_token='a'*40,allow_local_limiter=True,eval_enabled=True,voice_enabled=True,voice_sid=ACCOUNT,voice_token=TOKEN,voice_from=FROM,voice_public_base=BASE,voice_allowlist=NUMBER)
    return Settings(**(defaults|kw))
def api_setup(tmp_path,m,vm,**kw):return TestClient(create_app(config(tmp_path,**kw),httpx.MockTransport(m),voice_transport=httpx.MockTransport(vm)))
def initiate(c,cid):
    p=c.post('/api/admin/voice/calls',headers=ADMIN,json={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True})
    assert p.status_code==200,p.text;return p.json()['call_id']
def signed(c,id,suffix,params=None,sid=CALL,tamper=False):
    path='/api/voice/'+id+'/'+suffix
    data={'AccountSid':ACCOUNT,'CallSid':sid}|(params or {})
    sig=base64.b64encode(hmac.new(TOKEN.encode(),(BASE+path+''.join(k+data[k] for k in sorted(data))).encode(),hashlib.sha1).digest()).decode()
    if tamper:sig='bad'
    return c.post(path,data=data,headers={'X-Twilio-Signature':sig})
def gather(r):
    assert r.status_code==200,r.text;root=ET.fromstring(r.text);return root.find('Gather')
def test_disabled_and_consent(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c)
        assert c.get('/api/admin/voice/config',headers=ADMIN).json()['enabled'] is False
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True}).status_code==404
def test_live_dispatch_contract_signature_and_confirm(tmp_path):
    m=MockTMS();vm=VoiceMock()
    with api_setup(tmp_path,m,vm) as c:
        cid=start(c);body={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True}
        assert c.post('/api/admin/voice/calls',json=body).status_code==401
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json=body|{'consent_confirmed':False}).status_code==403
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json=body|{'to':'+12025550101'}).status_code==403
        assert not vm.requests
        id=initiate(c,cid)
        assert len(vm.requests)==1
        f=vm.requests[0][1]
        assert f['To']==[NUMBER] and f['From']==[FROM] and f['Record']==['false'] and f['TimeLimit']==['180']
        assert f['Url']==[BASE+'/api/voice/'+id+'/start']
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json=body).status_code==409
        assert signed(c,id,'start',tamper=True).status_code==403
        assert signed(c,id,'start',sid='CA'+'3'*32).status_code==403
        g=gather(signed(c,id,'start'));assert g.attrib['input']=='dtmf' and 'consent' not in g.attrib
        assert 'parcel' not in ''.join(g.itertext()).lower()
        g=gather(signed(c,id,'turn/0',{'Digits':'1'}));assert g.attrib['input']=='speech dtmf'
        g=gather(signed(c,id,'turn/1',{'SpeechResult':date_slot()}));assert g.attrib['input']=='dtmf';assert not m.writes
        g=gather(signed(c,id,'turn/2',{'SpeechResult':'yes'}));assert g.attrib['input']=='dtmf';assert not m.writes
        r=signed(c,id,'turn/3',{'Digits':'1'});assert ET.fromstring(r.text).find('Hangup') is not None
        assert len(m.applied)==1
        signed(c,id,'turn/3',{'Digits':'1'});assert len(m.applied)==1 and len(vm.requests)==1
        assert signed(c,id,'status',{'CallStatus':'completed'}).status_code==204
        assert c.get('/api/admin/voice/calls/'+cid,headers=ADMIN).json()['call']['status']=='completed'
        timeline=c.get('/api/admin/conversations/'+cid+'/timeline',headers=ADMIN).json()['events']
        assert any(e['kind']=='VOICE_CONSENT_ACCEPTED' for e in timeline)
        with c.app.state.service.store.tx() as db:
            assert NUMBER not in str(db.execute(select(voice_calls)).mappings().all())
            assert 'Press 1' not in str(db.execute(select(voice_steps)).mappings().all())
def test_trial_dispatch_keeps_signed_consent_and_confirmation(tmp_path):
    m=MockTMS();vm=VoiceMock()
    with api_setup(tmp_path,m,vm,voice_trial_mode=True) as c:
        cid=start(c);body={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True}
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json=body|{'consent_confirmed':False}).status_code==403
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json=body|{'to':'+12025550101'}).status_code==403
        assert not vm.requests
        id=initiate(c,cid)
        f=vm.requests[0][1]
        assert set(f)=={'To','From','Url','StatusCallback'} and f['To']==[NUMBER] and f['From']==[FROM]
        assert f['Url'][0].startswith(BASE+'/api/voice/'+id+'/start?cap=') and f['StatusCallback']==[BASE+'/api/voice/'+id+'/status']
        assert signed(c,id,'start',tamper=True).status_code==403
        assert gather(signed(c,id,'start')).attrib['input']=='dtmf'
        assert gather(signed(c,id,'turn/0',{'Digits':'1'})).attrib['input']=='speech dtmf'
        assert gather(signed(c,id,'turn/1',{'SpeechResult':date_slot()})).attrib['input']=='dtmf'
        assert not m.writes
        signed(c,id,'turn/2',{'Digits':'1'})
        assert len(m.applied)==1
        signed(c,id,'turn/2',{'Digits':'1'})
        assert len(m.applied)==1 and len(vm.requests)==1

def test_trial_rejection_retains_only_numeric_diagnostic(tmp_path):
    m=MockTMS()
    def reject(r):return httpx.Response(400,json={'code':21220,'message':'private '+NUMBER})
    with api_setup(tmp_path,m,reject,voice_trial_mode=True) as c:
        cid=start(c)
        r=c.post('/api/admin/voice/calls',headers=ADMIN,json={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True})
        assert r.json()['status']=='rejected'
        events=c.get('/api/admin/conversations/'+cid+'/timeline',headers=ADMIN).json()['events']
        rejected=[e for e in events if e['kind']=='VOICE_DISPATCH_REJECTED']
        assert len(rejected)==1 and rejected[0]['detail']=='HTTP 400; Twilio code 21220'
        assert NUMBER not in str(events) and not m.writes

def test_stale_voice_confirmation_cannot_confirm_chat_proposal(tmp_path):
    m=MockTMS()
    with api_setup(tmp_path,m,VoiceMock()) as c:
        cid=start(c);id=initiate(c,cid);signed(c,id,'start');signed(c,id,'turn/0',{'Digits':'1'})
        signed(c,id,'turn/1',{'SpeechResult':date_slot()})
        turn(c,cid,date_slot().replace('evening','morning'))
        r=signed(c,id,'turn/2',{'Digits':'1'})
        assert not m.writes and 'morning' in r.text
        assert gather(r).attrib['input']=='dtmf'
        signed(c,id,'turn/3',{'Digits':'1'})
        assert len(m.applied)==1 and m.writes[-1][2]['slot']=='morning'
def test_reminder_then_human_and_stop(tmp_path):
    m=MockTMS()
    with api_setup(tmp_path,m,VoiceMock()) as c:
        cid=start(c);id=initiate(c,cid);signed(c,id,'start');signed(c,id,'turn/0',{'Digits':'1'})
        assert gather(signed(c,id,'turn/1')) is not None
        r=signed(c,id,'turn/2');assert ET.fromstring(r.text).find('Hangup') is not None
        d=c.get('/api/admin/conversations/'+cid,headers=ADMIN).json();assert d['owner']=='human' and not m.writes
        events=c.get('/api/admin/conversations/'+cid+'/timeline',headers=ADMIN).json()['events']
        assert sum(e['kind']=='VOICE_REMINDER_CREATED' for e in events)==1
        assert any(e['kind']=='VOICE_NO_REPLY_HANDOFF' for e in events)

def test_stop_during_voice_and_optout_blocks_call(tmp_path):
    m=MockTMS()
    with api_setup(tmp_path,m,VoiceMock()) as c:
        cid=start(c);id=initiate(c,cid);signed(c,id,'start');signed(c,id,'turn/0',{'Digits':'1'})
        r=signed(c,id,'turn/1',{'Digits':'9'});assert ET.fromstring(r.text).find('Hangup') is not None
        assert len(m.applied)==1 and m.writes[-1][1].endswith('/opt-out')
        d=c.get('/api/admin/conversations/'+cid,headers=ADMIN).json()
        assert d['suppressed']
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True}).status_code==409
def test_no_consent_and_unknown_dispatch_no_retry(tmp_path):
    m=MockTMS();vm=VoiceMock(fail=True)
    with api_setup(tmp_path,m,vm) as c:
        cid=start(c);r=c.post('/api/admin/voice/calls',headers=ADMIN,json={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True})
        assert r.json()['status']=='unknown' and len(vm.requests)==1
        assert c.post('/api/admin/voice/calls',headers=ADMIN,json={'conversation_id':cid,'to':NUMBER,'consent_confirmed':True}).status_code==409
        assert len(vm.requests)==1 and not m.writes
def test_declined_pickup_does_not_disclose_shipment(tmp_path):
    m=MockTMS()
    with api_setup(tmp_path,m,VoiceMock()) as c:
        cid=start(c);id=initiate(c,cid);signed(c,id,'start')
        r=signed(c,id,'turn/0',{'Digits':'2'})
        assert ET.fromstring(r.text).find('Hangup') is not None and 'parcel' not in r.text.lower()
        assert not m.writes
@pytest.mark.parametrize('language,locale',[('English','en-IN'),('Hindi','hi-IN'),('Hinglish','en-IN'),('Tamil','ta-IN')])
def test_native_voice_locales(tmp_path,language,locale):
    class Local(MockTMS):
        def event(self,*args,**kwargs):
            e=super().event(*args,**kwargs);e['customer']['preferred_language']=language;return e
    with api_setup(tmp_path,Local(),VoiceMock()) as c:
        cid=start(c);id=initiate(c,cid);r=signed(c,id,'start')
        assert gather(r).find('Say').attrib['language']==locale
        r=signed(c,id,'turn/0',{'Digits':'1'});assert gather(r).find('Say').attrib['language']==locale


def test_trial_get_pickup_requires_exact_signed_query(tmp_path):
    m=MockTMS();vm=VoiceMock()
    with api_setup(tmp_path,m,vm,voice_trial_mode=True) as c:
        cid=start(c);id=initiate(c,cid);path='/api/voice/'+id+'/start'
        query=urlencode({'AccountSid':ACCOUNT,'CallSid':CALL,'From':NUMBER})
        sig=base64.b64encode(hmac.new(TOKEN.encode(),(BASE+path+'?'+query).encode(),hashlib.sha1).digest()).decode()
        assert c.get(path+'?'+query).status_code==403
        assert c.get(path+'?'+query,headers={'X-Twilio-Signature':'bad'}).status_code==403
        assert c.get(path+'?'+query+'&Digits=1',headers={'X-Twilio-Signature':sig}).status_code==403
        assert c.get(path+'?'+query+'&CallSid='+CALL,headers={'X-Twilio-Signature':sig}).status_code==400
        r=c.get(path+'?'+query,headers={'X-Twilio-Signature':sig});assert gather(r).attrib['input']=='dtmf'
        assert gather(signed(c,id,'turn/0',{'Digits':'1'})).attrib['input']=='speech dtmf'
        assert not m.writes and len(vm.requests)==1

def test_nontrial_get_pickup_not_accepted(tmp_path):
    with api_setup(tmp_path,MockTMS(),VoiceMock()) as c:
        cid=start(c);id=initiate(c,cid)
        assert c.get('/api/voice/'+id+'/start').status_code==400


def trial_path(full):
    u=urlsplit(full);return u.path+'?'+u.query

def test_trial_proxy_capability_is_scoped_expiring_and_bound(tmp_path):
    from app.voice import trial_capability
    m=MockTMS();vm=VoiceMock()
    with api_setup(tmp_path,m,vm,voice_trial_mode=True) as c:
        cid=start(c);id=initiate(c,cid);path=trial_path(vm.requests[0][1]['Url'][0]);base=path.split('?')[0]
        data={'AccountSid':ACCOUNT,'CallSid':CALL}
        assert c.post(base,data=data).status_code==403
        assert c.post(path+'x',data=data).status_code==403
        assert c.post(path,data=data|{'CallSid':'CA'+'3'*32}).status_code==403
        assert c.post(path,data=data|{'AccountSid':'AC'+'9'*32}).status_code==403
        assert c.post(path,data=data,headers={'X-Twilio-Signature':'invalid'}).status_code==403
        cfg=config(tmp_path,voice_trial_mode=True)
        expired=trial_capability(cfg,id,'start',1)
        assert c.post(base+'?cap='+expired,data=data).status_code==403
        assert c.post(path.replace('/start?','/status?'),data=data|{'CallStatus':'completed'}).status_code in (400,403)
        assert c.post(path.replace('/start?','/turn/0?'),data=data|{'Digits':'1'}).status_code==403
        g=gather(c.post(path,data=data));consent_path=trial_path(g.attrib['action'])
        assert consent_path!=path and g.attrib['input']=='dtmf'
        assert not m.writes
        g=gather(c.post(consent_path,data=data|{'Digits':'1'}));talk_path=trial_path(g.attrib['action'])
        assert g.attrib['input']=='speech dtmf'
        g=gather(c.post(talk_path,data=data|{'SpeechResult':date_slot()}));confirm_path=trial_path(g.attrib['action'])
        assert g.attrib['input']=='dtmf' and not m.writes
        assert c.post(confirm_path,data=data|{'Digits':'1'}).status_code==200
        assert len(m.applied)==1
        assert c.post(confirm_path,data=data|{'Digits':'1'}).status_code==200 and len(m.applied)==1
        assert len(vm.requests)==1
        assert signed(c,id,'status',{'CallStatus':'completed'}).status_code==204
        assert c.get('/api/admin/voice/calls/'+cid,headers=ADMIN).json()['call']['status']=='completed'

def test_trial_proxy_cannot_bind_unknown_sid(tmp_path):
    m=MockTMS();vm=VoiceMock(fail=True)
    with api_setup(tmp_path,m,vm,voice_trial_mode=True) as c:
        cid=start(c);id=initiate(c,cid);path=trial_path(vm.requests[0][1]['Url'][0])
        assert c.post(path,data={'AccountSid':ACCOUNT,'CallSid':CALL}).status_code==403
        assert not m.writes
