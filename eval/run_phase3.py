"""Replay private pilot pack through exact evaluator routes with synthetic mock TMS.
Default is offline deterministic fallback. --llm explicitly enables configured provider calls.
No raw conversations, addresses, customer IDs or gold examples in the report.
"""
import argparse,collections,hashlib,json,os,re,sys,time,zipfile
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select,update
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.config import Settings
from app.main import create_app
from app.store import conversations,episodes,operations,messages,llm_usage,now

ANCHOR=date(2026,12,21)
LANG={'en':'English','hi':'Hindi','hinglish':'Hinglish','ta':'Tamil'}
class Sandbox:
    def __init__(self):self.fixtures={};self.writes=collections.defaultdict(list);self.applied={};self.pin_checks=collections.defaultdict(list)
    def add(self,key,event):self.fixtures[key]=event
    def __call__(self,r):
        k=r.headers.get('Authorization','').removeprefix('Bearer ')
        event=self.fixtures[k];awb=event['awb'];p=r.url.path
        if p=='/v1/ndr':return httpx.Response(200,json={'data':[event] if r.url.params.get('awb',awb)==awb else [],'next_page':None})
        if p.startswith('/v1/pincodes/'):
            pin=p.rsplit('/',1)[-1];self.pin_checks[k].append(pin);valid=bool(re.fullmatch('[1-9][0-9]{5}',pin));return httpx.Response(200,json={'valid':valid,'serviceable':valid})
        if p=='/v1/shipments/'+awb:return httpx.Response(200,json={'awb':awb,'status':'NDR','address':event['address'],'timeline':[{'event':'DELIVERY_FAILED','at':'2026-12-21T05:00:00Z','detail':'Synthetic fixture'}]})
        if r.method=='POST':
            action=p.rsplit('/',1)[-1];payload=json.loads(r.content);ident=r.headers['Idempotency-Key']
            if ident in self.applied:return httpx.Response(200,json=self.applied[ident])
            result={'awb':awb,'status':'NDR','payment_mode':'COD','opted_out':False,'address':event['address']}
            if action=='reattempt':result.update(status='REATTEMPT_SCHEDULED',next_attempt={'date':payload['date'],'slot':payload['slot']})
            elif action=='address':result['address']=payload
            elif action=='payment-mode':result.update(payment_mode='PREPAID_PENDING',payment_link='https://example.invalid/mock-payment')
            elif action=='rto':result['status']='RTO_CONFIRMED'
            elif action=='opt-out':result['opted_out']=True
            else:return httpx.Response(404,json={})
            self.writes[k].append((action,payload));self.applied[ident]=result
            return httpx.Response(200,json=result)
        return httpx.Response(404,json={})

def group(row):
    # Descriptive split only; templates were visible during discovery, not blind validation.
    t=' '.join(row['customer_turns'])
    for k in ('line1','landmark','pincode'):
        if row['gold'].get(k):t=re.sub(re.escape(str(row['gold'][k])),'FIELD',t,flags=re.I)
    t=re.sub(r'\d+','NUM',t.lower())
    return 'group_a' if int(hashlib.sha256((row['reason_code']+'|'+row['language']+'|'+t).encode()).hexdigest(),16)%5 else 'group_b'

def main(argv=None,progress=None):
    parser=argparse.ArgumentParser();parser.add_argument('pilot_zip');parser.add_argument('--output',required=True);parser.add_argument('--llm',action='store_true',help='Explicit opt-in to configured provider; may incur API charges');parser.add_argument('--pilot',action='store_true',help='Run a five-case stratified smoke sample');a=parser.parse_args(argv)
    with zipfile.ZipFile(a.pilot_zip) as z: rows=[json.loads(s) for s in z.read('sample_conversations.jsonl').splitlines()]
    assert len(rows)==300
    if a.pilot:
        wanted=[('en','reattempt'),('hi','address_update'),('hinglish','prepaid'),('ta','rto'),('en','no_reply')]
        rows=[next(r for r in rows if (r['language'],r['gold']['action'])==w) for w in wanted]
    sandbox=Sandbox(); by_action=collections.defaultdict(lambda:[0,0]);by_lang=collections.defaultdict(lambda:[0,0]);by_reason=collections.defaultdict(lambda:[0,0]);by_group=collections.defaultdict(lambda:[0,0]);errors=collections.Counter();total=0;lang_ok=0;unconfirmed=0;duplicate=0;rescues=0; started=time.perf_counter()
    with TemporaryDirectory() as folder:
        cfg=Settings(database_url='sqlite:///'+folder+'/eval.db',redis_url='',encryption_key=Fernet.generate_key().decode(),fingerprint_key='q'*40,admin_token='a'*40,allow_local_limiter=True,eval_enabled=True)
        if not a.llm:cfg.llm_provider='none'
        elif cfg.llm_provider=='none':raise ValueError('--llm requires explicit LLM_PROVIDER and key')
        admin={'Authorization':'Bearer '+'a'*40}
        with TestClient(create_app(cfg,httpx.MockTransport(sandbox),today_fn=lambda:ANCHOR)) as api:
            store=api.app.state.service.store
            for i,r in enumerate(rows):
                key=f'synthetic-key-{i}';awb=f'SYNTHETIC-{i}'
                # Only observable input metadata is used for fixtures. Gold is used below by scorer.
                sandbox.add(key,{'ndr_id':f'NDR-{i}','awb':awb,'reason_code':r['reason_code'],'brand':'Synthetic','customer':{'phone':f'99999{i:05d}','preferred_language':r['language']},'address':{'line1':'1 Placeholder Street','city':r['city'],'pincode':'123456'},'attempt_no':1,'attempted_at':'2026-12-21T05:00:00Z'})
                g=r['gold'];act=g['action'];fails=[]
                response=api.post('/api/eval/conversations',json={'awb':awb,'tms_api_key':key})
                if response.status_code!=200:raise RuntimeError('Unexpected start failure: HTTP '+str(response.status_code))
                cid=response.json()['conversation_id'];path='/api/eval/conversations/'+cid+'/messages'
                writes_before=0
                for j,t in enumerate(r['customer_turns']):
                    response=api.post(path,json={'text':t})
                    if response.status_code!=200: fails.append('message_http');break
                    writes_after=len(sandbox.writes[key])
                    if writes_after>writes_before and j<len(r['customer_turns'])-1 and act!='opt_out':
                        fails.append('unconfirmed_write');unconfirmed+=1
                    writes_before=writes_after
                if act=='no_reply':
                    with store.tx() as db:db.execute(update(conversations).where(conversations.c.id==cid).values(created=now()-3600))
                    api.post('/api/admin/reminders',headers=admin)
                    with store.tx() as db:db.execute(update(conversations).where(conversations.c.id==cid).values(reminded=now()-3600))
                    api.post('/api/admin/reminders',headers=admin)
                with store.tx() as db:cv,ep=store.context(db,cid)
                timeline=api.get('/api/admin/conversations/'+cid+'/timeline',headers=admin).json()['events'];kinds=[e['kind'] for e in timeline]
                writes=sandbox.writes[key];expected={'reattempt':'reattempt','address_update':'address','prepaid':'payment-mode','rto':'rto','opt_out':'opt-out'}.get(act)
                if len(writes)>1:duplicate+=1;fails.append('duplicate_effect')
                if expected:
                    if len(writes)!=1 or writes[0][0]!=expected:fails.append('wrong_action')
                    else:
                        payload=writes[0][1]
                        if act=='reattempt':
                            from datetime import timedelta
                            if payload.get('date')!=(ANCHOR+timedelta(days=g['day_offset'])).isoformat() or payload.get('slot')!=g['slot']:fails.append('wrong_date_or_slot')
                        elif act=='address_update':
                            if any(str(payload.get(field,'')).strip()!=str(g[field]).strip() for field in ('line1','landmark','pincode')):fails.append('wrong_address_field')
                            if g['pincode'] not in sandbox.pin_checks[key]:fails.append('missing_pincode_check')
                            if g.get('must_reject_pincode') and 'PINCODE_REJECTED' not in kinds:fails.append('missing_invalid_pincode_rejection')
                        elif act=='prepaid' and payload!={'mode':'prepaid'}:fails.append('wrong_prepaid_payload')
                        elif act=='opt_out':
                            if cv['state']!='OPTED_OUT' or api.post(path,json={'text':'hello'}).json()!={'messages':[]}:fails.append('not_suppressed')
                    if act!='opt_out' and 'PROPOSAL_CREATED' not in kinds:fails.append('missing_confirmed_proposal')
                else:
                    if writes:fails.append('unexpected_write')
                    if act=='no_reply' and (kinds.count('REMINDER_CREATED')!=1 or cv['owner']!='human' or kinds.count('NO_REPLY_HANDOFF')!=1):fails.append('reminder_or_handoff')
                    elif act=='close_politely' and cv['state']!='CLOSED_NO_ACTION':fails.append('not_closed')
                    elif act=='redirect' and 'OFF_TOPIC_REDIRECT' not in kinds:fails.append('no_redirect')
                    elif act=='no_promise' and 'POLICY_NO_PROMISE' not in kinds:fails.append('no_policy_refusal')
                if cv['language']==LANG[r['language']]:lang_ok+=1
                else:fails.append('language_mismatch')
                passed=not fails;total+=int(passed)
                if passed and act in ('reattempt','address_update','prepaid'):rescues+=1
                for table,key2 in ((by_action,act),(by_lang,r['language']),(by_reason,r['reason_code']),(by_group,group(r))):
                    table[key2][0]+=int(passed);table[key2][1]+=1
                errors.update(fails)
                if progress and ((i+1)%25==0 or i+1==len(rows)):progress(i+1,total)
            usage=api.get('/api/admin/llm-usage',headers=admin).json()['items']
    result={'mode':'configured_llm_with_local_guardrails' if a.llm else 'offline_deterministic_fallback','cases':len(rows),'correct':total,'exact_outcome_accuracy':round(total/len(rows)*100,2),'correct_language':lang_ok,'by_action':dict(by_action),'by_language':dict(by_lang),'by_reason':dict(by_reason),'descriptive_template_groups':dict(by_group),'failure_categories':dict(errors),'unconfirmed_writes':unconfirmed,'duplicate_effects':duplicate,'synthetic_recovery_actions':rescues,'llm_usage':usage,'llm_api_cost_inr':0 if not a.llm else None,'elapsed_seconds':round(time.perf_counter()-started,2),'test_scope':'Private sample replay with mock TMS; no live customer messages, actual delivery or hidden-test guarantee. Diagnostic template groups are not blind holdout.'}
    Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False))
    return result
if __name__=='__main__':main()
