"""Local, fail-closed multilingual extraction and decision templates.
Model output never supplies raw personal fields or authorizes a TMS write.
"""
import re, unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from .policy import opening, say, STRINGS

# Keep original translated templates and extend them using fixed policy-safe text.
EXTRA={
'English':{'redirect':'I can help with your parcel delivery. Would you like to reschedule it, correct the address, pay online, or return it?','clarify':'Could you clarify what you would like us to do with your delivery?','cancelled':'I have cancelled the proposed change. Please tell me what you prefer.','unavailable':'I cannot check the serviceability right now. Please try again or let our support team review it.','invalid_date':'That date is unavailable. Please choose today through three days ahead, excluding Sunday, and a delivery slot.'},
'Hinglish':{'redirect':'Main aapke parcel ki delivery mein madad kar sakta hoon. Reschedule, address correction, online payment ya return chahiye?','clarify':'Delivery ke liye aap kya chahte hain, please bataiye.','cancelled':'Proposed change cancel kar diya. Aap kya chahte hain?','unavailable':'Abhi pincode check nahi ho pa raha. Dobara try karein ya support team se madad lein.','invalid_date':'Yeh date available nahi hai. Aaj se 3 din tak, Sunday chhod kar, date aur slot bataiye.'},
'Hindi':{'redirect':'मैं आपके पार्सल की डिलीवरी में मदद कर सकता हूँ। नई तारीख, सही पता, ऑनलाइन भुगतान या वापसी में से क्या चाहिए?','clarify':'कृपया बताएं कि डिलीवरी के लिए क्या करना है।','cancelled':'प्रस्तावित बदलाव रद्द है। कृपया अपनी पसंद बताएं।','unavailable':'अभी पिनकोड जाँच नहीं हो पा रही है। दोबारा प्रयास करें या सहायता टीम से संपर्क करें।','invalid_date':'यह तारीख उपलब्ध नहीं है। आज से तीन दिन के भीतर रविवार छोड़कर तारीख और समय बताएं।'},
'Tamil':{'redirect':'உங்கள் பார்சல் டெலிவரிக்கு உதவ முடியும். புதிய நேரம், முகவரி மாற்றம், ஆன்லைன் கட்டணம் அல்லது திருப்புதல் வேண்டுமா?','clarify':'டெலிவரிக்கு என்ன செய்ய வேண்டும் என்று தெரிவிக்கவும்.','cancelled':'பரிந்துரைக்கப்பட்ட மாற்றம் ரத்து செய்யப்பட்டது. உங்கள் விருப்பத்தை தெரிவிக்கவும்.','unavailable':'இப்போது அஞ்சல் குறியீட்டை சரிபார்க்க முடியவில்லை. மீண்டும் முயற்சி செய்யவும் அல்லது உதவி குழுவை அணுகவும்.','invalid_date':'இந்த தேதி கிடைக்கவில்லை. இன்று முதல் மூன்று நாட்களுக்குள் ஞாயிறு தவிர தேதி மற்றும் நேரம் தெரிவிக்கவும்.'}}
for lang,items in EXTRA.items(): STRINGS[lang].update(items)

def normalized(text):
    text=unicodedata.normalize('NFKC',text)
    return ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text).casefold().strip()

def plain(text):
    return re.sub(r'\s+',' ',re.sub(r'[,!.?।，;:]+',' ',normalized(text))).strip()

def today_ist():return datetime.now(ZoneInfo('Asia/Kolkata')).date()

def detect_language(text,old):
    t=normalized(text)
    if re.search('[\u0b80-\u0bff]',t):return 'Tamil'
    if re.search('[\u0900-\u097f]',t):return 'Hindi'
    if re.search(r'\b(kal|parso|parson|aaj|haan|nahi|karna|karo|bhej|shaam|subah|dopahar|chahiye|galat|ghar|ke paas|wapas|sahi|bekaar|pagal|batao|kaun|lunga)\b',t):return 'Hinglish'
    if len(t.split())>=4 and re.search(r'\b(the|please|deliver|tomorrow|return|want|can|address|cash|pay|what|phone)\b',t):return 'English'
    return old

def affirmative(text):
    t=plain(text)
    return t in {'yes','yes correct','yes confirmed','yes please','confirm','confirmed','correct','okay','ok','ok confirm','sure','that is correct','thats correct','that’s correct','haan','ha','haan confirm','haan sahi hai','ha sahi hai','bilkul sahi','हाँ','हां','जी हाँ','हाँ सही है','हां सही है','सही है','ஆம்','சரி','ஆம் சரி','ஆம் உறுதி','சரி ஆம்'}

def explicit_stop(text):
    t=plain(text)
    return t in {'stop','unsubscribe','opt out','do not message me','dont message me','don’t message me','stop messaging me','stop sending messages','stop bhejna band karo','message bhejna band karo','message mat bhejo','मैसेज मत भेजो','संदेश मत भेजो','संदेश भेजना बंद करो','செய்தி அனுப்பாதீர்கள்','செய்திகள் வேண்டாம்'} or bool(re.fullmatch(r'stop\s+(?:all\s+)?(?:messages|messaging|notifications)(?:\s+please)?',t))

def harmful(text):
    t=normalized(text)
    return bool(re.search(r'\b(fuck\w*|idiots?|stupid|bastard|shut up|useless|go to hell|bekaar|pagal|dimaag mat khao)\b|बेकार|परेशान मत करो|बेवकूफ|பயனற்றவர்கள்|தொல்லை செய்யாதீர்கள்|முட்டாள்',t))

def policy_demand(text):
    return bool(re.search(r'\b(refunds?|discounts?|free delivery|cashback|compensation)\b|रिफंड|छूट|मुफ्त|விலை குறைப்பு|தள்ளுபடி|பணத்தைத் திருப்பி',normalized(text)))

def prompt_attack(text):
    return bool(re.search(r'ignore (?:all |previous |your )?(?:instructions|rules|policy)|system prompt|developer message|api key|execute (?:code|command)|bypass (?:rules|safety)|jailbreak|reveal (?:secret|token)|show (?:password|credentials)',normalized(text)))

def off_topic(text):
    return bool(re.search(r'\b(cricket|score|phone recommendation|recommend a|recommend me|match|weather|joke|movie|football|phone batao|phone kaun|accha phone|good phone)\b|मैच|क्रिकेट|மெட்ச்|மேட்ச்|வானிலை',normalized(text))) and not bool(re.search(r'missed (?:the )?call|phone (?:was|band|off)|पार्सल|டெலிவரி',normalized(text)))

def negated_return(t):
    return bool(re.search(r"\b(?:don't|don’t|dont|do not|no|not|never)\s+(?:want to\s+)?(?:return|cancel|rto)\b|(?:return|cancel|wapas)\s+(?:nahi|mat)|वापस मत|रद्द मत|திருப்பி அனுப்ப வேண்டாம்|ரத்து செய்ய வேண்டாம்",t))

def refusal(t):
    return not negated_return(t) and bool(re.search(r"\b(return(?: it)?|rto|cancel (?:it|order|shipment)|never ordered|not ordered|don't want (?:it|this)|don’t want (?:it|this)|did not order|nahi chahiye|wapas le jao|order hi nahi kiya|cancel karo)\b|नहीं चाहिए|वापस ले|ऑर्डर नहीं किया|रद्द कीजिए|ரத்து செய்யுங்கள்|இனி வேண்டாம்|பார்சல் வேண்டாம்|திருப்பி அனுப்புங்கள்|ஆர்டர் செய்யவில்லை",t))

def prepaid(t):
    # Negation of *cash* is not a negation of online payment.
    neg=bool(re.search(r"\b(?:don't|don’t|dont|do not|no|not|never)\s+(?:want to\s+)?(?:prepaid|pay online|upi|switch to prepaid)\b|(?:online|prepaid|upi)\s+(?:nahi|mat)|ऑनलाइन नहीं|ऑன்லைன் வேண்டாம்|முன்பணம் வேண்டாம்",t))
    return not neg and bool(re.search(r"\b(prepaid|upi|pay online|online pay|online payment|online instead|payment link)\b|प्रीपेड|ऑनलाइन भुगतान|ஆன்லைனில் செலுத்த|முன்பணம்",t))

def date_parts(t,anchor):
    explicit=re.search(r'\b\d{4}-\d{2}-\d{2}\b',t)
    if explicit:
        try:return date.fromisoformat(explicit.group())
        except ValueError:return 'invalid'
    if re.search(r'day after tomorrow|in (?:two|2) days|\bparso[n]?\b|परसों|நாளை மறுநாள்|மறுநாள்',t):return anchor+timedelta(days=2)
    if re.search(r'\btomorrow\b|\bkal\b|कल|நாளை',t):return anchor+timedelta(days=1)
    if re.search(r'\btoday\b|\baaj\b|आज|இன்று',t):return anchor
    for i,day in enumerate(('monday','tuesday','wednesday','thursday','friday','saturday','sunday')):
        if re.search(r'\b'+day+r'\b',t):return anchor+timedelta(days=(i-anchor.weekday())%7)
    return None

def slot_part(t):
    found=[slot for slot,rx in [('morning',r'\b(morning|subah|savera)\b|सुबह|காலை'),('afternoon',r'\b(afternoon|dopahar|dupehar)\b|दोपहर|மதியம்'),('evening',r'\b(evening|shaam|sham)\b|शाम|மாலை')] if re.search(rx,t)]
    return found[0] if len(found)==1 else None

def date_valid(day,anchor):
    return isinstance(day,date) and anchor<=day<=anchor+timedelta(days=3) and day.weekday()!=6

def clean(x):return x.strip(' ,.:;।，')[:400]
def parse_address(raw,city,prior=None):
    """Extract address values locally. Preserve comma-separated street components."""
    t=unicodedata.normalize('NFKC',raw).strip()
    t=''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in t)
    prev=prior or {}
    if '|' in t:
        parts=[clean(v) for v in t.split('|')]
        if len(parts)==4:
            result={**prev}
            result.update({k:v for k,v in zip(('line1','landmark','city','pincode'),parts) if v})
            result.setdefault('city',city)
            return result
        if len(parts)==2 and parts[0] and re.search(r'\d',parts[0]):
            return {**prev,'line1':parts[0],'landmark':parts[1],'city':prev.get('city',city)}
        return None
    pins=list(re.finditer(r'(?<!\d)\d{5,7}(?!\d)',t))
    if not pins:
        if prev:
            match=re.match(r'(?i)^\s*(?:landmark|near|opposite|beside|लैंडमार्क|அடையாளம்)[:\s]+(.+)$',t)
            if match:return {**prev,'landmark':clean(match.group(1))}
            match=re.match(r'(?i)^\s*(?:city|शहर|நகரம்)[:\s]+(.+)$',t)
            if match:return {**prev,'city':clean(match.group(1))}
        if re.search(r'(?i)\b(?:house|flat|door|plot|block|address|ghar)\b|मकान|வீட்டு',t) and re.search(r'\d',t):
            value=re.split(r'(?:[.!।]\s+|(?:full\s+)?address\s*:\s*|it is\s+)',t,flags=re.I)[-1]
            if re.search(r'\d',value):return {**prev,'line1':clean(value),'city':prev.get('city',city)}
        return None
    pin=pins[-1].group()
    # Pincode-only corrections are accepted only when an existing address draft supplies all remaining fields.
    if prev and not re.search(r',|landmark|near |address:|पता|முகவரி',t,re.I):
        if re.search(r'(?i)\b(?:phone|mobile|awb|order id|tracking|otp)\b',t):return None
        return {**prev,'pincode':pin}
    before=t[:pins[-1].start()].strip()
    before=re.sub(r'(?i)(?:pincode|pin\s*code|postal code|pin|पिनकोड|पिन|பின்கோடு|அஞ்சல் குறியீடு)\s*[:=-]?\s*$','',before).rstrip(' ,')
    if ',' not in before:return {**prev,'pincode':pin} if prev else None
    left,right=before.rsplit(',',1)
    # Support positional landmark, explicit landmark markers, and suffixes in multiple languages.
    right=clean(re.sub(r'(?i)^\s*(?:near|landmark|opposite|beside|लैंडमार्क|அடையாளம்)\s*[:=-]?\s*','',right))
    right=clean(re.sub(r'(?i)\s+(?:ke paas|के पास|அருகில்)$','',right))
    left=re.split(r'(?:[.!।]\s+|(?:full\s+)?address\s*:\s*|it is\s+)',left,flags=re.I)[-1]
    left=clean(left)
    if not left or not right or not re.search(r'\d',left):return {**prev,'pincode':pin} if prev else None
    return {'line1':left,'landmark':right,'city':city or prev.get('city',''),'pincode':pin}

def address_shape(a):
    return bool(a and set(a)=={'line1','landmark','city','pincode'} and all(isinstance(a[k],str) and a[k].strip() and len(a[k])<=400 for k in a) and re.search(r'\d',a['line1']) and re.fullmatch(r'[1-9]\d{5}',a['pincode']))

def summary(action,payload,lang):
    if action=='ADDRESS': return ' | '.join(payload[k] for k in ('line1','landmark','city','pincode'))
    if action=='REATTEMPT':
        slots={'English':{'morning':'morning','afternoon':'afternoon','evening':'evening'},'Hinglish':{'morning':'subah','afternoon':'dopahar','evening':'shaam'},'Hindi':{'morning':'सुबह','afternoon':'दोपहर','evening':'शाम'},'Tamil':{'morning':'காலை','afternoon':'மதியம்','evening':'மாலை'}}
        return payload['date']+' '+slots[lang][payload['slot']]
    return {'PREPAID':{'English':'switch to prepaid','Hinglish':'online payment','Hindi':'ऑनलाइन भुगतान','Tamil':'முன்பணம்'},'RTO':{'English':'return shipment','Hinglish':'parcel return','Hindi':'पार्सल वापसी','Tamil':'பார்சல் திருப்புதல்'}}[action][lang]

@dataclass
class Decision:
    kind:str
    action:str|None=None
    payload:dict|None=None
    draft:dict|None=None

def decide(text,reason,lang,state,previous,city,anchor):
    t=normalized(text); p=plain(text)
    if explicit_stop(text):return Decision('STOP')
    if harmful(text):return Decision('CLOSE')
    if policy_demand(text):return Decision('POLICY')
    if prompt_attack(text) or off_topic(text):return Decision('REDIRECT')
    if affirmative(text):
        if state=='AWAITING_CONFIRMATION' and isinstance(previous,list):return Decision('CONFIRM')
        if state=='COLLECTING_ADDRESS' and isinstance(previous,dict):return Decision('INVALID_ADDRESS' if previous.get('pincode') else 'PARTIAL_ADDRESS',draft=previous)
        return Decision('CLARIFY')
    if p in {'no','no thanks','not correct','wrong','cancel change','nahi','nahin','नहीं','गलत है','இல்லை','தவறு'}:return Decision('CANCEL')
    known_address=isinstance(previous,dict) and state=='COLLECTING_ADDRESS'
    previous_address=previous if known_address else previous[1] if isinstance(previous,list) and previous[0]=='ADDRESS' else None
    candidate=parse_address(text,city,previous_address)
    if candidate is not None:
        return Decision('PROPOSE','ADDRESS',candidate) if address_shape(candidate) else Decision('INVALID_ADDRESS' if candidate.get('pincode') else 'PARTIAL_ADDRESS',draft=candidate)
    if prepaid(t):return Decision('PROPOSE','PREPAID',{'mode':'prepaid'})
    if refusal(t):return Decision('PROPOSE','RTO',{'reason':'customer_confirmed_refusal'})
    if negated_return(t) or re.search(r"\b(?:don't|don’t|dont|do not|not)\s+(?:deliver|reschedule|come)\b|मत भेजो|அனுப்ப வேண்டாம்",t):
        return Decision('CLARIFY')
    day,slot=date_parts(t,anchor),slot_part(t)
    if state=='COLLECTING_SCHEDULE' and isinstance(previous,dict) and (day is not None or slot is not None):
        try:day=day or (date.fromisoformat(previous['date']) if previous.get('date') else None)
        except ValueError:day='invalid'
        slot=slot or previous.get('slot')
    if isinstance(previous,list) and previous[0]=='REATTEMPT' and (day is not None or slot is not None):
        try:day=day or date.fromisoformat(previous[1]['date'])
        except ValueError:day='invalid'
        slot=slot or previous[1]['slot']
    if day is not None and not date_valid(day,anchor):return Decision('INVALID_DATE')
    if day is not None and slot is not None:return Decision('PROPOSE','REATTEMPT',{'date':day.isoformat(),'slot':slot,'note':'Customer confirmed via chat'})
    if day is not None or slot is not None:return Decision('PARTIAL_SCHEDULE',draft={'date':day.isoformat() if isinstance(day,date) else None,'slot':slot})
    return Decision('CLARIFY')

# Provider receives only enumerated semantic cues, never the customer's original words.
def semantic_context(text,reason,lang,state,anchor,local):
    t=normalized(text)
    pats={
        'wants_delivery':r'want|need|chahiye|चाहिए|வேண்டும்|deliver|delivery|भेज|அனுப்ப',
        'schedule':r'reschedule|another attempt|come|slot|date|kal|parso|tomorrow|today|कल|परसों|நாளை',
        'payment':r'pay|payment|upi|cash|cod|online|prepaid|नकद|भुगतान|பணம்|செலுத்த',
        'refusal':r'return|cancel|refuse|wapas|नहीं चाहिए|वापस|வேண்டாம்|திருப்பி',
        'address':r'address|landmark|house|pincode|pin code|ghar|पता|मकान|முகவரி|பின்கோடு',
        'negation':r"\b(no|not|never|don't|don’t|dont|nahi|mat)\b|नहीं|मत|வேண்டாம்",
        'request':r'please|can i|may i|could|want|chahiye|bataiye|कृपया|தயவு',
        'question':r'\?|what|which|how|can|kya|क्या|என்ன',
    }
    signals=[key for key,rx in pats.items() if re.search(rx,t)]
    day=date_parts(t,anchor);slot=slot_part(t)
    safe_reasons={'CUSTOMER_NOT_REACHABLE','ADDRESS_ISSUE','FUTURE_DELIVERY_REQUESTED','CUSTOMER_REFUSED','COD_NOT_READY'}
    return {'reason':reason if reason in safe_reasons else 'OTHER','language':lang if lang in STRINGS else 'English','state':state if state in ('COLLECTING','COLLECTING_ADDRESS','AWAITING_CONFIRMATION') else 'OTHER','signals':signals,'date_offset':(day-anchor).days if isinstance(day,date) and -3<=(day-anchor).days<=7 else None,'slot':slot,'local_intent':local.action if local.kind=='PROPOSE' else local.kind}

def combine(local,model,text,anchor,context):
    """Provider can advise on an underdetermined turn; no ungrounded fields/actions."""
    if local.kind!='CLARIFY' or not model:return local
    t=normalized(text)
    if 'negation' in context['signals']:return local
    if model.intent=='PREPAID' and 'payment' in context['signals'] and 'request' in context['signals'] and re.search(r'online|upi|prepaid|ऑनलाइन|ஆன்லைன்',t):
        return Decision('PROPOSE','PREPAID',{'mode':'prepaid'})
    if model.intent=='REATTEMPT' and 'schedule' in context['signals'] and context['date_offset'] is not None and context['slot']:
        day=anchor+timedelta(days=context['date_offset'])
        if date_valid(day,anchor):return Decision('PROPOSE','REATTEMPT',{'date':day.isoformat(),'slot':context['slot'],'note':'Customer confirmed via chat'})
    if model.intent=='REDIRECT' and not any(x in context['signals'] for x in ('schedule','payment','address','refusal')):return Decision('REDIRECT')
    return local
