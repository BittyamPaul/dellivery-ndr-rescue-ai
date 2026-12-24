"""Opt-in outbound telephone adapter. No calls are initiated by a scheduler.
An explicitly consented, allowlisted TEST number is required. No calls are recorded.
Signed Twilio callbacks reuse the same Service and TMS operation ledger as chat.
"""
import base64,hashlib,hmac,logging,re,time,xml.etree.ElementTree as ET
from urllib.parse import parse_qs,urlsplit
import httpx
from fastapi import HTTPException,Request,Header
from fastapi.responses import Response
from pydantic import BaseModel,Field,ConfigDict,StrictBool
from sqlalchemy import select,insert,update
from .store import voice_calls as calls,voice_steps as steps,conversations,messages,now,row,uid
from .service import StaleConfirmation
from .multilingual import explicit_stop,affirmative

PHONE=re.compile(r'\+[1-9]\d{7,14}')
ACCOUNT=re.compile(r'AC[0-9a-fA-F]{32}')
SID=re.compile(r'CA[0-9a-fA-F]{32}')
ACTIVE=('COLLECTING','COLLECTING_ADDRESS','COLLECTING_SCHEDULE','AWAITING_CONFIRMATION')
TERMINAL=('completed','busy','failed','no-answer','canceled','rejected','unknown')
LOCALE={'English':'en-IN','Hinglish':'en-IN','Hindi':'hi-IN','Tamil':'ta-IN'}
STT={'English':'en-IN','Hinglish':'hi-IN','Hindi':'hi-IN','Tamil':'ta-IN'}
VOICES={'English':'Google.en-IN-Standard-A','Hinglish':'Google.en-IN-Standard-A','Hindi':'Google.hi-IN-Standard-A','Tamil':'Google.ta-IN-Standard-A'}
PROMPTS={
'English':{'consent':'This is an automated delivery support test. If you are the intended recipient and agree to continue, press 1. Press 9 to stop future messages and calls.','confirm':'Press 1 to confirm this exact request, 2 to decline, 0 for a support specialist, or 9 to opt out.','speak':'Please speak your delivery preference. Press 0 for a support specialist or 9 to opt out.','reminder':'Are you still there? Please respond.','end':'Thank you. Goodbye.','handoff':'A support specialist will review your request. No new change has been submitted.'},
'Hinglish':{'consent':'Yeh automated delivery support test hai. Agar aap sahi recipient hain aur continue karna chahte hain, 1 dabayein. Messages aur calls band karne ke liye 9 dabayein.','confirm':'Is request ko confirm karne ke liye 1, mana karne ke liye 2, support ke liye 0, aur opt out ke liye 9 dabayein.','speak':'Apni delivery preference boliye. Support ke liye 0, opt out ke liye 9 dabayein.','reminder':'Kya aap abhi line par hain? Kripya jawab dein.','end':'Dhanyavaad. Alvida.','handoff':'Support specialist aapki request review karenge. Koi nayi change submit nahi hui hai.'},
'Hindi':{'consent':'यह स्वचालित डिलीवरी सहायता परीक्षण है। यदि आप सही प्राप्तकर्ता हैं और आगे बढ़ना चाहते हैं, तो एक दबाएं। संदेश और कॉल बंद करने के लिए नौ दबाएं।','confirm':'इस अनुरोध की पुष्टि के लिए एक, मना करने के लिए दो, सहायता के लिए शून्य, और संदेश बंद करने के लिए नौ दबाएं।','speak':'कृपया डिलीवरी के लिए अपनी पसंद बोलें। सहायता के लिए शून्य या संदेश बंद करने के लिए नौ दबाएं।','reminder':'क्या आप अभी लाइन पर हैं? कृपया जवाब दें।','end':'धन्यवाद। अलविदा।','handoff':'सहायता विशेषज्ञ आपके अनुरोध की समीक्षा करेंगे। कोई नया बदलाव नहीं भेजा गया है।'},
'Tamil':{'consent':'இது தானியங்கி டெலிவரி உதவி சோதனை. சரியான பெறுநராக இருந்து தொடர விரும்பினால் ஒன்றை அழுத்தவும். செய்திகள் மற்றும் அழைப்புகளை நிறுத்த ஒன்பதை அழுத்தவும்.','confirm':'இக்கோரிக்கையை உறுதிப்படுத்த ஒன்று, மறுக்க இரண்டு, உதவிக்கு பூஜ்ஜியம், விலக ஒன்பது அழுத்தவும்.','speak':'டெலிவரி விருப்பத்தை பேசவும். உதவிக்கு பூஜ்ஜியம் அல்லது விலக ஒன்பது அழுத்தவும்.','reminder':'நீங்கள் இன்னும் அழைப்பில் உள்ளீர்களா? பதிலளிக்கவும்.','end':'நன்றி. விடைபெறுகிறோம்.','handoff':'உதவி நிபுணர் கோரிக்கையை ஆய்வு செய்வார். புதிய மாற்றம் எதுவும் அனுப்பப்படவில்லை.'}}
class StartCall(BaseModel):
    model_config=ConfigDict(extra='forbid')
    conversation_id:str=Field(min_length=1,max_length=128)
    to:str=Field(min_length=8,max_length=16)
    consent_confirmed:StrictBool
def allowed(cfg):return {n.strip() for n in cfg.voice_allowlist.split(',') if n.strip()}
def validate_voice_config(cfg):
    u=urlsplit(cfg.voice_public_base)
    if not ACCOUNT.fullmatch(cfg.voice_sid) or not cfg.voice_token or not PHONE.fullmatch(cfg.voice_from) or cfg.voice_from.startswith('+91') or not allowed(cfg) or not all(PHONE.fullmatch(n) for n in allowed(cfg)):
        raise ValueError('Voice requires Twilio SID/token, allowed test numbers and eligible non-Indian caller ID')
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:
        raise ValueError('Voice requires a public HTTPS origin')
def url(cfg,id,suffix):return cfg.voice_public_base.rstrip('/')+'/api/voice/'+id+'/'+suffix
TRIAL_CAP_SECONDS=660

def trial_capability(cfg,id,suffix,expires):
    # Domain-separated app HMAC; no phone, speech or provider secrets in the URL.
    payload=f'voice-trial-v1:{id}:{suffix}:{expires}'.encode()
    mac=hmac.new(cfg.fingerprint_key.encode(),payload,hashlib.sha256).hexdigest()
    return f'{expires}.{mac}'

def callback_url(cfg,id,suffix,created):
    base=url(cfg,id,suffix)
    if not cfg.voice_trial_mode or suffix=='status':return base
    return base+'?cap='+trial_capability(cfg,id,suffix,int(created)+TRIAL_CAP_SECONDS)

def verify_capability(cfg,id,suffix,cap):
    if not cfg.voice_trial_mode or suffix=='status' or not re.fullmatch(r'[0-9]{1,12}\.[0-9a-f]{64}',cap or ''):return False
    expires=int(cap.split('.',1)[0]);t=now()
    if not t<expires<=t+TRIAL_CAP_SECONDS:return False
    return hmac.compare_digest(trial_capability(cfg,id,suffix,expires),cap)

def verify_signature(secret,url_value,params,signature):
    payload=url_value+''.join(k+params[k] for k in sorted(params))
    expected=base64.b64encode(hmac.new(secret.encode(),payload.encode(),hashlib.sha1).digest()).decode()
    return bool(signature) and hmac.compare_digest(expected,signature)
def xml_reply(root):return ET.tostring(root,encoding='unicode',short_empty_elements=True)
def xml_say(root,lang,text):
    ET.SubElement(root,'Say',{'language':LOCALE[lang],'voice':VOICES[lang]}).text=text
def hang(lang='English',text=None):
    r=ET.Element('Response')
    if text:xml_say(r,lang,text)
    ET.SubElement(r,'Hangup')
    return xml_reply(r)
def gather(cfg,call_id,step,stage,lang,text,created):
    r=ET.Element('Response')
    attrs={'action':callback_url(cfg,call_id,'turn/'+str(step),created),'method':'POST','timeout':'8','actionOnEmptyResult':'true','numDigits':'1'}
    if stage in ('consent','confirm'):attrs['input']='dtmf'
    else:attrs.update(input='speech dtmf',language=STT[lang],speechTimeout='auto')
    g=ET.SubElement(r,'Gather',attrs)
    if text:xml_say(g,lang,text)
    xml_say(g,lang,PROMPTS[lang]['consent' if stage=='consent' else 'confirm' if stage=='confirm' else 'speak'])
    return xml_reply(r)
def xml_response(data):return Response(data,media_type='application/xml')
def last_agent(store,c,cid):
    m=row(c,select(messages).where(messages.c.conversation==cid,messages.c.sender=='agent').order_by(messages.c.seq.desc()))
    return store.vault.open(m['text_enc']) if m else ''
def handoff(store,c,v,e,reason):
    if v['state']=='OPTED_OUT' or store.suppressed(c,e):return
    if v['owner']=='agent':
        # Never undo an in-flight operation; only revoke future autonomy.
        state='COLLECTING' if v['state'] in ACTIVE else v['state']
        c.execute(update(conversations).where(conversations.c.id==v['id']).values(owner='human',state=state,proposal_enc=None,revision=v['revision']+1))
        store.event(c,e['id'],reason)
def install_voice(app,cfg,admin,svc):
    def gate():
        if not cfg.voice_enabled:raise HTTPException(404,'Voice disabled')
    def diagnostic(request,suffix,reason):
        # Never log request URLs, IDs, signatures, phone numbers or speech.
        logging.getLogger('uvicorn.error').info('Voice webhook %s %s %s',suffix.split('/')[0],request.method,reason)
    async def form(request,id,suffix):
        gate()
        signed_url=url(cfg,id,suffix)
        trial_callback=cfg.voice_trial_mode and suffix!='status'
        trial_get=trial_callback and request.method=='GET' and suffix=='start'
        query=request.scope.get('query_string',b'')
        if len(query)>16000:raise HTTPException(413,'Callback too large')
        try:
            query_text=query.decode('ascii')
            qp=parse_qs(query_text,keep_blank_values=True,max_num_fields=100)
            if any(len(v)!=1 for v in qp.values()):raise ValueError
        except (ValueError,UnicodeError):raise HTTPException(400,'Invalid callback') from None
        cap=qp.get('cap',[''])[0]
        if query:
            if not trial_callback or (not trial_get and set(qp)!={'cap'}):
                diagnostic(request,suffix,'invalid-query');raise HTTPException(400,'Invalid callback')
            signed_url+='?'+query_text
        if trial_get:raw=query
        else:
            if request.method!='POST' or not request.headers.get('content-type','').startswith('application/x-www-form-urlencoded'):
                diagnostic(request,suffix,'invalid-method-or-content-type');raise HTTPException(400,'Invalid callback')
            raw=await request.body()
        if len(raw)>16000:raise HTTPException(413,'Callback too large')
        try:
            pairs=parse_qs(raw.decode('utf-8'),keep_blank_values=True,max_num_fields=100)
            if any(len(v)!=1 for v in pairs.values()):raise ValueError
            params={k:v[0] for k,v in pairs.items()}
        except (ValueError,UnicodeError):raise HTTPException(400,'Invalid callback') from None
        signature=request.headers.get('X-Twilio-Signature')
        capability=False
        if signature:
            if not verify_signature(cfg.voice_token,signed_url,{} if trial_get else params,signature):
                diagnostic(request,suffix,'invalid-signature');raise HTTPException(403,'Invalid callback signature')
        elif trial_callback and verify_capability(cfg,id,suffix,cap):
            capability=True
        else:
            diagnostic(request,suffix,'missing-signature-or-invalid-capability');raise HTTPException(403,'Invalid callback signature')
        if params.get('AccountSid')!=cfg.voice_sid or not SID.fullmatch(params.get('CallSid','')):
            diagnostic(request,suffix,'invalid-account-or-call');raise HTTPException(403,'Invalid callback signature')
        diagnostic(request,suffix,'trial-capability-authenticated' if capability else 'authenticated')
        return params,capability
    def bound(store,c,id,params,capability=False):
        item=row(c,select(calls).where(calls.c.id==id).with_for_update())
        if not item:raise HTTPException(404,'Unknown call')
        fp=store.vault.fingerprint('twilio-call',params['CallSid'])
        if capability and (not item['sid_fp'] or now()>=int(item['created'])+TRIAL_CAP_SECONDS):
            # Never bind an unsigned proxy request to an unconfirmed provider call.
            raise HTTPException(403,'Trial call not bound or expired')
        if item['sid_fp'] and not hmac.compare_digest(item['sid_fp'],fp):raise HTTPException(403,'Call mismatch')
        if not item['sid_fp']:c.execute(update(calls).where(calls.c.id==id).values(sid_fp=fp))
        return item
    def stage_for(v):
        return 'confirm' if v['state']=='AWAITING_CONFIRMATION' and v['proposal_enc'] else 'talk'
    def cached(store,c,id,step):
        old=row(c,select(steps).where(steps.c.call==id,steps.c.step==step))
        return (True,store.vault.open(old['xml_enc']) if old['xml_enc'] else None) if old else (False,None)
    def record(store,c,id,step,content):
        c.execute(update(steps).where(steps.c.call==id,steps.c.step==step).values(xml_enc=store.vault.seal(content)))
    @app.get('/api/admin/voice/config')
    async def voice_config(authorization:str|None=Header(default=None)):
        admin(authorization);return {'enabled':cfg.voice_enabled,'test_only':True}
    @app.get('/api/admin/voice/calls/{cid}')
    async def voice_detail(cid:str,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);store=svc(request).store
        with store.tx() as c:
            r=row(c,select(calls.c.id,calls.c.status,calls.c.stage,calls.c.created,calls.c.updated).where(calls.c.conversation==cid))
            return {'call':dict(r) if r else None}
    @app.post('/api/admin/voice/calls')
    async def start(body:StartCall,request:Request,authorization:str|None=Header(default=None)):
        admin(authorization);gate()
        if not body.consent_confirmed or body.to not in allowed(cfg):raise HTTPException(403,'Only consented allowlisted test numbers')
        store=svc(request).store;id=uid();created=now()
        with store.tx() as c:
            v,e=store.context(c,body.conversation_id,True)
            if not v:raise HTTPException(404,'Not found')
            if v['state'] not in ACTIVE or v['owner']!='agent' or store.suppressed(c,e):raise HTTPException(409,'Conversation not eligible for a call')
            old=row(c,select(calls).where(calls.c.conversation==v['id']))
            if old:raise HTTPException(409,'A call attempt already exists; use a new synthetic case')
            c.execute(insert(calls).values(id=id,conversation=v['id'],recipient_fp=store.vault.fingerprint('voice-recipient',body.to),status='starting',stage='consent',step=0,silences=0,created=created,updated=created))
            store.event(c,e['id'],'VOICE_CALL_REQUESTED')
        # Never retry call creation on timeout or provider error: dispatch may have succeeded.
        status='unknown';sid=None;provider_detail=''
        # Trial accounts expose a smaller Calls API surface. Default mode retains
        # the explicit ring/time limits and no-recording flag; neither mode requests recording.
        payload={'To':body.to,'From':cfg.voice_from,'Url':callback_url(cfg,id,'start',created),'StatusCallback':url(cfg,id,'status')}
        if not cfg.voice_trial_mode:
            payload.update(Method='POST',StatusCallbackMethod='POST',StatusCallbackEvent='completed',Timeout='20',TimeLimit='180',Record='false')
        try:
            r=await request.app.state.voice_client.post('https://api.twilio.com/2010-04-01/Accounts/'+cfg.voice_sid+'/Calls.json',
                auth=(cfg.voice_sid,cfg.voice_token),data=payload)
            if r.status_code==201:
                data=r.json();sid=data.get('sid');status='queued' if SID.fullmatch(sid or '') else 'unknown'
            elif 400<=r.status_code<500:
                status='rejected';provider_detail='HTTP '+str(r.status_code)
                # Never persist provider messages, numbers, URLs, or raw response bodies.
                try:
                    code=r.json().get('code')
                    if type(code) is int and 10000<=code<=999999:
                        provider_detail+='; Twilio code '+str(code)
                except (ValueError,AttributeError):pass
        except (httpx.HTTPError,ValueError,TypeError):pass
        with store.tx() as c:
            item=row(c,select(calls).where(calls.c.id==id).with_for_update())
            values={'updated':now()}
            if item['status']=='starting':values['status']=status
            if sid and SID.fullmatch(sid):
                fp=store.vault.fingerprint('twilio-call',sid)
                if item['sid_fp'] and item['sid_fp']!=fp:values['status']='unknown'
                else:values['sid_fp']=fp
            c.execute(update(calls).where(calls.c.id==id).values(**values))
            _,e=store.context(c,body.conversation_id);store.event(c,e['id'],'VOICE_DISPATCH_'+status.upper(),provider_detail)
        return {'call_id':id,'status':status,'test_only':True}
    @app.api_route('/api/voice/{id}/start',methods=['POST','GET'],include_in_schema=False)
    async def pickup(id:str,request:Request):
        started=time.monotonic()
        params,capability=await form(request,id,'start');store=svc(request).store
        with store.tx() as c:
            item=bound(store,c,id,params,capability);v,e=store.context(c,item['conversation'],True)
            policy=store.brand_policy(c,e['tenant'],e['brand']);lang=policy.lang(v['language'])
            if item['status'] in TERMINAL or v['state'] not in ACTIVE or v['owner']!='agent' or store.suppressed(c,e):return xml_response(hang())
            old,data=cached(store,c,id,-1)
            if old:return xml_response(data or hang())
            content=gather(cfg,id,0,'consent',lang,'',item['created'])
            c.execute(insert(steps).values(call=id,step=-1,xml_enc=store.vault.seal(content),created=now()))
            c.execute(update(calls).where(calls.c.id==id).values(status='in-progress',updated=now()))
            store.event(c,e['id'],'VOICE_CONNECTED')
        diagnostic(request,'start','twiml-ready-ms='+str(round((time.monotonic()-started)*1000)))
        return xml_response(content)
    @app.post('/api/voice/{id}/turn/{step}')
    async def turn(id:str,step:int,request:Request):
        params,capability=await form(request,id,'turn/'+str(step));service=svc(request);store=service.store
        digit=params.get('Digits','');speech=params.get('SpeechResult','').strip()[:4000];revision=None;text=None;reply=None;end=False
        with store.tx() as c:
            item=bound(store,c,id,params,capability);v,e=store.context(c,item['conversation'],True);cid=v['id']
            policy=store.brand_policy(c,e['tenant'],e['brand']);lang=policy.lang(v['language'])
            # Revoked contact must not receive cached prior prompts.
            if v['state']=='OPTED_OUT' or store.suppressed(c,e):return xml_response(hang())
            if item['status'] in TERMINAL or item['stage']=='ended':return xml_response(hang())
            old,data=cached(store,c,id,step)
            if old:return xml_response(data or hang()) # duplicate in-flight callbacks fail closed
            max_step=8 if cfg.voice_trial_mode else 12
            if item['status'] in TERMINAL or item['step']!=step or step>max_step:return xml_response(hang())
            c.execute(insert(steps).values(call=id,step=step,created=now()))
            stage=item['stage'];silences=item['silences']
            if digit=='9' or explicit_stop(speech):
                text='STOP';end=True
            elif stage=='consent':
                if digit!='1':end=True;reply=PROMPTS[lang]['end']
                elif v['owner']!='agent' or v['state'] not in ACTIVE:end=True
                else:store.event(c,e['id'],'VOICE_CONSENT_ACCEPTED');reply=last_agent(store,c,cid)
            elif v['owner']!='agent' or v['state'] not in ACTIVE:
                end=True;reply=PROMPTS[lang]['handoff'] if v['owner']=='human' else PROMPTS[lang]['end']
            elif digit=='0':
                handoff(store,c,v,e,'VOICE_HUMAN_HANDOFF');end=True;reply=PROMPTS[lang]['handoff']
            elif not digit and not speech:
                if silences or v['reminded'] is not None:
                    handoff(store,c,v,e,'VOICE_NO_REPLY_HANDOFF');end=True;reply=PROMPTS[lang]['handoff']
                else:
                    silences=1;c.execute(update(conversations).where(conversations.c.id==cid).values(reminded=now()))
                    reply=PROMPTS[lang]['reminder'];store.add_message(c,cid,'agent',reply);store.event(c,e['id'],'VOICE_REMINDER_CREATED')
            elif stage=='confirm':
                # Only DTMF confirming the exact spoken proposal revision can write.
                if digit=='1' and item['prompt_revision'] is not None:text='yes';revision=item['prompt_revision']
                elif digit=='2':text='cancel change'
                else:reply=last_agent(store,c,cid)
            elif speech:
                if affirmative(speech) or (v['state']=='AWAITING_CONFIRMATION' and v['proposal_enc']):reply=last_agent(store,c,cid)
                else:text=speech
            else:reply=last_agent(store,c,cid)
            c.execute(update(calls).where(calls.c.id==id).values(silences=silences,updated=now()))
        if text is not None:
            try:
                replies=await service.turn(cid,text,expected_revision=revision,allow_confirmation=revision is not None)
                reply=' '.join(replies or [])
            except StaleConfirmation:reply=None # re-present the current proposal, not the stale one
        with store.tx() as c:
            item=bound(store,c,id,params,capability);v,e=store.context(c,cid,True);lang=store.brand_policy(c,e['tenant'],e['brand']).lang(v['language'])
            # Stop when user opts out, a human takes over, or the conversation ends.
            if v['state']=='OPTED_OUT' or store.suppressed(c,e):
                content=hang(lang,reply if text=='STOP' else None);end=True
            elif end or v['owner']!='agent' or v['state'] not in ACTIVE or step>=max_step:
                content=hang(lang,reply or PROMPTS[lang]['end']);end=True
            else:
                next_stage=stage_for(v)
                if next_stage=='confirm':
                    _,_,desc=store.vault.open(v['proposal_enc']);reply=desc
                content=gather(cfg,id,step+1,next_stage,lang,reply or last_agent(store,c,cid),item['created'])
                c.execute(update(calls).where(calls.c.id==id).values(stage=next_stage,prompt_revision=v['revision'] if next_stage=='confirm' else None,step=step+1,updated=now()))
            if end:c.execute(update(calls).where(calls.c.id==id).values(stage='ended',step=step+1,updated=now()))
            record(store,c,id,step,content)
        return xml_response(content)
    @app.post('/api/voice/{id}/status')
    async def status(id:str,request:Request):
        params,capability=await form(request,id,'status');store=svc(request).store
        status=params.get('CallStatus','')
        if status not in ('queued','ringing','in-progress','completed','busy','failed','no-answer','canceled'):raise HTTPException(400,'Invalid call status')
        with store.tx() as c:
            item=bound(store,c,id,params,capability);v,e=store.context(c,item['conversation'],True)
            if item['status']!=status and item['status'] not in TERMINAL:
                c.execute(update(calls).where(calls.c.id==id).values(status=status,updated=now()))
                store.event(c,e['id'],'VOICE_STATUS_'+status.upper().replace('-','_'))
        return Response(status_code=204)
