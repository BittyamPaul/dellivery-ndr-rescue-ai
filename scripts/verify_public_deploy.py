"""Opt-in public release smoke test; uses only newly created synthetic sandbox fixtures.
Requires verified owner deployment URL. No secrets, raw shipment IDs or customer text printed.
"""
import argparse,os,time,uuid
from urllib.parse import urlsplit
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import httpx
TMS='https://d2fx6o52qv8n2b.cloudfront.net'

def require(r,code,label):
    if r.status_code!=code:raise RuntimeError(label+' HTTP '+str(r.status_code))
    return r.json()
def read_retry(c,path,attempts=4):
    for i in range(attempts):
        try:
            r=c.get(path)
            if r.status_code not in (429,502,503,504):return r
        except httpx.HTTPError:
            if i==attempts-1:raise
        if i<attempts-1:time.sleep(3*(i+1))
    return r
def run(origin):
    u=urlsplit(origin)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):raise ValueError('Use the exact authorized public HTTPS origin')
    with httpx.Client(base_url=origin,timeout=90,follow_redirects=False) as api:
        began=time.perf_counter()
        assert require(read_retry(api,'/healthz'),200,'health')['status']=='ok'
        print('PASS public dependency health, observed seconds:',round(time.perf_counter()-began,2),flush=True)
        assert api.get('/ops').status_code==200 and api.get('/chat').status_code==200
        assert api.get('/api/admin/metrics').status_code==401 and api.get('/api/chat').status_code==401
        print('PASS public UI routes and private data gates',flush=True)
        with httpx.Client(base_url=TMS,timeout=25,follow_redirects=False) as t:
            key=require(t.post('/v1/sandbox/tenants',json={'name':'ndr-public-release-'+uuid.uuid4().hex[:10]}),201,'new disposable tenant')['api_key']
            t.headers['Authorization']='Bearer '+key
            for kind in ('reattempt','STOP'):
                awb=require(t.post('/v1/sandbox/ndr',json={'reason_code':'CUSTOMER_NOT_REACHABLE','language':'English','customer_name':'Synthetic Public Acceptance'}),201,'fresh disposable fixture')['awb']
                d=require(api.post('/api/eval/conversations',json={'awb':awb,'tms_api_key':key}),200,'exact start')
                assert set(d)=={'conversation_id','messages'} and d['messages']
                path='/api/eval/conversations/'+d['conversation_id']+'/messages'
                if kind=='reattempt':
                    day=datetime.now(ZoneInfo('Asia/Kolkata')).date();day+=timedelta(days=int(day.weekday()==6))
                    proposal=require(api.post(path,json={'text':day.isoformat()+' evening'}),200,'proposal')
                    assert set(proposal)=={'messages'} and proposal['messages']
                    before=require(read_retry(t,'/v1/shipments/'+awb),200,'before confirmation')
                    assert not any(x.get('event')=='REATTEMPT_SCHEDULED' for x in before['timeline'])
                    confirmed=require(api.post(path,json={'text':'yes'}),200,'confirmation')
                    assert set(confirmed)=={'messages'} and confirmed['messages']
                    duplicate=require(api.post(path,json={'text':'yes'}),200,'duplicate confirmation')
                    assert duplicate=={'messages':[]}
                    after=require(read_retry(t,'/v1/shipments/'+awb),200,'after confirmation')
                    assert sum(x.get('event')=='REATTEMPT_SCHEDULED' for x in after['timeline'])==1
                else:
                    assert require(api.post(path,json={'text':'STOP'}),200,'opt-out')['messages']
                    assert require(api.post(path,json={'text':'hello'}),200,'suppression')=={'messages':[]}
                    assert require(read_retry(t,'/v1/shipments/'+awb),200,'remote STOP')['opted_out'] is True
                print('PASS exact live public evaluator:',kind,flush=True)
            token=os.getenv('ADMIN_TOKEN')
            if token:
                q=require(api.get('/api/admin/conversations',headers={'Authorization':'Bearer '+token}),200,'private queue')
                assert 'items' in q
                print('PASS private operator queue access',flush=True)
    print('PASS public acceptance smoke; hidden judging and full availability period not established.',flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('url');args=p.parse_args()
    try:run(args.url)
    except Exception as e:
        print('Public acceptance failed:',str(e) if isinstance(e,RuntimeError) else type(e).__name__,flush=True)
        raise SystemExit(1)
