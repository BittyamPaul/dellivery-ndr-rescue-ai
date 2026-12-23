"""Explicit provider smoke test: one synthetic classification; API usage can incur charges."""
import asyncio,sys
from pathlib import Path
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.config import Settings
from app.llm import LLM

async def main():
    cfg=Settings()
    if cfg.llm_provider=='none' or not cfg.llm_model:
        print('Set LLM_PROVIDER, LLM_MODEL and private provider API key in your environment.');return 2
    key=cfg.openai_key if cfg.llm_provider=='openai' else cfg.gemini_key
    if not key:print('Missing API key.');return 2
    async with httpx.AsyncClient(timeout=cfg.llm_timeout,follow_redirects=False) as client:
        llm=LLM(cfg.llm_provider,cfg.llm_model,key,client,cfg.llm_timeout)
        response=await llm.infer({'reason':'COD_NOT_READY','language':'Hinglish','state':'COLLECTING','signals':['payment','request'],'date_offset':None,'slot':None,'local_intent':'CLARIFY'})
        print('Provider:',response.provider,'status:',response.result,'input tokens:',response.input_tokens,'output tokens:',response.output_tokens,'ms:',response.elapsed_ms)
        if not response.advice:return 1
        print('Structured intent:',response.advice.intent)
        return 0 if response.advice.intent=='PREPAID' else 1
if __name__=='__main__':sys.exit(asyncio.run(main()))
