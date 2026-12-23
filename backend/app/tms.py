import asyncio, random, time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote
import httpx

class TMSError(Exception):
    def __init__(self,code,unknown=False): self.code=code; self.unknown=unknown; super().__init__(code)

ACTIONS={'REATTEMPT':'reattempt','ADDRESS':'address','PREPAID':'payment-mode','RTO':'rto','OPT_OUT':'opt-out'}

def retry_after(value):
    try: return max(0,float(value))
    except (ValueError,TypeError):
        try: return max(0,(parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds())
        except (ValueError,TypeError,OverflowError): return 2

class TMS:
    def __init__(self,client,limiter,vault,base_url,attempts=4,deadline=35):
        self.http=client; self.limiter=limiter; self.vault=vault; self.base=base_url.rstrip('/'); self.attempts=attempts; self.deadline=deadline
    async def request(self,key,method,path,*,params=None,body=None,idempotency=None,attempts=None):
        write=method=='POST'; fingerprint=self.vault.fingerprint('rate',key)
        if write and not idempotency: raise ValueError('Missing idempotency key')
        headers={'Authorization':'Bearer '+key}
        if idempotency: headers['Idempotency-Key']=idempotency
        end=time.monotonic()+self.deadline; uncertain=False
        for i in range(attempts or self.attempts):
            try:
                await asyncio.wait_for(self.limiter.acquire(fingerprint),max(.001,end-time.monotonic()))
            except asyncio.TimeoutError: raise TMSError('RATE_DEADLINE',uncertain) from None
            except Exception: raise TMSError('LIMITER_UNAVAILABLE',uncertain) from None
            try:
                response=await asyncio.wait_for(self.http.request(method,self.base+path,headers=headers,params=params,json=body),max(.001,end-time.monotonic()))
            except (httpx.TransportError,asyncio.TimeoutError):
                uncertain=uncertain or write; code='TRANSPORT'; delay=random.uniform(0,min(8,.5*2**i))
            else:
                status=response.status_code
                if 200<=status<300:
                    try: data=response.json()
                    except ValueError: raise TMSError('INVALID_JSON',write) from None
                    if not isinstance(data,(dict,list)): raise TMSError('INVALID_RESPONSE',write)
                    return data
                if status==429:
                    delay=retry_after(response.headers.get('Retry-After')); code='HTTP_429'
                    try: await self.limiter.cooldown(fingerprint,delay)
                    except Exception: raise TMSError('LIMITER_UNAVAILABLE',uncertain) from None
                elif status>=500:
                    uncertain=uncertain or write; code='HTTP_5XX'; delay=random.uniform(0,min(8,.5*2**i))
                else: raise TMSError('HTTP_'+str(status),uncertain or (write and status==409))
            if (write and code!='HTTP_429') or i+1 >= (attempts or self.attempts) or time.monotonic()+delay>=end: raise TMSError(code,uncertain)
            await asyncio.sleep(delay)
        raise TMSError('RETRY_EXHAUSTED',uncertain)
    async def ndr_page(self,key,page=1,awb=None,status='open'):
        params={'status':status,'page':page,'per_page':50}
        if awb: params['awb']=awb
        data=await self.request(key,'GET','/v1/ndr',params=params)
        # Live sandbox uses the data array; retain aliases for compatible mock versions.
        if not isinstance(data,dict) or 'next_page' not in data: raise TMSError('NDR_SCHEMA')
        rows=next((data[k] for k in ('events','ndr_events','items','data','results','ndrs') if isinstance(data.get(k),list)),None)
        if rows is None or any(not isinstance(r,dict) or not r.get('ndr_id') or not r.get('awb') or not r.get('reason_code') for r in rows): raise TMSError('NDR_SCHEMA')
        nxt=data['next_page']
        if nxt is not None and (not isinstance(nxt,int) or isinstance(nxt,bool) or nxt<=page): raise TMSError('PAGINATION_SCHEMA')
        return rows,nxt
    async def pages(self,key,awb=None,status='open',start=1):
        page=start; seen=set()
        while page is not None:
            if page in seen: raise TMSError('PAGINATION_LOOP')
            seen.add(page); rows,nxt=await self.ndr_page(key,page,awb,status); yield rows,nxt; page=nxt
    async def shipment(self,key,awb):
        data=await self.request(key,'GET','/v1/shipments/'+quote(awb,safe=''))
        if not isinstance(data,dict): raise TMSError('SHIPMENT_SCHEMA')
        shipment=data.get('shipment',data)
        if not isinstance(shipment,dict) or shipment.get('awb')!=awb: raise TMSError('SHIPMENT_SCHEMA')
        return data
    async def serviceable(self,key,pincode):
        data=await self.request(key,'GET','/v1/pincodes/'+quote(pincode,safe=''))
        if not isinstance(data,dict) or not isinstance(data.get('serviceable'),bool): raise TMSError('PINCODE_SCHEMA')
        return data['serviceable']
    async def write(self,key,awb,action,payload,idem):
        # Retry explicit throttling only. Ambiguous writes are recovered by the ledger.
        return await self.request(key,'POST','/v1/shipments/'+quote(awb,safe='')+'/'+ACTIONS[action],body=payload,idempotency=idem,attempts=2)
