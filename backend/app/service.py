from sqlalchemy import select,update,insert
from .store import conversations,episodes,operations,suppressions,tenants,llm_usage,now,row,uid
from .multilingual import opening,detect_language,say,decide,summary,semantic_context,combine,today_ist,explicit_stop,Decision
from .tms import TMSError

class StaleConfirmation(RuntimeError):pass

class Service:
    def __init__(self,store,tms,executor,llm=None,today_fn=None):
        self.store=store; self.tms=tms; self.executor=executor; self.llm=llm; self.today_fn=today_fn or today_ist
    async def start(self,key,awb):
        candidates=[]
        async for events,_ in self.tms.pages(key,awb=awb): candidates.extend(e for e in events if e['awb']==awb)
        if not candidates: raise TMSError('NDR_NOT_FOUND')
        snapshot=await self.tms.shipment(key,awb)
        event=max(candidates,key=lambda e:(str(e.get('attempted_at','')),int(e.get('attempt_no') or 0)))
        tenant=self.store.tenant(key); lang,msg=opening(event); cid,_=self.store.ingest(tenant,event,lang,msg)
        self.store.sync_snapshot(cid,snapshot)
        return cid,self.store.opening(cid)
    async def poll(self,key,max_pages=2):
        tenant=self.store.tenant(key); start=self.store.cursor(tenant); page=start; count=0; pages=0
        async for events,nxt in self.tms.pages(key,start=start):
            for event in events:
                lang,msg=opening(event); _,new=self.store.ingest(tenant,event,lang,msg); count+=int(new)
            self.store.set_cursor(tenant,page,nxt); pages+=1; page=nxt
            if pages>=max_pages: break
        return {'ingested':count,'pages':pages,'next_page':page}
    async def turn(self,cid,text,expected_revision=None,allow_confirmation=True):
        op=None; reply=None; inference=None
        # Snapshot, release DB lock, then perform optional provider/pincode requests.
        with self.store.tx() as c:
            cv,ep=self.store.context(c,cid)
            if not cv:return None
            if expected_revision is not None and (cv['revision']!=expected_revision or cv['state']!='AWAITING_CONFIRMATION' or cv['owner']!='agent') and not explicit_stop(text):raise StaleConfirmation()
            if cv['state']=='OPTED_OUT' or self.store.suppressed(c,ep):return []
            cv=dict(cv);ep=dict(ep);event=self.store.vault.open(ep['event_enc'])
            previous=self.store.vault.open(cv['proposal_enc']) if cv['proposal_enc'] else None
            policy=self.store.brand_policy(c,ep['tenant'],ep['brand'])
        detected=detect_language(text,cv['language']); lang=policy.lang(detected)
        city=str((event.get('address') or {}).get('city') or '')
        active=cv['owner']=='agent' and cv['state'] in ('COLLECTING','COLLECTING_ADDRESS','COLLECTING_SCHEDULE','AWAITING_CONFIRMATION')
        anchor=self.today_fn();decision=decide(text,ep['reason'],lang,cv['state'],previous,city,anchor)
        if active and detected in policy.languages and self.llm and decision.kind in ('PROPOSE','CLARIFY','PARTIAL_SCHEDULE'):
            cues=semantic_context(text,ep['reason'],lang,cv['state'],anchor,decision)
            inference=await self.llm.infer(cues)
            decision=combine(decision,inference.advice,text,anchor,cues)
        # Check pincode before asking for confirmation, and Executor rechecks before writing.
        if active and detected in policy.languages and policy.allows('ADDRESS') and decision.kind=='PROPOSE' and decision.action=='ADDRESS':
            try:
                if not await self.tms.serviceable(self.store.key(ep['tenant']),decision.payload['pincode']):
                    decision=Decision('INVALID_ADDRESS',draft=decision.payload)
            except TMSError:
                decision=Decision('ADDRESS_UNAVAILABLE',draft=decision.payload)
        with self.store.tx() as c:
            current,current_ep=self.store.context(c,cid,True)
            if not current:return None
            if expected_revision is not None and (current['revision']!=expected_revision or current['state']!='AWAITING_CONFIRMATION' or current['owner']!='agent') and not explicit_stop(text):raise StaleConfirmation()
            if inference:
                c.execute(insert(llm_usage).values(id=uid(),conversation=cid,provider=inference.provider,input_tokens=inference.input_tokens,output_tokens=inference.output_tokens,elapsed_ms=inference.elapsed_ms,result=inference.result,created=now()))
            if current['state']=='OPTED_OUT' or self.store.suppressed(c,current_ep):return []
            # A stale model/precheck result must never bind a confirmation to a new proposal.
            latest_policy=self.store.brand_policy(c,current_ep['tenant'],current_ep['brand'])
            changed=any(current[k]!=cv[k] for k in ('revision','state','owner','last_customer')) or latest_policy.revision!=policy.revision
            policy=latest_policy;lang=policy.lang(detected)
            cv,ep=current,current_ep
            self.store.add_message(c,cid,'customer',text); self.store.event(c,ep['id'],'CUSTOMER_MESSAGE')
            c.execute(update(conversations).where(conversations.c.id==cid).values(language=lang,last_customer=now()))
            state=cv['state']
            def set_state(new,proposal_enc=None,revision=None):
                values={'state':new,'proposal_enc':proposal_enc}
                if revision is not None:values['revision']=revision
                c.execute(update(conversations).where(conversations.c.id==cid).values(**values))
            if explicit_stop(text):
                if ep['contact_fp']:
                    row(c,select(tenants).where(tenants.c.id==ep['tenant']).with_for_update())
                    if self.store.suppressed(c,ep):return []
                    c.execute(insert(suppressions).values(tenant=ep['tenant'],contact_fp=ep['contact_fp'],created=now()))
                rev=cv['revision']+1
                op=self.store.enqueue(c,cv,ep,'OPT_OUT',{},rev)
                set_state('OPTED_OUT',revision=rev); reply=say(lang,'stop')
            elif cv['owner']=='human' or state in ('RESOLVED','RTO_CONFIRMED','CLOSED_NO_ACTION'):return []
            elif state in ('EXECUTING','PENDING_RECONCILIATION'):reply=say(lang,'pending')
            elif decision.kind not in ('POLICY','CLOSE') and detected not in policy.languages:
                set_state('COLLECTING',revision=cv['revision']+1)
                c.execute(update(conversations).where(conversations.c.id==cid).values(owner='human'))
                self.store.event(c,ep['id'],'BRAND_LANGUAGE_HANDOFF')
                reply=policy.handoff(lang,unsupported=True)
            elif ((decision.kind=='PROPOSE' and not policy.allows(decision.action)) or
                  (decision.kind=='CONFIRM' and state=='AWAITING_CONFIRMATION' and cv['proposal_enc'] and not policy.allows(self.store.vault.open(cv['proposal_enc'])[0])) or
                  (decision.kind in ('PARTIAL_ADDRESS','INVALID_ADDRESS','ADDRESS_UNAVAILABLE') and not policy.allows('ADDRESS')) or
                  (decision.kind=='PARTIAL_SCHEDULE' and not policy.allows('REATTEMPT'))):
                set_state('COLLECTING',revision=cv['revision']+1)
                c.execute(update(conversations).where(conversations.c.id==cid).values(owner='human'))
                self.store.event(c,ep['id'],'BRAND_POLICY_HANDOFF')
                reply=policy.handoff(lang)
            elif changed:
                reply=say(lang,'clarify')
            elif decision.kind=='POLICY':
                set_state('COLLECTING',revision=cv['revision']+1);reply=say(lang,'policy')
                self.store.event(c,ep['id'],'POLICY_NO_PROMISE')
            elif decision.kind=='CLOSE':
                set_state('CLOSED_NO_ACTION',revision=cv['revision']+1);reply=say(lang,'close')
                self.store.event(c,ep['id'],'CLOSED_POLITELY')
            elif decision.kind=='REDIRECT':
                set_state('COLLECTING',revision=cv['revision']+1);reply=policy.prompt(lang,'redirect')
                self.store.event(c,ep['id'],'OFF_TOPIC_REDIRECT')
            elif decision.kind=='CONFIRM' and state=='AWAITING_CONFIRMATION' and cv['proposal_enc']:
                if not allow_confirmation:reply=say(lang,'clarify')
                else:
                    action,payload,_=self.store.vault.open(cv['proposal_enc'])
                    op=self.store.enqueue(c,cv,ep,action,payload,cv['revision'])
                    set_state('EXECUTING')
            elif decision.kind=='PROPOSE':
                action,payload=decision.action,decision.payload
                desc=summary(action,payload,lang)
                set_state('AWAITING_CONFIRMATION',self.store.vault.seal([action,payload,desc]),cv['revision']+1)
                self.store.event(c,ep['id'],'PROPOSAL_CREATED',action)
                reply=say(lang,'confirm',summary=desc)
            elif decision.kind in ('INVALID_ADDRESS','ADDRESS_UNAVAILABLE','PARTIAL_ADDRESS'):
                draft=decision.draft or {}
                set_state('COLLECTING_ADDRESS',self.store.vault.seal(draft),cv['revision']+1)
                self.store.event(c,ep['id'],'PINCODE_REJECTED' if decision.kind=='INVALID_ADDRESS' else ('PINCODE_CHECK_UNAVAILABLE' if decision.kind=='ADDRESS_UNAVAILABLE' else 'ADDRESS_PARTIAL'))
                reply=say(lang,'invalid' if decision.kind=='INVALID_ADDRESS' else ('unavailable' if decision.kind=='ADDRESS_UNAVAILABLE' else 'address'))
            elif decision.kind=='PARTIAL_SCHEDULE':
                set_state('COLLECTING_SCHEDULE',self.store.vault.seal(decision.draft),cv['revision']+1)
                reply=policy.prompt(lang,'ask')
            elif decision.kind in ('CANCEL','INVALID_DATE'):
                set_state('COLLECTING',revision=cv['revision']+1)
                reply=say(lang,'cancelled' if decision.kind=='CANCEL' else 'invalid_date')
            else:
                # Preserve partial address/schedule details, but never leave an ambiguous confirmation pending.
                if state not in ('COLLECTING_ADDRESS','COLLECTING_SCHEDULE'):set_state('COLLECTING',revision=cv['revision']+1)
                reply=policy.prompt(lang,'address' if ep['reason']=='ADDRESS_ISSUE' else 'ask')
            if reply is not None:
                if not explicit_stop(text) and decision.kind not in ('POLICY','CLOSE'):reply=policy.style(lang,reply)
                self.store.add_message(c,cid,'agent',reply)
        if op:
            result=await self.executor.run(op)
            if result=='UNKNOWN' and self.executor.replay_window:result=await self.executor.run(op)
            if reply is None:
                with self.store.tx() as c:
                    cv,ep=self.store.context(c,cid,True)
                    if cv['state']=='OPTED_OUT' or cv['owner']=='human' or self.store.suppressed(c,ep):return []
                    policy=self.store.brand_policy(c,ep['tenant'],ep['brand']);lang=policy.lang(lang)
                    o=row(c,select(operations).where(operations.c.id==op));action=o['action']
                    reply=say(lang,('prepaid' if action=='PREPAID' else 'success') if result=='APPLIED' else ('invalid' if o['error']=='PINCODE_UNSERVICEABLE' else 'rejected') if result=='REJECTED' else 'pending')
                    reply=policy.style(lang,reply);self.store.add_message(c,cid,'agent',reply)
        return [reply] if reply else []
