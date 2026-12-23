"""Tenant/brand-scoped, validated configuration. Defaults reproduce Phase 4.
Configuration is restrictive only: it never grants a new TMS action or bypasses STOP.
"""
from dataclasses import dataclass
from .policy import OPEN,language,say

LANGUAGES=('English','Hindi','Hinglish','Tamil')
ACTIONS=('REATTEMPT','ADDRESS','PREPAID','RTO')
TONES=('neutral','formal','friendly')
LABELS={
'English':('reschedule delivery','correct address','switch to prepaid','return shipment'),
'Hindi':('डिलीवरी का समय बदलें','पता सुधारें','ऑनलाइन भुगतान','पार्सल वापस करें'),
'Hinglish':('delivery reschedule','address correction','online payment','parcel return'),
'Tamil':('டெலிவரியை மாற்றுதல்','முகவரி திருத்தம்','முன்பணம்','பார்சலை திருப்புதல்')}
MENU={'English':'We can help with: {items}. Which would you prefer?','Hindi':'हम इनमें मदद कर सकते हैं: {items}। आप क्या चाहेंगे?','Hinglish':'Hum inmein help kar sakte hain: {items}. Aap kya chahte hain?','Tamil':'இவற்றில் உதவ முடியும்: {items}. எதை விரும்புகிறீர்கள்?'}
HANDOFF={'English':'A support specialist will review your request. No delivery change has been made.','Hindi':'सहायता विशेषज्ञ आपके अनुरोध की समीक्षा करेंगे। डिलीवरी में कोई बदलाव नहीं किया गया है।','Hinglish':'Support specialist aapki request review karenge. Delivery mein koi change nahi hua hai.','Tamil':'உதவி நிபுணர் உங்கள் கோரிக்கையை ஆய்வு செய்வார். டெலிவரியில் எந்த மாற்றமும் செய்யப்படவில்லை.'}
UNSUPPORTED={'English':'This brand supports {languages}. A support specialist will review your message.','Hindi':'इस ब्रांड में {languages} उपलब्ध हैं। सहायता विशेषज्ञ आपका संदेश देखेंगे।','Hinglish':'Is brand mein {languages} supported hain. Support specialist aapka message review karenge.','Tamil':'இந்த பிராண்டில் {languages} ஆதரிக்கப்படுகிறது. உதவி நிபுணர் உங்கள் செய்தியை ஆய்வு செய்வார்.'}
FORMAL={'English':'Thank you for your cooperation.','Hindi':'आपके सहयोग के लिए धन्यवाद।','Hinglish':'Aapke sahyog ke liye dhanyavaad.','Tamil':'உங்கள் ஒத்துழைப்புக்கு நன்றி.'}
FRIENDLY={'English':'Happy to help!','Hindi':'मदद करके खुशी होगी!','Hinglish':'Hum aapki help ke liye hain!','Tamil':'உதவ மகிழ்ச்சி!'}
FRIENDLY_DONE={'English':'We’re here to help.','Hindi':'हम आपकी मदद के लिए हैं।','Hinglish':'Hum aapki help ke liye hain.','Tamil':'உதவ நாங்கள் இருக்கிறோம்.'}
@dataclass(frozen=True)
class BrandPolicy:
    tone:str='neutral'
    languages:tuple=LANGUAGES
    default_language:str='English'
    allowed_actions:tuple=ACTIONS
    revision:int=0
    def allows(self,action):
        return action=='OPT_OUT' or action in self.allowed_actions
    def lang(self,preferred):
        return preferred if preferred in self.languages else self.default_language
    def as_dict(self):
        return {'tone':self.tone,'languages':list(self.languages),'default_language':self.default_language,'allowed_actions':list(self.allowed_actions),'revision':self.revision}
    def menu(self,lang):
        items=', '.join(LABELS[lang][ACTIONS.index(a)] for a in self.allowed_actions)
        return MENU[lang].format(items=items)
    def handoff(self,lang,unsupported=False):
        return UNSUPPORTED[lang].format(languages=', '.join(self.languages)) if unsupported else HANDOFF[lang]
    def style(self,lang,text,opening=False):
        if self.tone=='neutral':return text
        if self.tone=='formal':return text+' '+FORMAL[lang]
        return (FRIENDLY[lang]+' '+text) if opening else (text+' '+FRIENDLY_DONE[lang])
    def opening(self,event):
        lang=self.lang(language(event)); reason=event['reason_code']
        # Do not advertise restricted recovery options in the opening.
        needed={'ADDRESS_ISSUE':('ADDRESS',),'COD_NOT_READY':('PREPAID','REATTEMPT'),'CUSTOMER_REFUSED':('RTO','REATTEMPT')}.get(reason,('REATTEMPT',))
        text=OPEN[lang].get(reason,OPEN[lang]['CUSTOMER_NOT_REACHABLE']) if all(self.allows(a) for a in needed) else self.menu(lang)
        return lang,self.style(lang,text,True)
    def prompt(self,lang,key,**kw):
        if key in ('ask','redirect') and set(self.allowed_actions)!=set(ACTIONS):return self.menu(lang)
        if key=='address' and not self.allows('ADDRESS'):return self.menu(lang)
        return say(lang,key,**kw)
DEFAULT=BrandPolicy()
