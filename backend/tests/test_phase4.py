import time
from sqlalchemy import select,update
from test_backend import MockTMS,setup,start,turn,date_slot,ADMIN,KEY
from app.store import chat_grants,conversations,operations

class DistinctTMS(MockTMS):
    def event(self,awb="SYNTHETIC-AWB",ndr="synthetic-ndr",reason="CUSTOMER_NOT_REACHABLE"):
        return super().event(awb,ndr+"-"+awb,reason)

def invite(c,cid):
    r=c.post(f'/api/admin/conversations/{cid}/invite',headers=ADMIN)
    assert r.status_code==200,r.text
    return {'Authorization':'Bearer '+r.json()['url'].split('#',1)[1]}

def test_web_pages_and_scoped_chat(tmp_path):
    with setup(tmp_path,DistinctTMS()) as c:
        for path in ('/','/ops','/chat','/assets/ops.js','/assets/chat.js','/assets/style.css'):
            r=c.get(path);assert r.status_code==200 and r.headers['cache-control']=='no-store'
            assert "script-src 'self'" in r.headers['content-security-policy']
        assert c.get('/assets/../main.py').status_code==404
        assert c.get('/api/chat').status_code==401
        cid=start(c);second=start(c,'OTHER-SHIPMENT')
        a,b=invite(c,cid),invite(c,second)
        assert c.get('/api/chat',headers=a).json()['id']==cid
        assert c.get('/api/chat',headers=b).json()['id']==second
        assert c.get('/api/admin/conversations/'+second,headers=a).status_code==401
        assert c.get('/api/admin/conversations/'+cid).status_code==401
        assert c.get('/api/admin/metrics',headers=a).status_code==401
        assert c.get('/api/chat',headers=ADMIN).status_code==401
        with c.app.state.service.store.tx() as db:
            assert all(a['Authorization'][7:] not in str(r) for r in db.execute(select(chat_grants)).mappings())
        rotated=invite(c,cid)
        assert c.get('/api/chat',headers=a).status_code==401
        assert c.get('/api/chat',headers=rotated).status_code==200
        with c.app.state.service.store.tx() as db:
            db.execute(update(chat_grants).where(chat_grants.c.conversation==cid).values(expires=time.time()-1))
        assert c.get('/api/chat',headers=rotated).status_code==401

def test_customer_chat_confirmation_and_dashboard_metrics(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c); a=invite(c,cid)
        def send(text):
            r=c.post('/api/chat/messages',headers=a,json={'text':text});assert r.status_code==200,r.text;return r.json()
        d=send(date_slot());assert d['state']=='AWAITING_CONFIRMATION' and not m.writes
        d=send('yes');assert d['state']=='RESOLVED' and len(m.applied)==1
        assert send('yes')['state']=='RESOLVED' and len(m.applied)==1
        assert c.get('/api/admin/conversations/'+cid,headers=ADMIN).json()['operations'][0]['status']=='APPLIED'
        k=c.get('/api/admin/metrics',headers=ADMIN).json()
        assert (k['contacted'],k['responded'],k['resolved'],k['rescued'],k['rescued_pct'])==(1,1,1,1,100)
        assert k['median_resolution_minutes'] is not None and k['p90_resolution_minutes'] is not None
        assert c.get('/api/admin/metrics?state=OPTED_OUT',headers=ADMIN).json()['rescued_pct']==0
        q=c.get('/api/admin/conversations?state=RESOLVED&language=English',headers=ADMIN).json()
        assert q['total']==1 and q['items'][0]['id']==cid

def test_human_takeover_reply_release_and_stop(tmp_path):
    m=MockTMS()
    with setup(tmp_path,m) as c:
        cid=start(c);a=invite(c,cid);p='/api/admin/conversations/'+cid
        assert c.post(p+'/reply',headers=ADMIN,json={'text':'Hi'}).status_code==409
        turn(c,cid,date_slot())
        assert c.post(p+'/takeover',headers=ADMIN).json()['owner']=='human'
        before=len(c.get('/api/chat',headers=a).json()['messages'])
        d=c.post('/api/chat/messages',headers=a,json={'text':'yes'}).json()
        assert len(d['messages'])==before+1 and not m.writes
        assert c.post(p+'/reply',headers=ADMIN,json={'text':'A specialist is reviewing your request.'}).status_code==200
        assert c.get('/api/chat',headers=a).json()['messages'][-1]['sender']=='human'
        assert c.post(p+'/release',headers=ADMIN).json()['owner']=='agent'
        assert c.post('/api/chat/messages',headers=a,json={'text':'yes'}).json()['state']=='COLLECTING'
        assert not m.writes
        c.post(p+'/takeover',headers=ADMIN)
        d=c.post('/api/chat/messages',headers=a,json={'text':'STOP'}).json()
        assert d['suppressed'] and d['state']=='OPTED_OUT' and len(m.applied)==1
        assert c.post(p+'/reply',headers=ADMIN,json={'text':'Hi'}).status_code==409
        assert c.post(p+'/release',headers=ADMIN).status_code==409
        assert c.post(p+'/invite',headers=ADMIN).status_code==409
        assert c.post('/api/chat/messages',headers=a,json={'text':'hello'}).json()['messages']==d['messages']

def test_release_requires_reconciliation(tmp_path):
    m=MockTMS();m.lost=True
    with setup(tmp_path,m,window=0) as c:
        cid=start(c);turn(c,cid,date_slot());turn(c,cid,'yes')
        p='/api/admin/conversations/'+cid
        assert c.post(p+'/takeover',headers=ADMIN).status_code==200
        assert c.post(p+'/release',headers=ADMIN).status_code==409
        assert len(m.writes)==1

def test_filtered_paginated_queue(tmp_path):
    with setup(tmp_path,DistinctTMS()) as c:
        first=start(c);second=start(c,'OTHER')
        q=c.get('/api/admin/conversations?limit=1',headers=ADMIN).json()
        assert q['total']==2 and len(q['items'])==1
        r=c.get('/api/admin/conversations?limit=1&offset=1',headers=ADMIN).json()
        assert r['items'][0]['id']!=q['items'][0]['id']
        c.post('/api/admin/conversations/'+first+'/takeover',headers=ADMIN)
        q=c.get('/api/admin/conversations?owner=human',headers=ADMIN).json()
        assert q['total']==1 and q['items'][0]['id']==first
        assert c.get('/api/admin/metrics?owner=human',headers=ADMIN).json()['awaiting_human']==1
        assert c.get('/api/admin/conversations?tenant=bogus',headers=ADMIN).json()['total']==0

def test_metrics_fixture_multiple_durations(tmp_path):
    m=DistinctTMS()
    with setup(tmp_path,m) as c:
        first=start(c);second=start(c,'SECOND');third=start(c,'THIRD')
        for cid in (first,second):
            turn(c,cid,date_slot());turn(c,cid,'yes')
        with c.app.state.service.store.tx() as db:
            for cid,minutes in [(first,2),(second,8)]:
                db.execute(update(conversations).where(conversations.c.id==cid).values(created=1000,resolved=1000+minutes*60))
        k=c.get('/api/admin/metrics',headers=ADMIN).json()
        assert (k['total'],k['contacted'],k['resolved'],k['rescued'],k['rescued_pct'])==(3,3,2,2,66.7)
        assert k['median_resolution_minutes']==5 and k['p90_resolution_minutes']==8
        assert c.get('/api/admin/metrics?state=COLLECTING',headers=ADMIN).json()['median_resolution_minutes'] is None
