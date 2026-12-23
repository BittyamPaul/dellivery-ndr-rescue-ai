"""Explicit sandbox-only probe. Creates a disposable tenant if TMS_API_KEY absent."""
import os,sys,uuid,httpx
base='https://d2fx6o52qv8n2b.cloudfront.net'
def main():
    with httpx.Client(timeout=15,follow_redirects=False) as c:
        key=os.getenv('TMS_API_KEY')
        if not key:
            r=c.post(base+'/v1/sandbox/tenants',json={'name':'ndr-probe-'+uuid.uuid4().hex[:10]}); r.raise_for_status(); d=r.json(); key=d.get('api_key') or d.get('key') or d.get('tms_api_key')
            print('tenant response field names:',sorted(d))
            if not isinstance(key,str): raise ValueError('Unrecognized key field')
        h={'Authorization':'Bearer '+key}; r=c.get(base+'/v1/ndr',params={'status':'open','page':1,'per_page':50},headers=h); r.raise_for_status(); d=r.json(); print('NDR envelope field names:',sorted(d)); rows=next((v for v in d.values() if isinstance(v,list)),[]); print('NDR page count:',len(rows))
        if rows:
            print('NDR record field names:',sorted(rows[0])); from urllib.parse import quote
            r=c.get(base+'/v1/shipments/'+quote(rows[0]['awb'],safe=''),headers=h); r.raise_for_status(); print('Shipment envelope field names:',sorted(r.json()))
if __name__=='__main__':
    try: main()
    except Exception as e: print('Probe failed:',type(e).__name__); sys.exit(1)
