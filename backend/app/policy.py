"""Deterministic Phase 2 smoke-test policy, not the final multilingual agent."""
import re
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from .executor import valid_date

OPEN={
'English':{'CUSTOMER_NOT_REACHABLE':'We could not deliver your parcel. What date and slot work for another attempt?','ADDRESS_ISSUE':'We could not locate your address. Please share your house number, address, landmark, city and pincode.','FUTURE_DELIVERY_REQUESTED':'When would you like your delivery? Please share a date and slot.','CUSTOMER_REFUSED':'Do you still want to receive your parcel, or would you like to return it?','COD_NOT_READY':'Would you like to switch to prepaid or reschedule your delivery?'},
'Hindi':{'CUSTOMER_NOT_REACHABLE':'आपका पार्सल डिलीवर नहीं हो पाया। कृपया नई तारीख और समय बताएं।','ADDRESS_ISSUE':'कृपया सही मकान नंबर, पता, लैंडमार्क, शहर और पिनकोड बताएं।','FUTURE_DELIVERY_REQUESTED':'कृपया डिलीवरी की नई तारीख और समय बताएं।','CUSTOMER_REFUSED':'क्या आप पार्सल लेना चाहते हैं या वापस भेजना चाहते हैं?','COD_NOT_READY':'क्या आप ऑनलाइन भुगतान करना चाहते हैं या डिलीवरी का समय बदलना चाहते हैं?'},
'Tamil':{'CUSTOMER_NOT_REACHABLE':'உங்கள் பார்சலை வழங்க முடியவில்லை. புதிய தேதி மற்றும் நேரத்தை தெரிவிக்கவும்.','ADDRESS_ISSUE':'வீட்டு எண், முகவரி, அடையாளம், நகரம் மற்றும் அஞ்சல் குறியீட்டை தெரிவிக்கவும்.','FUTURE_DELIVERY_REQUESTED':'புதிய டெலிவரி தேதி மற்றும் நேரத்தை தெரிவிக்கவும்.','CUSTOMER_REFUSED':'பார்சலை பெற விரும்புகிறீர்களா அல்லது திருப்பி அனுப்ப வேண்டுமா?','COD_NOT_READY':'முன்பணம் செலுத்த விரும்புகிறீர்களா அல்லது டெலிவரியை மாற்ற வேண்டுமா?'},
'Hinglish':{'CUSTOMER_NOT_REACHABLE':'Aapka parcel deliver nahi ho paya. Nayi date aur slot bataiye.','ADDRESS_ISSUE':'Sahi house number, address, landmark, city aur pincode bataiye.','FUTURE_DELIVERY_REQUESTED':'Delivery ki nayi date aur slot bataiye.','CUSTOMER_REFUSED':'Parcel lena hai ya return karna hai?','COD_NOT_READY':'Prepaid karna hai ya delivery reschedule karni hai?'}}

def language(event):
    raw=str((event.get('customer') or {}).get('preferred_language') or '').lower()
    return {'en':'English','english':'English','hi':'Hindi','hindi':'Hindi','ta':'Tamil','tamil':'Tamil','hinglish':'Hinglish'}.get(raw,'English')
def opening(event):
    lang=language(event); return lang,OPEN[lang].get(event['reason_code'],OPEN[lang]['CUSTOMER_NOT_REACHABLE'])
def detect(text,old):
    if re.search('[\u0b80-\u0bff]',text): return 'Tamil'
    if re.search('[\u0900-\u097f]',text): return 'Hindi'
    if re.search(r'\b(kal|aaj|haan|nahi|karna|kardo|shaam|subah|chahiye)\b',text.lower()): return 'Hinglish'
    if re.search(r'\b(tomorrow|today|please|yes|return|delivery)\b',text.lower()): return 'English'
    return old
STRINGS={
'English':{'confirm':'Please confirm: {summary}. Reply yes to confirm.','ask':'Please share a valid date (today to 3 days ahead, not Sunday) and morning, afternoon or evening, or tell us if you prefer prepaid or return.','address':'Please provide address as house number and street | landmark | city | six-digit pincode.','invalid':'That pincode is invalid or not serviceable. Please provide a corrected address.','pending':'Your request is pending verification. Our team will review it.','success':'Your request has been recorded successfully.','rejected':'We could not complete the request. Please check the details or contact our team.','stop':'You have been opted out of further messages.','close':'Thank you. We will end this conversation.','policy':'We cannot promise refunds, discounts or free delivery. We can help with delivery arrangements.','reminder':'Would you still like help with your delivery?','prepaid':'Your prepaid request has been recorded. The TMS handles the payment link.'},
'Hinglish':{'confirm':'Confirm karein: {summary}. Haan likhkar confirm karein.','ask':'Aaj se 3 din tak (Sunday nahi) date aur morning, afternoon ya evening slot bataiye, ya prepaid/return batayein.','address':'House number aur street | landmark | city | 6 digit pincode bhejein.','invalid':'Pincode valid ya serviceable nahi hai. Sahi address bhejein.','pending':'Request verification mein hai. Team check karegi.','success':'Aapki request record ho gayi hai.','rejected':'Request complete nahi hui. Details check karein.','stop':'Aage aapko messages nahi bheje jayenge.','close':'Dhanyavaad. Hum chat band kar rahe hain.','policy':'Refund, discount ya free delivery ka promise nahi kar sakte. Delivery mein help kar sakte hain.','reminder':'Kya aapko delivery mein help chahiye?','prepaid':'Prepaid request record ho gayi hai. Payment link TMS se aayega.'},
'Hindi':{'confirm':'कृपया पुष्टि करें: {summary}। हाँ लिखें।','ask':'आज से 3 दिन के भीतर (रविवार छोड़कर) तारीख और सुबह, दोपहर या शाम का समय बताएं, या प्रीपेड/वापसी चुनें।','address':'मकान नंबर और सड़क | लैंडमार्क | शहर | छह अंकों का पिनकोड भेजें।','invalid':'पिनकोड अमान्य है या सेवा उपलब्ध नहीं है। सही पता भेजें।','pending':'आपका अनुरोध सत्यापन में है। हमारी टीम जांच करेगी।','success':'आपका अनुरोध दर्ज हो गया है।','rejected':'अनुरोध पूरा नहीं हुआ। विवरण जांचें।','stop':'अब आपको आगे संदेश नहीं भेजे जाएंगे।','close':'धन्यवाद। हम बातचीत समाप्त कर रहे हैं।','policy':'रिफंड, छूट या मुफ्त डिलीवरी का वादा नहीं कर सकते।','reminder':'क्या आपको डिलीवरी में मदद चाहिए?','prepaid':'प्रीपेड अनुरोध दर्ज है। भुगतान लिंक TMS भेजता है।'},
'Tamil':{'confirm':'உறுதிப்படுத்தவும்: {summary}. ஆம் என்று பதிலளிக்கவும்.','ask':'இன்று முதல் 3 நாட்களுக்குள் (ஞாயிறு தவிர) தேதி மற்றும் காலை, மதியம் அல்லது மாலை நேரத்தை தெரிவிக்கவும்.','address':'வீட்டு எண் மற்றும் தெரு | அடையாளம் | நகரம் | ஆறு இலக்க அஞ்சல் குறியீடு அனுப்பவும்.','invalid':'அஞ்சல் குறியீடு செல்லாது அல்லது சேவை இல்லை. சரியான முகவரியை அனுப்பவும்.','pending':'உங்கள் கோரிக்கை சரிபார்ப்பில் உள்ளது. குழு ஆய்வு செய்யும்.','success':'உங்கள் கோரிக்கை பதிவு செய்யப்பட்டது.','rejected':'கோரிக்கையை நிறைவேற்ற முடியவில்லை. விவரங்களை சரிபார்க்கவும்.','stop':'இனி உங்களுக்கு செய்திகள் அனுப்பப்படாது.','close':'நன்றி. உரையாடலை முடிக்கிறோம்.','policy':'பணத்தைத் திருப்பித் தருவது, தள்ளுபடி அல்லது இலவச டெலிவரிக்கு உறுதி அளிக்க முடியாது.','reminder':'டெலிவரிக்கு உதவி வேண்டுமா?','prepaid':'முன்பண கோரிக்கை பதிவு செய்யப்பட்டது. கட்டண இணைப்பை TMS அனுப்பும்.'}}
def say(lang,key,**kw): return STRINGS[lang][key].format(**kw)
def affirmative(text): return text.strip().lower().rstrip('.!।') in {'yes','confirm','yes confirmed','haan','ha','haan confirm','हाँ','हां','जी हाँ','ஆம்','சரி','ok','okay'}
def proposal(text,reason):
    t=text.lower().strip()
    if re.search(r'\b(prepaid|pay online|upi)\b|प्रीपेड|ऑनलाइन भुगतान|முன்பணம்',t) and not re.search(r"\b(no|not|don.t|never|nahi)\b|नहीं|வேண்டாம்",t): return ('PREPAID',{'mode':'prepaid'},'switch to prepaid')
    if re.search(r'\b(return|rto|not ordered|never ordered|don.t want|nahi chahiye)\b|वापस|नहीं चाहिए|வேண்டாம்|திருப்பி',t) and not re.search(r"(?:don.t|do not|no|not|never)\s+(?:want to\s+)?return|return\s+nahi",t): return ('RTO',{'reason':'customer_confirmed_refusal'},'return shipment')
    if '|' in text:
        parts=[p.strip() for p in text.split('|')]
        if len(parts)==4 and all(parts) and re.search(r'\d',parts[0]) and re.fullmatch(r'[1-9]\d{5}',parts[3]):
            payload=dict(zip(('line1','landmark','city','pincode'),parts)); return ('ADDRESS',payload,' | '.join(parts))
        return None
    d=re.search(r'\b\d{4}-\d{2}-\d{2}\b',t); today=datetime.now(ZoneInfo('Asia/Kolkata')).date()
    day=d.group() if d else (today+timedelta(days=1)).isoformat() if re.search(r'\b(tomorrow|kal)\b|कल|நாளை',t) else today.isoformat() if re.search(r'\b(today|aaj)\b|आज|இன்று',t) else None
    slot=next((s for s,pattern in [('morning',r'morning|subah|सुबह|காலை'),('afternoon',r'afternoon|dopahar|दोपहर|மதியம்'),('evening',r'evening|shaam|शाम|மாலை')] if re.search(pattern,t)),None)
    if day and slot and valid_date(day): return ('REATTEMPT',{'date':day,'slot':slot,'note':'Customer confirmed via chat'},day+' '+slot)
    return None
