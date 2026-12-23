"""Exercise real browser operations UI + simulated signed Twilio callbacks.
--live-tms uses an isolated sandbox TMS tenant, NEVER a real telephone call.
"""
import argparse,os,socket,sys,threading,time,uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import httpx,uvicorn
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
from app.main import create_app
from test_voice import config,VoiceMock,signed,NUMBER,ADMIN
from test_backend import MockTMS,KEY,AWB
BASE='https://d2fx6o52qv8n2b.cloudfront.net'
def check(r,status=200):
    if r.status_code!=status:raise RuntimeError('HTTP '+str(r.status_code))
    return r.json()
def run(live=False):
    mock=MockTMS();vm=VoiceMock();sandbox=None
    if live:
        with httpx.Client(timeout=25) as boot:
            key=check(boot.post(BASE+'/v1/sandbox/tenants',json={'name':'ndr-voice-'+uuid.uuid4().hex[:10]}),201)['api_key']
        sandbox=httpx.Client(base_url=BASE,headers={'Authorization':'Bearer '+key},timeout=25)
        awb=check(sandbox.post('/v1/sandbox/ndr',json={'reason_code':'CUSTOMER_NOT_REACHABLE','language':'English','customer_name':'Synthetic Voice Browser'}),201)['awb']
    else:key=KEY;awb=AWB
    with TemporaryDirectory() as folder:
        cfg=config(Path(folder),tms_url=BASE,llm_provider='none')
        app=create_app(cfg,None if live else httpx.MockTransport(mock),voice_transport=httpx.MockTransport(vm))
        sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False))
        thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.1)
            origin=f'http://127.0.0.1:{port}'
            with httpx.Client(base_url=origin,timeout=60) as api:
                cid=check(api.post('/api/eval/conversations',json={'awb':awb,'tms_api_key':key}))['conversation_id']
                info=check(api.get('/api/admin/conversations/'+cid,headers=ADMIN))
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
                    page=browser.new_page(viewport={'width':1440,'height':1000})
                    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(origin+'/ops');page.locator('#token').fill('a'*40);page.locator('#login-form button').click()
                    expect(page.locator('#dashboard')).to_be_visible(timeout=12000)
                    page.get_by_role('button',name=info['shipment_ref'],exact=False).click()
                    page.locator('#voice-panel summary').click()
                    expect(page.locator('#voice-start')).to_be_enabled()
                    page.locator('#voice-to').fill(NUMBER);page.locator('#voice-consent').check()
                    page.locator('#voice-start').click();expect(page.locator('#voice-result')).to_contain_text('Queued',timeout=10000)
                    assert len(vm.requests)==1
                    id=check(api.get('/api/admin/voice/calls/'+cid,headers=ADMIN))['call']['id']
                    assert signed(api,id,'start').status_code==200
                    assert signed(api,id,'turn/0',{'Digits':'1'}).status_code==200
                    day=datetime.now(ZoneInfo('Asia/Kolkata')).date();day+=timedelta(days=int(day.weekday()==6))
                    r=signed(api,id,'turn/1',{'SpeechResult':day.isoformat()+' evening'})
                    assert r.status_code==200 and 'Press 1' in r.text
                    if live:assert not any(x.get('event')=='REATTEMPT_SCHEDULED' for x in check(sandbox.get('/v1/shipments/'+awb))['timeline'])
                    else:assert not mock.writes
                    assert signed(api,id,'turn/2',{'Digits':'1'}).status_code==200
                    if live:assert sum(x.get('event')=='REATTEMPT_SCHEDULED' for x in check(sandbox.get('/v1/shipments/'+awb))['timeline'])==1
                    else:assert len(mock.applied)==1
                    assert signed(api,id,'status',{'CallStatus':'completed'}).status_code==204
                    expect(page.locator('#operations')).to_contain_text('Applied',timeout=12000)
                    expect(page.locator('#voice-status')).to_contain_text('Completed',timeout=12000)
                    assert not errors;browser.close()
                print('PASS: operator browser -> simulated Twilio dispatch -> signed pickup/consent/speech -> DTMF confirmation -> exactly one '+('live' if live else 'mock')+' TMS write -> dashboard status and action ledger',flush=True)
        finally:
            server.should_exit=True;thread.join(timeout=10);sock.close()
            if sandbox:sandbox.close()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--live-tms',action='store_true');a=p.parse_args();run(a.live_tms)
