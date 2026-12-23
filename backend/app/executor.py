import time
from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
from .tms import TMSError

def valid_date(value,today=None):
    try: d=date.fromisoformat(value)
    except (ValueError,TypeError): return False
    today=today or datetime.now(ZoneInfo('Asia/Kolkata')).date()
    return today<=d<=today+timedelta(days=3) and d.weekday()!=6

def evidence(snapshot,idem):
    # Only a matching operation key in explicit success evidence is conclusive.
    shipment=snapshot.get('shipment',{})
    entries=snapshot.get('timeline',shipment.get('timeline',[]) if isinstance(shipment,dict) else [])
    return isinstance(entries,list) and any(isinstance(e,dict) and e.get('idempotency_key')==idem and str(e.get('status','')).lower() in ('applied','success','succeeded','completed') for e in entries)

def write_confirmed(result,awb,action,payload):
    """Validate the action against the observed, authenticated TMS write response."""
    if not isinstance(result,dict) or result.get('awb')!=awb or result.get('error') or result.get('success') is False or str(result.get('status','')).lower() in ('failed','error','pending','rejected'):
        return False
    if action=='REATTEMPT':
        attempt=result.get('next_attempt')
        return result.get('status')=='REATTEMPT_SCHEDULED' and isinstance(attempt,dict) and all(attempt.get(k)==payload.get(k) for k in ('date','slot'))
    if action=='ADDRESS':
        address=result.get('address')
        return isinstance(address,dict) and all(address.get(k)==payload.get(k) for k in ('line1','landmark','city','pincode'))
    if action=='PREPAID':
        return result.get('payment_mode')=='PREPAID_PENDING' and isinstance(result.get('payment_link'),str) and bool(result['payment_link'])
    if action=='RTO':
        return result.get('status')=='RTO_CONFIRMED'
    if action=='OPT_OUT':
        return result.get('opted_out') is True
    return False

class Executor:
    def __init__(self,store,tms,replay_window,today_fn=None): self.store=store; self.tms=tms; self.replay_window=replay_window; self.today_fn=today_fn
    async def run(self,op):
        o=self.store.claim(op)
        if not o: return 'PENDING'
        key=self.store.key(o['tenant']); awb=o['event']['awb']; payload=self.store.vault.open(o['payload_enc']); recovering=o['prior_status']!='QUEUED'
        async def reconcile():
            try:
                snapshot=await self.tms.shipment(key,awb)
                self.store.sync_snapshot(o['conversation'],snapshot)
                return evidence(snapshot,o['idem'])
            except TMSError: return False
        def finish(status,error=None):
            return status if self.store.finish(o,status,error) else 'PENDING'
        if recovering:
            if await reconcile(): return finish('APPLIED')
            if not o['replay_allowed']: return finish('NEEDS_REVIEW','AUTONOMY_REVOKED')
            if not self.replay_window or time.time()-o['first_dispatch']>self.replay_window: return finish('NEEDS_REVIEW','REPLAY_WINDOW_UNVERIFIED_OR_EXPIRED')
        if o['action']=='REATTEMPT' and not valid_date(payload.get('date'),self.today_fn() if self.today_fn else None):
            return finish('NEEDS_REVIEW' if recovering else 'REJECTED','DATE_INVALID')
        if o['action']=='ADDRESS' and not recovering:
            try:
                if not await self.tms.serviceable(key,payload['pincode']): return finish('REJECTED','PINCODE_UNSERVICEABLE')
            except TMSError as e: return finish('REJECTED',e.code)
        try:
            result=await self.tms.write(key,awb,o['action'],payload,o['idem'])
            # A 2xx alone is not sufficient: verify the actual action and AWB.
            if not write_confirmed(result,awb,o['action'],payload):
                raise TMSError('AMBIGUOUS_WRITE_BODY',True)
            return finish('APPLIED')
        except TMSError as e:
            if e.unknown or recovering:
                if await reconcile(): return finish('APPLIED')
                return finish('UNKNOWN',e.code)
            # No dispatch (rate/limiter) or explicit rejection; never report success.
            return finish('REJECTED',e.code)
