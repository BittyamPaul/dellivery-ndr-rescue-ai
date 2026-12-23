import hashlib, hmac, json, re
from cryptography.fernet import Fernet

class Vault:
    def __init__(self, key, fingerprint_key):
        self.fernet=Fernet(key.encode()); self.secret=fingerprint_key.encode()
    def seal(self,value):
        return self.fernet.encrypt(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).decode()
    def open(self,value):
        return json.loads(self.fernet.decrypt(value.encode()))
    def fingerprint(self,*values):
        return hmac.new(self.secret,json.dumps(values,ensure_ascii=False,separators=(',',':')).encode(),hashlib.sha256).hexdigest()

def contact_fingerprint(vault,tenant,phone):
    digits=re.sub(r'\D','',str(phone or ''))
    if len(digits)==12 and digits.startswith('91'): digits=digits[2:]
    if len(digits)==11 and digits.startswith('0'): digits=digits[1:]
    return vault.fingerprint(tenant,'contact',digits) if len(digits)==10 else None

# Free text is private by default. No raw customer text is written to logs or LLMs.
def redacted_message(sender):
    return '[private customer message]' if sender=='customer' else '[private conversation message]'
