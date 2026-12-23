"""Authenticated customer channel and trusted operations console.

No public data in static assets. Customer tokens are random, hashed at rest,
scoped to one conversation, expire, and rotate when an operator issues a new link.
The platform administrator is explicitly a global trusted operator.
"""
import secrets
from pathlib import Path
from statistics import median
from fastapi import Header,HTTPException,Request,Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ConfigDict, model_validator
from typing import Literal
from sqlalchemy import select,update,insert,delete,func
from .store import conversations as cv,episodes as ep,messages as msg,operations as op,chat_grants as grants,timeline,now,row,uid
from .multilingual import say
from .brand_policy import LANGUAGES,ACTIONS,TONES

STATIC=Path(__file__).parent/'static'
ACTIVE=('COLLECTING','COLLECTING_ADDRESS','COLLECTING_SCHEDULE','AWAITING_CONFIRMATION')
TERMINAL=('OPTED_OUT','RESOLVED','RTO_CONFIRMED','CLOSED_NO_ACTION')
PENDING=('QUEUED','DISPATCHING','UNKNOWN','NEEDS_REVIEW')
RESCUES=('REATTEMPT','ADDRESS','PREPAID')
class Message(BaseModel):
    model_config=ConfigDict(extra='forbid')
    text:str=Field(min_length=1,max_length=4000)

class PolicyBody(BaseModel):
    model_config=ConfigDict(extra='forbid')
    tenant:str=Field(min_length=1,max_length=128)
    brand:str=Field(min_length=1,max_length=200)
    tone:Literal['neutral','formal','friendly']='neutral'
    languages:list[Literal['English','Hindi','Hinglish','Tamil']]=Field(min_length=1,max_length=4)
    default_language:Literal['English','Hindi','Hinglish','Tamil']
    allowed_actions:list[Literal['REATTEMPT','ADDRESS','PREPAID','RTO']]=Field(min_length=1,max_length=4)
    @model_validator(mode='after')
    def validate_lists(self):
        if len(set(self.languages))!=len(self.languages) or len(set(self.allowed_actions))!=len(self.allowed_actions) or self.default_language not in self.languages:
            raise ValueError('Select unique options and a supported default language')
        return self

def detail(store,c,cid,operator=False):
    v,e=store.context(c,cid)
    if not v:raise HTTPException(404,'Not found')
    result={k:v[k] for k in ('id','owner','state','language','created','resolved')}
    result.update(reason=e['reason'],brand=e['brand'],suppressed=bool(v['state']=='OPTED_OUT' or store.suppressed(c,e)))
    result['messages']=[{'seq':r['seq'],'sender':r['sender'],'text':store.vault.open(r['text_enc']),'created':r['created']} for r in c.execute(select(msg).where(msg.c.conversation==cid).order_by(msg.c.seq)).mappings()]
    if operator:
        result['tenant']=e['tenant']
        result['brand_policy']=store.brand_policy(c,e['tenant'],e['brand']).as_dict()
        result['shipment_ref']=e['awb_fp'][:12]
        result['operations']=[dict(r) for r in c.execute(select(op.c.action,op.c.status,op.c.error,op.c.created).where(op.c.conversation==cid).order_by(op.c.created)).mappings()]
    return result

def customer(store,c,auth):
    if not auth or not auth.startswith('Bearer ') or len(auth)>150:raise HTTPException(401,'Invalid or expired chat link')
    fp=store.vault.fingerprint('customer-chat',auth[7:])
    grant=row(c,select(grants).where(grants.c.token_fp==fp,grants.c.expires>now()))
    if not grant:raise HTTPException(401,'Invalid or expired chat link')
    return grant['conversation']

def cohort(c,tenant=None,reason=None,brand=None,language=None,owner=None,state=None):
    q=select(cv.c.id,cv.c.state,cv.c.owner,cv.c.language,cv.c.created,cv.c.resolved,cv.c.last_customer,ep.c.reason,ep.c.brand,ep.c.tenant,ep.c.awb_fp).join(ep,cv.c.episode==ep.c.id)
    for value,col in [(tenant,ep.c.tenant),(reason,ep.c.reason),(brand,ep.c.brand),(language,cv.c.language),(owner,cv.c.owner),(state,cv.c.state)]:
        if value:q=q.where(col==value)
    return q

def metrics(c,records):
    ids=[r['id'] for r in records]
    if not ids:return dict(total=0,contacted=0,responded=0,resolved=0,rescued=0,rescued_pct=0,median_resolution_minutes=None,p90_resolution_minutes=None,awaiting_human=0)
    # Derive cohort membership in SQL, chunk to avoid DB bind limits.
    contacted=set();rescued=set();applied=set()
    for i in range(0,len(ids),500):
        part=ids[i:i+500]
        contacted.update(c.execute(select(msg.c.conversation).where(msg.c.conversation.in_(part),msg.c.sender=='agent').distinct()).scalars())
        for r in c.execute(select(op.c.conversation,op.c.action).where(op.c.conversation.in_(part),op.c.status=='APPLIED')).mappings():
            if r['action']!='OPT_OUT':applied.add(r['conversation'])
            if r['action'] in RESCUES:rescued.add(r['conversation'])
    durations=sorted((r['resolved']-r['created'])/60 for r in records if r['resolved'] is not None and r['resolved']>=r['created'])
    import math
    return dict(total=len(records),contacted=len(contacted),responded=sum(r['last_customer'] is not None for r in records),resolved=len(applied),rescued=len(rescued),rescued_pct=round(100*len(rescued)/len(contacted),1) if contacted else 0,median_resolution_minutes=round(median(durations),2) if durations else None,p90_resolution_minutes=round(durations[math.ceil(.9*len(durations))-1],2) if durations else None,awaiting_human=sum(r['owner']=='human' and r['state'] not in TERMINAL for r in records))

def install_web(app,admin,svc):
    @app.middleware('http')
    async def secure_web(request,call_next):
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        return response

    @app.get('/',include_in_schema=False)
    @app.get('/ops',include_in_schema=False)
    async def ops_page():return FileResponse(STATIC/'ops.html')
    @app.get('/chat',include_in_schema=False)
    async def chat_page():return FileResponse(STATIC/'chat.html')
    @app.get('/assets/{name}',include_in_schema=False)
    async def asset(name:str):
        if name not in ('style.css','ops.js','chat.js','common.js'):raise HTTPException(404,'Not found')
        return FileResponse(STATIC/name)

    @app.get('/api/admin/conversations')
    async def queue(request:Request,authorization:str|None=Header(default=None),state:str|None=None,reason:str|None=None,brand:str|None=None,language:str|None=None,owner:str|None=None,tenant:str|None=None,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=200)):
        admin(authorization);store=svc(request).store
        with store.tx() as c:
            q=cohort(c,tenant,reason,brand,language,owner,state)
            count=c.execute(select(func.count()).select_from(q.subquery())).scalar_one()
            items=[]
            for r in c.execute(q.order_by(cv.c.created.desc(),cv.c.id).offset(offset).limit(limit)).mappings():
                d=dict(r);d['shipment_ref']=d.pop('awb_fp')[:12];items.append(d)
            filters={}
            for name,column in [('reason',ep.c.reason),('brand',ep.c.brand),('language',cv.c.language),('state',cv.c.state),('tenant',ep.c.tenant)]:
                filters[name]=list(c.execute(select(column).select_from(cv.join(ep,cv.c.episode==ep.c.id)).where(column.is_not(None)).distinct().order_by(column)).scalars())
            return {'items':items,'total':count,'filters':filters}

    @app.get('/api/admin/brand-policies')
    async def policies(request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);store=svc(request).store
        with store.tx() as c:
            records=c.execute(select(ep.c.tenant,ep.c.brand).where(ep.c.brand.is_not(None),ep.c.brand!='').distinct().order_by(ep.c.brand,ep.c.tenant)).mappings()
            return {'items':[dict(r)|store.brand_policy(c,r['tenant'],r['brand']).as_dict() for r in records],'options':{'languages':LANGUAGES,'allowed_actions':ACTIONS,'tones':TONES},'always_allowed':['OPT_OUT']}
    @app.put('/api/admin/brand-policies')
    async def configure(body:PolicyBody,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);store=svc(request).store
        with store.tx() as c:
            if not row(c,select(ep.c.id).where(ep.c.tenant==body.tenant,ep.c.brand==body.brand).limit(1)):raise HTTPException(404,'Unknown tenant / brand')
            return store.set_brand_policy(c,body.tenant,body.brand,body.model_dump(exclude={'tenant','brand'})).as_dict()

    @app.get('/api/admin/metrics')
    async def kpis(request:Request,authorization:str|None=Header(default=None),tenant:str|None=None,reason:str|None=None,brand:str|None=None,language:str|None=None,owner:str|None=None,state:str|None=None):
        admin(authorization);store=svc(request).store
        with store.tx() as c:return metrics(c,list(c.execute(cohort(c,tenant,reason,brand,language,owner,state)).mappings()))

    @app.get('/api/admin/conversations/{id}')
    async def ops_detail(id:str,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);store=svc(request).store
        with store.tx() as c:return detail(store,c,id,True)

    @app.post('/api/admin/conversations/{id}/invite')
    async def invite(id:str,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);store=svc(request).store
        token=secrets.token_urlsafe(32);expires=now()+7*86400
        with store.tx() as c:
            v,e=store.context(c,id,True)
            if not v:raise HTTPException(404,'Not found')
            if v['state']=='OPTED_OUT' or store.suppressed(c,e):raise HTTPException(409,'Contact opted out')
            c.execute(delete(grants).where(grants.c.conversation==id))
            c.execute(insert(grants).values(id=uid(),conversation=id,token_fp=store.vault.fingerprint('customer-chat',token),expires=expires))
            store.event(c,e['id'],'CUSTOMER_LINK_ISSUED')
        # Fragment does not enter HTTP request logs or referrer.
        return {'url':'/chat#'+token,'expires':expires}

    @app.get('/api/chat')
    async def read_chat(request:Request,authorization:str|None=Header(default=None)):
        store=svc(request).store
        with store.tx() as c:return detail(store,c,customer(store,c,authorization))

    @app.post('/api/chat/messages')
    async def chat_turn(body:Message,request:Request,authorization:str|None=Header(default=None)):
        service=svc(request);store=service.store
        with store.tx() as c:cid=customer(store,c,authorization)
        if not body.text.strip():raise HTTPException(422,'Enter a message')
        await service.turn(cid,body.text.strip())
        with store.tx() as c:return detail(store,c,customer(store,c,authorization))

    @app.post('/api/admin/conversations/{id}/reply')
    async def reply(id:str,body:Message,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);store=svc(request).store
        text=body.text.strip()
        if not text:raise HTTPException(422,'Enter a message')
        # Human messages are intentional, never automatically dispatched to TMS.
        with store.tx() as c:
            v,e=store.context(c,id,True)
            if not v:raise HTTPException(404,'Not found')
            if v['owner']!='human' or v['state'] in TERMINAL or store.suppressed(c,e):raise HTTPException(409,'Conversation is not open for human reply')
            store.add_message(c,id,'human',text);store.event(c,e['id'],'OPERATOR_MESSAGE')
        return {'sent':True}

    @app.post('/api/admin/conversations/{id}/release')
    async def release(id:str,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);store=svc(request).store
        with store.tx() as c:
            v,e=store.context(c,id,True)
            if not v:raise HTTPException(404,'Not found')
            if v['state'] in TERMINAL or store.suppressed(c,e):raise HTTPException(409,'Closed or opted-out conversation')
            if row(c,select(op.c.id).where(op.c.conversation==id,op.c.status.in_(PENDING))):raise HTTPException(409,'Unreconciled action; resolve before release')
            if v['owner']=='human':
                c.execute(update(cv).where(cv.c.id==id).values(owner='agent',state='COLLECTING',proposal_enc=None,revision=v['revision']+1,reminded=None,last_customer=now()))
                store.event(c,e['id'],'HUMAN_RELEASED')
                policy=store.brand_policy(c,e['tenant'],e['brand']);lang=policy.lang(v['language'])
                c.execute(update(cv).where(cv.c.id==id).values(language=lang))
                store.add_message(c,id,'agent',policy.style(lang,policy.prompt(lang,'ask')))
        return {'owner':'agent'}
