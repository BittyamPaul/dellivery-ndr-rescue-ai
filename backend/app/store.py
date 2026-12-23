import time, uuid, re
from datetime import datetime
from contextlib import contextmanager
from sqlalchemy import create_engine, MetaData, Table, Column, String, Text, Integer, Float, ForeignKey, UniqueConstraint, select, insert, update, and_
from sqlalchemy.pool import StaticPool
from .security import contact_fingerprint, redacted_message
from .brand_policy import BrandPolicy,DEFAULT

m=MetaData()
def col(name,typ=String,**kw): return Column(name,typ,**kw)
def pk(): return col('id',primary_key=True)
tenants=Table('runtime_tenants',m,pk(),col('key_fp',unique=True,nullable=False),col('key_enc',Text,nullable=False),col('cursor',Integer,nullable=False,default=1))
episodes=Table('runtime_episodes',m,pk(),col('tenant',ForeignKey(tenants.c.id),nullable=False),col('event_fp',nullable=False),col('awb_fp',nullable=False),col('contact_fp'),col('event_enc',Text,nullable=False),col('reason',nullable=False),col('brand'),col('created',Float,nullable=False),UniqueConstraint('tenant','event_fp'))
conversations=Table('runtime_conversations',m,pk(),col('episode',ForeignKey(episodes.c.id),unique=True,nullable=False),col('state',nullable=False),col('language',nullable=False),col('owner',nullable=False,default='agent'),col('proposal_enc',Text),col('revision',Integer,nullable=False,default=0),col('created',Float,nullable=False),col('last_customer',Float),col('reminded',Float),col('resolved',Float))
messages=Table('runtime_messages',m,pk(),col('conversation',ForeignKey(conversations.c.id),nullable=False),col('seq',Integer,nullable=False),col('sender',nullable=False),col('text_enc',Text,nullable=False),col('redacted',Text,nullable=False),col('created',Float,nullable=False),UniqueConstraint('conversation','seq'))
operations=Table('runtime_operations',m,pk(),col('conversation',ForeignKey(conversations.c.id),nullable=False),col('tenant',ForeignKey(tenants.c.id),nullable=False),col('awb_fp',nullable=False),col('revision',Integer,nullable=False),col('action',nullable=False),col('payload_enc',Text,nullable=False),col('payload_fp',nullable=False),col('idem',unique=True,nullable=False),col('status',nullable=False),col('attempts',Integer,nullable=False,default=0),col('first_dispatch',Float),col('lease_until',Float),col('fence',Integer,nullable=False,default=0),col('error'),col('created',Float,nullable=False),UniqueConstraint('conversation','revision'))
shipment_locks=Table('runtime_shipment_locks',m,col('tenant',ForeignKey(tenants.c.id),primary_key=True),col('awb_fp',primary_key=True),col('active_op'))
suppressions=Table('runtime_suppressions',m,col('tenant',ForeignKey(tenants.c.id),primary_key=True),col('contact_fp',primary_key=True),col('created',Float,nullable=False))
timeline=Table('runtime_timeline',m,pk(),col('episode',ForeignKey(episodes.c.id),nullable=False),col('kind',nullable=False),col('detail',nullable=False),col('created',Float,nullable=False))
remote_events=Table('runtime_remote_events',m,col('tenant',ForeignKey(tenants.c.id),primary_key=True),col('awb_fp',primary_key=True),col('event_fp',primary_key=True))
brand_policies=Table('runtime_brand_policies',m,col('tenant',ForeignKey(tenants.c.id),primary_key=True),col('brand',primary_key=True),col('config_enc',Text,nullable=False),col('revision',Integer,nullable=False))
voice_calls=Table('runtime_voice_calls',m,pk(),col('conversation',ForeignKey(conversations.c.id),unique=True,nullable=False),col('recipient_fp',nullable=False),col('sid_fp'),col('status',nullable=False),col('step',Integer,nullable=False,default=0),col('stage',nullable=False),col('prompt_revision',Integer),col('silences',Integer,nullable=False,default=0),col('created',Float,nullable=False),col('updated',Float,nullable=False))
voice_steps=Table('runtime_voice_steps',m,col('call',ForeignKey(voice_calls.c.id),primary_key=True),col('step',Integer,primary_key=True),col('xml_enc',Text),col('created',Float,nullable=False))
chat_grants=Table('runtime_chat_grants',m,pk(),col('conversation',ForeignKey(conversations.c.id),unique=True,nullable=False),col('token_fp',unique=True,nullable=False),col('expires',Float,nullable=False))
llm_usage=Table('runtime_llm_usage',m,pk(),col('conversation',ForeignKey(conversations.c.id),nullable=False),col('provider',nullable=False),col('input_tokens',Integer,nullable=False),col('output_tokens',Integer,nullable=False),col('elapsed_ms',Integer,nullable=False),col('result',nullable=False),col('created',Float,nullable=False))

def uid(): return str(uuid.uuid4())
def now(): return time.time()
def row(c,stmt): return c.execute(stmt).mappings().first()

class Store:
    def __init__(self,url,vault):
        # Managed services commonly supply postgres:// or postgresql:// URLs.
        # Select the installed psycopg3 driver and recover stale pooled connections.
        if url.startswith('postgres://'):url='postgresql+psycopg://'+url[len('postgres://'):]
        elif url.startswith('postgresql://'):url='postgresql+psycopg://'+url[len('postgresql://'):]
        opts={}
        if url.startswith('postgresql+psycopg://'):
            opts={'pool_pre_ping':True,'pool_recycle':300,'pool_size':3,'max_overflow':2}
        if url.startswith('sqlite'):
            opts={'connect_args':{'check_same_thread':False,'timeout':15}}
            if ':memory:' in url: opts['poolclass']=StaticPool
        self.engine=create_engine(url,hide_parameters=True,**opts); self.vault=vault; self.sqlite=url.startswith('sqlite')
        if self.sqlite:
            from sqlalchemy import event
            @event.listens_for(self.engine,'connect')
            def pragmas(dbapi,record):
                dbapi.execute('PRAGMA foreign_keys=ON'); dbapi.execute('PRAGMA busy_timeout=15000')
        m.create_all(self.engine)
    @contextmanager
    def tx(self):
        with self.engine.connect() as c:
            if self.sqlite: c.exec_driver_sql('BEGIN IMMEDIATE')
            else: c.begin()
            try: yield c; c.commit()
            except BaseException: c.rollback(); raise
    def tenant(self,key):
        fp=self.vault.fingerprint('tenant',key)
        from sqlalchemy.exc import IntegrityError
        try:
            with self.tx() as c:
                t=row(c,select(tenants).where(tenants.c.key_fp==fp));
                if t: return t['id']
                ident=uid(); c.execute(insert(tenants).values(id=ident,key_fp=fp,key_enc=self.vault.seal(key),cursor=1)); return ident
        except IntegrityError:
            with self.tx() as c: return row(c,select(tenants).where(tenants.c.key_fp==fp))['id']
    def key(self,tenant):
        with self.tx() as c: return self.vault.open(row(c,select(tenants).where(tenants.c.id==tenant))['key_enc'])
    def cursor(self,tenant):
        with self.tx() as c: return row(c,select(tenants).where(tenants.c.id==tenant))['cursor']
    def set_cursor(self,tenant,expected,nxt):
        with self.tx() as c: c.execute(update(tenants).where(tenants.c.id==tenant,tenants.c.cursor==expected).values(cursor=nxt or 1))
    def brand_policy(self,c,tenant,brand):
        if not brand:return DEFAULT
        item=row(c,select(brand_policies).where(brand_policies.c.tenant==tenant,brand_policies.c.brand==brand))
        if not item:return DEFAULT
        conf=self.vault.open(item['config_enc'])
        return BrandPolicy(conf['tone'],tuple(conf['languages']),conf['default_language'],tuple(conf['allowed_actions']),item['revision'])
    def policy_for(self,tenant,brand):
        with self.tx() as c:return self.brand_policy(c,tenant,brand)
    def set_brand_policy(self,c,tenant,brand,config):
        # Lock tenant to serialize first-time creates and subsequent updates.
        row(c,select(tenants).where(tenants.c.id==tenant).with_for_update())
        old=row(c,select(brand_policies).where(brand_policies.c.tenant==tenant,brand_policies.c.brand==brand))
        revision=(old['revision'] if old else 0)+1
        body=dict(config)
        if old:c.execute(update(brand_policies).where(brand_policies.c.tenant==tenant,brand_policies.c.brand==brand).values(config_enc=self.vault.seal(body),revision=revision))
        else:c.execute(insert(brand_policies).values(tenant=tenant,brand=brand,config_enc=self.vault.seal(body),revision=revision))
        return self.brand_policy(c,tenant,brand)
    def event(self,c,episode,kind,detail=''):
        c.execute(insert(timeline).values(id=uid(),episode=episode,kind=kind,detail=detail,created=now()))
    def sync_snapshot(self,cid,snapshot):
        shipment=snapshot.get('shipment',snapshot)
        events=snapshot.get('timeline',shipment.get('timeline',[]) if isinstance(shipment,dict) else [])
        if not isinstance(events,list): return
        with self.tx() as c:
            cv,ep=self.context(c,cid)
            if not cv: return
            # Serialize remote-event import across NDR episodes of the same shipment.
            row(c,select(shipment_locks).where(shipment_locks.c.tenant==ep['tenant'],shipment_locks.c.awb_fp==ep['awb_fp']).with_for_update())
            for item in events:
                if not isinstance(item,dict): continue
                fp=self.vault.fingerprint(ep['tenant'],ep['awb_fp'],'remote-event',item)
                where=(remote_events.c.tenant==ep['tenant'],remote_events.c.awb_fp==ep['awb_fp'],remote_events.c.event_fp==fp)
                if row(c,select(remote_events).where(*where)): continue
                c.execute(insert(remote_events).values(tenant=ep['tenant'],awb_fp=ep['awb_fp'],event_fp=fp))
                kind=str(item.get('event') or 'EVENT')
                if not re.fullmatch(r'[A-Z0-9_]{1,64}',kind): kind='EVENT'
                try: at=datetime.fromisoformat(str(item.get('at','')).replace('Z','+00:00')).timestamp()
                except (ValueError,OverflowError,OSError): at=now()
                # Never persist unredacted TMS details or identifiers in timeline rows.
                c.execute(insert(timeline).values(id=uid(),episode=ep['id'],kind='TMS_'+kind,detail='Remote event observed',created=at))
    def add_message(self,c,cid,sender,text):
        from sqlalchemy import func
        seq=c.execute(select(func.coalesce(func.max(messages.c.seq),0)).where(messages.c.conversation==cid)).scalar_one()+1
        c.execute(insert(messages).values(id=uid(),conversation=cid,seq=seq,sender=sender,text_enc=self.vault.seal(text),redacted=redacted_message(sender),created=now()))
        if sender=='agent':
            cv=row(c,select(conversations).where(conversations.c.id==cid))
            self.event(c,cv['episode'],'AGENT_MESSAGE')
    def ingest(self,tenant,event,language,opening):
        ef=self.vault.fingerprint(tenant,'event',event['ndr_id']); af=self.vault.fingerprint(tenant,'awb',event['awb']); cf=contact_fingerprint(self.vault,tenant,(event.get('customer') or {}).get('phone'))
        with self.tx() as c:
            # Serialize ingestion per tenant, including duplicate events across workers.
            row(c,select(tenants).where(tenants.c.id==tenant).with_for_update())
            existing=row(c,select(episodes).where(episodes.c.tenant==tenant,episodes.c.event_fp==ef))
            if existing:
                cv=row(c,select(conversations).where(conversations.c.episode==existing['id'])); return cv['id'],False
            policy=self.brand_policy(c,tenant,event.get('brand'));language,opening=policy.opening(event) if policy.revision else (language,opening)
            eid,cid=uid(),uid(); suppressed=bool(cf and row(c,select(suppressions).where(suppressions.c.tenant==tenant,suppressions.c.contact_fp==cf)))
            c.execute(insert(episodes).values(id=eid,tenant=tenant,event_fp=ef,awb_fp=af,contact_fp=cf,event_enc=self.vault.seal(event),reason=event['reason_code'],brand=event.get('brand'),created=now()))
            if not row(c,select(shipment_locks).where(shipment_locks.c.tenant==tenant,shipment_locks.c.awb_fp==af)):
                c.execute(insert(shipment_locks).values(tenant=tenant,awb_fp=af))
            c.execute(insert(conversations).values(id=cid,episode=eid,state='OPTED_OUT' if suppressed else 'COLLECTING',language=language,owner='agent',revision=0,created=now()))
            self.event(c,eid,'NDR_INGESTED')
            if not suppressed: self.add_message(c,cid,'agent',opening); self.event(c,eid,'OPENING_CREATED')
            return cid,True
    def context(self,c,cid,lock=False):
        q=select(conversations).where(conversations.c.id==cid)
        cv=row(c,q.with_for_update() if lock else q)
        if not cv: return None,None
        ep=row(c,select(episodes).where(episodes.c.id==cv['episode'])); return cv,ep
    def opening(self,cid):
        with self.tx() as c:
            cv,ep=self.context(c,cid)
            if cv['state']=='OPTED_OUT' or self.suppressed(c,ep): return []
            r=row(c,select(messages).where(messages.c.conversation==cid,messages.c.sender=='agent').order_by(messages.c.seq)); return [self.vault.open(r['text_enc'])] if r else []
    def suppressed(self,c,ep):
        return bool(ep['contact_fp'] and row(c,select(suppressions).where(suppressions.c.tenant==ep['tenant'],suppressions.c.contact_fp==ep['contact_fp'])))
    def enqueue(self,c,cv,ep,action,payload,revision):
        op=uid(); c.execute(insert(operations).values(id=op,conversation=cv['id'],tenant=ep['tenant'],awb_fp=ep['awb_fp'],revision=revision,action=action,payload_enc=self.vault.seal(payload),payload_fp=self.vault.fingerprint(payload),idem=uid(),status='QUEUED',attempts=0,fence=0,created=now())); self.event(c,ep['id'],'ACTION_QUEUED',action); return op
    def claim(self,op):
        with self.tx() as c:
            o=row(c,select(operations).where(operations.c.id==op).with_for_update())
            if not o: return None
            cv,ep=self.context(c,o['conversation'],True)
            lock=row(c,select(shipment_locks).where(shipment_locks.c.tenant==o['tenant'],shipment_locks.c.awb_fp==o['awb_fp']).with_for_update())
            if o['status'] not in ('QUEUED','UNKNOWN','DISPATCHING') or (o['status']=='DISPATCHING' and (o['lease_until'] or 0)>now()) or (o['action']!='OPT_OUT' and lock['active_op'] and lock['active_op']!=op): return None
            policy=self.brand_policy(c,ep['tenant'],ep['brand'])
            if o['status']=='QUEUED' and o['action']!='OPT_OUT' and (cv['owner']!='agent' or cv['state']=='OPTED_OUT' or self.suppressed(c,ep) or not policy.allows(o['action'])):
                c.execute(update(operations).where(operations.c.id==op).values(status='CANCELLED')); self.event(c,ep['id'],'ACTION_CANCELLED',o['action'])
                if cv['state']!='OPTED_OUT' and not self.suppressed(c,ep) and not policy.allows(o['action']):
                    c.execute(update(conversations).where(conversations.c.id==cv['id']).values(owner='human',state='COLLECTING',proposal_enc=None)); self.event(c,ep['id'],'BRAND_POLICY_HANDOFF');lang=policy.lang(cv['language']);self.add_message(c,cv['id'],'agent',policy.style(lang,policy.handoff(lang)))
                return None
            first=o['first_dispatch'] or now(); fence=o['fence']+1
            if o['action']!='OPT_OUT':
                c.execute(update(shipment_locks).where(shipment_locks.c.tenant==o['tenant'],shipment_locks.c.awb_fp==o['awb_fp']).values(active_op=op))
            c.execute(update(operations).where(operations.c.id==op).values(status='DISPATCHING',lease_until=now()+120,fence=fence,attempts=o['attempts']+1,first_dispatch=first))
            return dict(o)|{'fence':fence,'first_dispatch':first,'event':self.vault.open(ep['event_enc']),'prior_status':o['status'],'replay_allowed':o['action']=='OPT_OUT' or (cv['owner']=='agent' and cv['state']!='OPTED_OUT' and not self.suppressed(c,ep) and policy.allows(o['action']))}
    def finish(self,o,status,error=None):
        with self.tx() as c:
            r=row(c,select(operations).where(operations.c.id==o['id']).with_for_update())
            if r['fence']!=o['fence'] or r['status']!='DISPATCHING': return False
            cv,ep=self.context(c,r['conversation'],True)
            c.execute(update(operations).where(operations.c.id==o['id']).values(status=status,error=error,lease_until=None))
            if status in ('APPLIED','REJECTED','CANCELLED'):
                c.execute(update(shipment_locks).where(shipment_locks.c.tenant==r['tenant'],shipment_locks.c.awb_fp==r['awb_fp'],shipment_locks.c.active_op==o['id']).values(active_op=None))
            if cv['state']!='OPTED_OUT' and not self.suppressed(c,ep) and (cv['owner']=='agent' or status=='APPLIED'):
                state={'APPLIED':'RTO_CONFIRMED' if r['action']=='RTO' else 'RESOLVED','REJECTED':'COLLECTING','CANCELLED':'COLLECTING'}.get(status,'PENDING_RECONCILIATION')
                c.execute(update(conversations).where(conversations.c.id==cv['id']).values(state=state,resolved=now() if status=='APPLIED' else None))
            self.event(c,ep['id'],'ACTION_'+status,r['action']); return True
    def pending(self,limit=20):
        with self.tx() as c:
            return list(c.execute(select(operations.c.id).where((operations.c.status.in_(['QUEUED','UNKNOWN']))|((operations.c.status=='DISPATCHING')&(operations.c.lease_until<now()))).order_by(operations.c.created).limit(limit)).scalars())
