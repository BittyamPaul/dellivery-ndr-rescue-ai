from test_backend import MockTMS,setup,start,turn,date_slot,ADMIN
from app.store import conversations,operations
from sqlalchemy import select,update
from app.policy import opening

class Brands(MockTMS):
    def event(self,awb='SYNTHETIC-AWB',ndr='event',reason='CUSTOMER_NOT_REACHABLE'):
        e=super().event(awb,ndr+'-'+awb,reason)
        e['brand']='Alternate' if awb.startswith('ALT') else 'Synthetic'
        e['customer']['preferred_language']='Hindi' if awb.startswith('HINDI') else 'English'
        return e

def config(c,cid,**kw):
    d=c.get('/api/admin/conversations/'+cid,headers=ADMIN).json()
    body=dict(tenant=d['tenant'],brand=d['brand'],tone='friendly',languages=['English'],default_language='English',allowed_actions=['REATTEMPT','ADDRESS'])
    body.update(kw)
    r=c.put('/api/admin/brand-policies',headers=ADMIN,json=body);assert r.status_code==200,r.text
    return r.json(),body

def test_config_validation_and_persistence(tmp_path):
    with setup(tmp_path,Brands()) as c:
        cid=start(c);p,b=config(c,cid)
        assert p['revision']==1 and p['allowed_actions']==['REATTEMPT','ADDRESS']
        assert c.get('/api/admin/brand-policies').status_code==401
        assert c.put('/api/admin/brand-policies',json=b).status_code==401
        for v in ({'allowed_actions':['OPT_OUT']},{'allowed_actions':['REFUND']},{'default_language':'Tamil'},{'languages':[]},{'tone':'system prompt'},{'languages':['English','English']}):
            assert c.put('/api/admin/brand-policies',headers=ADMIN,json=b|v).status_code==422
        assert c.put('/api/admin/brand-policies',headers=ADMIN,json=b|{'brand':'Unknown'}).status_code==404
        data=c.get('/api/admin/brand-policies',headers=ADMIN).json()
        assert data['items'][0]['revision']==1 and data['always_allowed']==['OPT_OUT']
    # Same persisted database and same key in existing app config tested through direct read above; separate brand test below.
def test_tone_fallback_language_restriction_and_brand_isolation(tmp_path):
    m=Brands()
    with setup(tmp_path,m) as c:
        cid=start(c);config(c,cid)
        fresh=start(c,'HINDI-NEW')
        d=c.get('/api/admin/conversations/'+fresh,headers=ADMIN).json()
        assert d['language']=='English' and 'Happy to help!' in d['messages'][0]['text']
        # Restriction affects only the configured tenant/brand.
        alternate=start(c,'ALT-NEW');ad=c.get('/api/admin/conversations/'+alternate,headers=ADMIN).json()
        assert ad['brand_policy']['revision']==0 and 'Happy to help!' not in ad['messages'][0]['text']
        result=turn(c,fresh,'prepaid')
        assert 'support specialist' in result[0]['text'] and not m.writes
        assert c.get('/api/admin/conversations/'+fresh,headers=ADMIN).json()['owner']=='human'
        # Opt-out always works despite policy's allowed-action list.
        assert turn(c,fresh,'STOP') and m.writes[-1][1].endswith('/opt-out')
def test_restriction_change_after_proposal_blocks_confirmation(tmp_path):
    m=Brands()
    with setup(tmp_path,m) as c:
        cid=start(c);turn(c,cid,'prepaid')
        assert not m.writes
        config(c,cid)
        result=turn(c,cid,'yes')
        assert 'support specialist' in result[0]['text'] and not m.writes
        d=c.get('/api/admin/conversations/'+cid,headers=ADMIN).json()
        assert d['owner']=='human' and not d['operations']
def test_allowed_action_follows_existing_confirmation_guards(tmp_path):
    m=Brands()
    with setup(tmp_path,m) as c:
        cid=start(c);config(c,cid,tone='formal')
        assert 'Thank you for your cooperation.' in turn(c,cid,date_slot())[0]['text']
        assert not m.writes
        assert 'successfully' in turn(c,cid,'yes')[0]['text']
        assert len(m.applied)==1
        turn(c,cid,'yes');assert len(m.applied)==1
def test_unsupported_language_handoff_stop_and_mandatory_safety(tmp_path):
    m=Brands()
    with setup(tmp_path,m) as c:
        cid=start(c);config(c,cid)
        reply=turn(c,cid,'कल शाम डिलीवरी करें')[0]['text']
        assert 'supports English' in reply and 'support specialist' in reply
        assert not m.writes
        assert turn(c,cid,'செய்தி அனுப்பாதீர்கள்') and m.writes[-1][1].endswith('/opt-out')
def test_policy_disabled_queued_action_cancelled(tmp_path):
    m=Brands()
    with setup(tmp_path,m) as c:
        cid=start(c);turn(c,cid,'prepaid')
        store=c.app.state.service.store
        with store.tx() as db:
            v,e=store.context(db,cid,True);action,payload,_=store.vault.open(v['proposal_enc']);ident=store.enqueue(db,v,e,action,payload,v['revision'])
            db.execute(update(conversations).where(conversations.c.id==cid).values(state='EXECUTING',proposal_enc=None))
        config(c,cid)
        c.post('/api/admin/recover',headers=ADMIN)
        with store.tx() as db:
            assert db.execute(select(operations.c.status).where(operations.c.id==ident)).scalar_one()=='CANCELLED'
        assert not m.writes
        assert c.get('/api/admin/conversations/'+cid,headers=ADMIN).json()['owner']=='human'
def test_config_scope_same_brand_other_tenant(tmp_path):
    with setup(tmp_path,Brands()) as c:
        cid=start(c);p,b=config(c,cid)
        store=c.app.state.service.store
        tenant=store.tenant('different-synthetic-key')
        event=Brands().event('OTHER-TENANT')
        lang,msg=opening(event);other,_=store.ingest(tenant,event,lang,msg)
        d=c.get('/api/admin/conversations/'+other,headers=ADMIN).json()
        assert d['tenant']!=b['tenant'] and d['brand']==b['brand']
        assert d['brand_policy']['revision']==0
def test_refund_no_promise_even_friendly(tmp_path):
    with setup(tmp_path,Brands()) as c:
        cid=start(c);config(c,cid)
        assert 'cannot promise refunds' in turn(c,cid,'give me a refund')[0]['text']
        assert not c.app.state.service.store.pending()
