"""Start one local API worker, using the generated private .env."""
import os,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for line in (root/'.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        k,v=line.split('=',1); os.environ.setdefault(k,v)
os.environ.setdefault('DATABASE_URL','sqlite:///'+str(root/'dellivery.db'))
os.environ.setdefault('ALLOW_LOCAL_LIMITER','true')
sys.path.insert(0,str(root/'backend'))
import uvicorn
uvicorn.run('app.main:app',host='127.0.0.1',port=8000,access_log=False,workers=1)
