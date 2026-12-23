import asyncio,hmac,logging
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI,HTTPException,Header,Request
from pydantic import BaseModel,Field,SecretStr,ConfigDict
from sqlalchemy import select,update,func
from .config import Settings
from .security import Vault
from .limiter import LocalLimiter,RedisLimiter
from .store import Store,conversations,episodes,timeline,operations,llm_usage,now
from .tms import TMS,TMSError
from .executor import Executor
from .service import Service
from .llm import LLM
from .policy import say

class Strict(BaseModel): model_config=ConfigDict(extra='forbid')
class Start(Strict): awb:str=Field(min_length=1,max_length=128); tms_api_key:SecretStr
class Message(Strict): text:str=Field(min_length=1,max_length=4000)
class Poll(Strict): tms_api_key:SecretStr; max_pages:int=Field(default=2,ge=1,le=40)

def create_app(settings=None,transport=None,llm_transport=None,today_fn=None,voice_transport=None):
    cfg=settings or Settings()
    @asynccontextmanager
    async def lifespan(app):
        cfg.validate()
        # HTTP client INFO/DEBUG logging exposes URLs containing shipment identifiers.
        logging.getLogger('httpx').setLevel(logging.WARNING)
        logging.getLogger('httpcore').setLevel(logging.WARNING)
        vault=Vault(cfg.encryption_key,cfg.fingerprint_key); store=Store(cfg.database_url,vault)
        limiter=RedisLimiter(cfg.redis_url,cfg.rpm) if cfg.redis_url else LocalLimiter(cfg.rpm)
        try:
            if not await limiter.ping(): raise RuntimeError('Rate limiter unavailable')
        except Exception:
            if cfg.redis_url: await limiter.close()
            store.engine.dispose()
            raise RuntimeError('Rate limiter unavailable') from None
        async with httpx.AsyncClient(transport=transport,timeout=httpx.Timeout(10,connect=5),follow_redirects=False) as client, httpx.AsyncClient(transport=llm_transport,timeout=cfg.llm_timeout,follow_redirects=False) as model_client, httpx.AsyncClient(transport=voice_transport,timeout=15,follow_redirects=False) as voice_client:
            tms=TMS(client,limiter,vault,cfg.tms_url)
            executor=Executor(store,tms,cfg.retry_window_seconds,today_fn)
            llm=LLM(cfg.llm_provider,cfg.llm_model,cfg.openai_key if cfg.llm_provider=='openai' else cfg.gemini_key,model_client,cfg.llm_timeout) if cfg.llm_provider!='none' else None
            app.state.service=Service(store,tms,executor,llm,today_fn)
            app.state.voice_client=voice_client
            app.state.maintenance_lock=asyncio.Lock()
            try: yield
            finally:
                if cfg.redis_url: await limiter.close()
                store.engine.dispose()
    app=FastAPI(title='Dellivery NDR Rescue AI',lifespan=lifespan,docs_url=None,redoc_url=None)
    # FastAPI's default validation response may echo input; suppress it entirely.
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse
    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc): return JSONResponse({'detail':'Invalid request'},status_code=422)
    @app.exception_handler(TMSError)
    async def tms_error(request,exc): return JSONResponse({'detail':exc.code},status_code=404 if exc.code=='NDR_NOT_FOUND' else 502)
    def svc(request): return request.app.state.service
    def eval_gate():
        if not cfg.eval_enabled: raise HTTPException(404,'Not found')
    def admin(auth):
        if not auth or not hmac.compare_digest(auth,'Bearer '+cfg.admin_token): raise HTTPException(401,'Unauthorized')
    @app.get('/livez')
    async def liveness():
        # Host probes must not continuously wake/consume managed DB and Redis quota.
        return {'status':'alive'}
    @app.get('/healthz')
    async def health(request:Request):
        service=svc(request)
        try:
            with service.store.engine.connect() as db: db.exec_driver_sql('SELECT 1')
            if not await service.tms.limiter.ping(): raise RuntimeError('Limiter unavailable')
        except Exception: raise HTTPException(503,'Backend dependency unavailable') from None
        return {'status':'ok','phase':4}
    @app.post('/api/eval/conversations')
    async def start(body:Start,request:Request):
        eval_gate(); cid,msgs=await svc(request).start(body.tms_api_key.get_secret_value(),body.awb); return {'conversation_id':cid,'messages':[{'text':m} for m in msgs]}
    @app.post('/api/eval/conversations/{id}/messages')
    async def message(id:str,body:Message,request:Request):
        eval_gate(); msgs=await svc(request).turn(id,body.text)
        if msgs is None: raise HTTPException(404,'Not found')
        return {'messages':[{'text':m} for m in msgs]}
    @app.post('/api/admin/poll')
    async def poll(body:Poll,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization); return await svc(request).poll(body.tms_api_key.get_secret_value(),body.max_pages)
    @app.post('/api/admin/recover')
    async def recover(request:Request,authorization:str|None=Header(default=None)):
        admin(authorization); service=svc(request); results=[]
        for op in service.store.pending(): results.append(await service.executor.run(op))
        return {'processed':len(results),'statuses':results}
    @app.get('/api/admin/conversations/{id}/timeline')
    async def events(id:str,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization); store=svc(request).store
        with store.tx() as c:
            cv,ep=store.context(c,id)
            if not cv: raise HTTPException(404,'Not found')
            return {'events':[dict(r) for r in c.execute(select(timeline.c.kind,timeline.c.detail,timeline.c.created).join(episodes,timeline.c.episode==episodes.c.id).where(episodes.c.tenant==ep['tenant'],episodes.c.awb_fp==ep['awb_fp']).order_by(timeline.c.created,timeline.c.id)).mappings()]}
    @app.post('/api/admin/conversations/{id}/takeover')
    async def takeover(id:str,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization); store=svc(request).store
        with store.tx() as c:
            cv,ep=store.context(c,id,True)
            if not cv: raise HTTPException(404,'Not found')
            if cv['state']=='OPTED_OUT' or store.suppressed(c,ep):raise HTTPException(409,'Contact opted out')
            if cv['owner']!='human':
                state='COLLECTING' if cv['state'] in ('AWAITING_CONFIRMATION','COLLECTING_ADDRESS','COLLECTING_SCHEDULE') else cv['state']
                c.execute(update(conversations).where(conversations.c.id==id).values(owner='human',state=state,proposal_enc=None,revision=cv['revision']+1)); store.event(c,ep['id'],'HUMAN_TAKEOVER')
        return {'owner':'human'}
    @app.post('/api/admin/reminders')
    async def reminders(request:Request,authorization:str|None=Header(default=None)):
        admin(authorization); store=svc(request).store; sent=handed=0; cutoff=now()-cfg.reminder_minutes*60
        with store.tx() as c:
            for cv in c.execute(select(conversations).where(conversations.c.owner=='agent',conversations.c.state.in_(['COLLECTING','COLLECTING_ADDRESS','COLLECTING_SCHEDULE','AWAITING_CONFIRMATION']),func.coalesce(conversations.c.last_customer,conversations.c.created)<=cutoff).with_for_update()).mappings():
                _,ep=store.context(c,cv['id'])
                if store.suppressed(c,ep): continue
                if cv['reminded'] is None:
                    policy=store.brand_policy(c,ep['tenant'],ep['brand']);lang=policy.lang(cv['language']);store.add_message(c,cv['id'],'agent',policy.style(lang,say(lang,'reminder'))); c.execute(update(conversations).where(conversations.c.id==cv['id']).values(reminded=now())); store.event(c,ep['id'],'REMINDER_CREATED'); sent+=1
                elif max(cv['reminded'],cv['last_customer'] or 0)<=cutoff:
                    c.execute(update(conversations).where(conversations.c.id==cv['id']).values(owner='human')); store.event(c,ep['id'],'NO_REPLY_HANDOFF'); handed+=1
        return {'reminders_created':sent,'handed_off':handed}
    @app.post('/api/maintenance/tick')
    async def maintenance(request:Request,authorization:str|None=Header(default=None)):
        # Dedicated scope for a host scheduler. No access to customer data or admin views.
        if not cfg.maintenance_token:raise HTTPException(404,'Maintenance disabled')
        if not authorization or not hmac.compare_digest(authorization,'Bearer '+cfg.maintenance_token):raise HTTPException(401,'Unauthorized')
        local=request.app.state.maintenance_lock
        if local.locked():return {'status':'busy'}
        service=svc(request)
        async with local:
            # In a multi-instance deployment use the shared Redis lease as well.
            lease=None;redis=getattr(service.tms.limiter,'redis',None)
            if redis is not None:
                import secrets
                lease=secrets.token_hex(24)
                try:
                    if not await redis.set('ndr:maintenance:lease',lease,nx=True,ex=600):return {'status':'busy'}
                except Exception:raise HTTPException(503,'Maintenance lock unavailable') from None
            try:
                # Reuse existing authorization checks with internal-only admin context.
                auth='Bearer '+cfg.admin_token
                recovered=await recover(request,auth)
                reminder_result=await reminders(request,auth)
                polled=None
                if cfg.maintenance_key:
                    polled=await service.poll(cfg.maintenance_key,2)
                return {'status':'ok','recover':recovered,'reminders':reminder_result,'poll':polled}
            finally:
                if redis is not None and lease:
                    # Release only our own lease, never another process's lease.
                    try:await redis.eval("if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) else return 0 end",1,'ndr:maintenance:lease',lease)
                    except Exception:pass
    @app.get('/api/admin/llm-usage')
    async def usage(request:Request,authorization:str|None=Header(default=None)):
        admin(authorization)
        with svc(request).store.tx() as c:
            q=select(llm_usage.c.provider,llm_usage.c.result,func.count().label('calls'),func.sum(llm_usage.c.input_tokens).label('input_tokens'),func.sum(llm_usage.c.output_tokens).label('output_tokens'),func.sum(llm_usage.c.elapsed_ms).label('elapsed_ms')).group_by(llm_usage.c.provider,llm_usage.c.result)
            return {'items':[dict(r) for r in c.execute(q).mappings()]}
    from .web import install_web
    install_web(app,admin,svc)
    from .voice import install_voice
    install_voice(app,cfg,admin,svc)
    return app

app=create_app()
