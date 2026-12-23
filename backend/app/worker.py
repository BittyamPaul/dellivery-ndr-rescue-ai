"""Single scheduler process; durable cursor/ledger live in API database."""
import asyncio,os,httpx

async def main():
    base=os.getenv('INTERNAL_API_URL','http://localhost:8000').rstrip('/')
    token=os.environ['ADMIN_TOKEN']; key=os.getenv('TMS_API_KEY','')
    async with httpx.AsyncClient(timeout=180,headers={'Authorization':'Bearer '+token},trust_env=False) as c:
        while True:
            for path,body in [('/api/admin/recover',None),('/api/admin/reminders',None),('/api/admin/poll',{'tms_api_key':key,'max_pages':2})]:
                if path.endswith('/poll') and not key: continue
                try:
                    r=await c.post(base+path,json=body); print(path,r.status_code,flush=True)
                except httpx.HTTPError: print(path,'unavailable',flush=True)
            await asyncio.sleep(15)
if __name__=='__main__': asyncio.run(main())
