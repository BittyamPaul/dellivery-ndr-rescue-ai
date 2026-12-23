from pathlib import Path
import secrets,base64,os
root=Path(__file__).resolve().parents[1]; target=root/'.env'
values={'DATA_ENCRYPTION_KEY':base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),'FINGERPRINT_KEY':secrets.token_hex(32),'ADMIN_TOKEN':secrets.token_hex(32),'POSTGRES_PASSWORD':secrets.token_hex(24),'MAINTENANCE_TOKEN':secrets.token_hex(32)}
s=(root/'.env.example').read_text()
for k,v in values.items(): s=s.replace(k+'=\n',k+'='+v+'\n')
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f: f.write(s)
print('Created private .env; do not commit it.')
