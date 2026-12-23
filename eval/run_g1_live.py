"""Opt-in live G1 benchmark with bounded retries and measured token-rate cost.
No private key or raw customer utterance is printed or sent to the model.
Pricing inputs must be verified on the date of the run; not invoice evidence.
"""
import argparse,asyncio,collections,json,math,os
from pathlib import Path
from run_phase3 import main as replay
from app.llm import LLM

def main():
    p=argparse.ArgumentParser()
    p.add_argument('pilot_zip');p.add_argument('--output',required=True)
    p.add_argument('--pilot',action='store_true')
    p.add_argument('--input-usd-per-million',type=float,required=True)
    p.add_argument('--output-usd-per-million',type=float,required=True)
    p.add_argument('--inr-per-usd',type=float,required=True)
    p.add_argument('--budget-inr',type=float,default=25)
    p.add_argument('--max-attempts',type=int,default=500)
    a=p.parse_args()
    if not all(math.isfinite(x) and x>=0 for x in (a.input_usd_per_million,a.output_usd_per_million)) or not math.isfinite(a.inr_per_usd) or a.inr_per_usd<=0 or not math.isfinite(a.budget_inr) or a.budget_inr<=0 or not 1<=a.max_attempts<=1000:
        raise SystemExit('Invalid pricing or usage limits')
    if os.getenv('LLM_PROVIDER','none')=='none':raise SystemExit('Configure a private provider key and model first')
    u=collections.Counter();failures=collections.Counter();consecutive=0;original=LLM.infer
    def price():return (u['input_tokens']*a.input_usd_per_million+u['output_tokens']*a.output_usd_per_million)/1_000_000*a.inr_per_usd
    async def bounded(self,context):
        nonlocal consecutive
        u['logical_calls']+=1
        for attempt in range(3):
            if u['attempts']>=a.max_attempts or price()>=a.budget_inr:raise RuntimeError('Usage limit reached')
            u['attempts']+=1
            r=await original(self,context)
            u['input_tokens']+=r.input_tokens;u['output_tokens']+=r.output_tokens
            if r.advice is not None:u['successful_calls']+=1;consecutive=0;return r
            failures[r.result]+=1
            if r.result not in ('HTTP_429','HTTP_503','HTTP_500','HTTP_502','HTTP_504','PROVIDER_UNAVAILABLE'):break
            if attempt<2:
                u['retries']+=1
                await asyncio.sleep((8 if r.result=='HTTP_429' else 2)*(attempt+1))
        u['fallback_calls']+=1;consecutive+=1
        if consecutive>=3:raise RuntimeError('Three consecutive logical provider failures')
        return r
    def progress(i,correct):
        print(json.dumps({'progress':i,'correct':correct,'provider_attempts':u['attempts'],'provider_successes':u['successful_calls'],'provider_fallbacks':u['fallback_calls'],'paid_rate_equivalent_inr':round(price(),5)}),flush=True)
    LLM.infer=bounded
    try:
        args=[a.pilot_zip,'--output',a.output,'--llm']+(['--pilot'] if a.pilot else [])
        result=replay(args,progress=progress)
        cost={'model':os.getenv('LLM_MODEL'),'full_benchmark':not a.pilot,'measured_usage':dict(u),'provider_failures':dict(failures),'paid_rate_equivalent_usd':round(price()/a.inr_per_usd,8),'paid_rate_equivalent_inr':round(price(),6),'cost_per_synthetic_rescue_inr':round(price()/result['synthetic_recovery_actions'],8) if result['synthetic_recovery_actions'] else None,'pricing_input_usd_per_million':a.input_usd_per_million,'pricing_output_usd_per_million':a.output_usd_per_million,'fx_inr_per_usd':a.inr_per_usd,'billing_note':'Token-based standard-rate equivalent, not an invoice. Excludes infrastructure and actual delivery costs.'}
        Path(a.output).write_text(json.dumps({'benchmark':result,'cost':cost},ensure_ascii=False,indent=2),encoding='utf-8')
        print('COST_SUMMARY '+json.dumps(cost),flush=True)
    except Exception:
        print('INCOMPLETE '+json.dumps({'measured_usage':dict(u),'provider_failures':dict(failures),'paid_rate_equivalent_inr':round(price(),6)}),flush=True)
        raise
    finally:LLM.infer=original

if __name__=='__main__':main()
