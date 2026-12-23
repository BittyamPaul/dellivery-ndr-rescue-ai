"""Browser E2E: default isolated mock TMS; --live creates disposable sandbox fixtures only.

Install playwright and chromium separately. Never print keys, AWBs, tokens or message text.
"""
import argparse,os,secrets,sys,time,threading,uuid,socket
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import httpx,uvicorn
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
from app.config import Settings
from app.main import create_app
from test_backend import MockTMS,KEY
BASE='https://d2fx6o52qv8n2b.cloudfront.net'

def check(r,status=200):
    if r.status_code!=status:raise RuntimeError('HTTP '+str(r.status_code))
    return r.json()

def run(live=False,screenshot=None,brand_policy=False):
    mock=MockTMS()
    class Fixture(MockTMS):
        def event(self,awb='ND-FAKE-1',ndr='event',reason='CUSTOMER_NOT_REACHABLE'):
            return super().event(awb,ndr+'-'+awb,reason)
    mock=Fixture()
    sandbox=None
    if live:
        with httpx.Client(timeout=25) as boot:
            key=check(boot.post(BASE+'/v1/sandbox/tenants',json={'name':'ndr-phase4-browser-'+uuid.uuid4().hex[:10]}),201)['api_key']
        sandbox=httpx.Client(base_url=BASE,headers={'Authorization':'Bearer '+key},timeout=25)
        awbs=[check(sandbox.post('/v1/sandbox/ndr',json={'reason_code':'CUSTOMER_NOT_REACHABLE','language':'English','customer_name':'Synthetic Phase 4 Browser'}),201)['awb'] for _ in range(2)]
    else:key=KEY;awbs=['BROWSER-ONE','BROWSER-TWO']
    with TemporaryDirectory() as folder:
        admin=secrets.token_urlsafe(40)
        cfg=Settings(database_url='sqlite:///'+folder+'/test.db',encryption_key=Fernet.generate_key().decode(),fingerprint_key=secrets.token_hex(32),admin_token=admin,allow_local_limiter=True,eval_enabled=True,redis_url='',llm_provider='none',tms_url=BASE)
        app=create_app(cfg,None if live else httpx.MockTransport(mock))
        sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False))
        thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
        try:
            origin=f'http://127.0.0.1:{port}'
            for _ in range(100):
                if server.started:break
                time.sleep(.1)
            with httpx.Client(base_url=origin,timeout=60) as api:
                ids=[check(api.post('/api/eval/conversations',json={'awb':awb,'tms_api_key':key}))['conversation_id'] for awb in awbs]
                headers={'Authorization':'Bearer '+admin}
                refs={i:check(api.get('/api/admin/conversations/'+i,headers=headers))['shipment_ref'] for i in ids}
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
                    ops=browser.new_page(viewport={'width':1440,'height':1000})
                    errors=[];ops.on('pageerror',lambda error:errors.append(str(error)))
                    ops.goto(origin+'/ops');ops.locator('#token').fill(admin);ops.locator('#login-form button').click()
                    expect(ops.locator('#dashboard')).to_be_visible(timeout=15000)
                    if brand_policy:
                        ops.locator('#brand-config summary').click()
                        expect(ops.locator('#policy-brand option')).not_to_have_count(1,timeout=10000)
                        target=check(api.get('/api/admin/conversations/'+ids[0],headers=headers))
                        options=check(api.get('/api/admin/brand-policies',headers=headers))['items']
                        index=next(i+1 for i,x in enumerate(options) if (x['brand'],x['tenant'])==(target['brand'],target['tenant']))
                        ops.locator('#policy-brand').select_option(str(index))
                        ops.locator('#policy-tone').select_option('formal')
                        for action in ('ADDRESS','PREPAID','RTO'):
                            ops.locator('#policy-actions input[value="'+action+'"]').uncheck()
                        ops.locator('#policy-save').click()
                        expect(ops.locator('#policy-result')).to_contain_text('Saved brand policy')
                        assert check(api.get('/api/admin/conversations/'+ids[0],headers=headers))['brand_policy']['allowed_actions']==['REATTEMPT']
                        print('PASS browser: validated brand tone and allowed-action policy saved',flush=True)
                    ops.get_by_role('button',name=refs[ids[0]],exact=False).click()
                    expect(ops.locator('#detail-title')).to_contain_text(refs[ids[0]])
                    ops.locator('#invite').click();expect(ops.locator('#link')).not_to_have_value('')
                    chat=browser.new_page(viewport={'width':390,'height':844});chat.on('pageerror',lambda err:errors.append(str(err)))
                    chat.goto(ops.locator('#link').input_value())
                    expect(chat.locator('.bubble')).to_have_count(1,timeout=12000)
                    day=datetime.now(ZoneInfo('Asia/Kolkata')).date();day+=timedelta(days=int(day.weekday()==6))
                    chat.locator('#text').fill(day.isoformat()+' evening');chat.locator('#submit').click()
                    expect(chat.locator('#status')).to_have_text('Awaiting Confirmation',timeout=20000)
                    if brand_policy:expect(chat.locator('.bubble').last).to_contain_text('Thank you for your cooperation.')
                    if live:
                        pre=check(sandbox.get('/v1/shipments/'+awbs[0]))
                        assert sum(x.get('event')=='REATTEMPT_SCHEDULED' for x in pre['timeline'])==0
                    else:assert not mock.writes
                    chat.locator('#text').fill('yes');chat.locator('#submit').click()
                    expect(chat.locator('#status')).to_have_text('Resolved',timeout=30000)
                    if live:
                        after=check(sandbox.get('/v1/shipments/'+awbs[0]))
                        assert sum(x.get('event')=='REATTEMPT_SCHEDULED' for x in after['timeline'])==1
                    else:assert len(mock.applied)==1
                    expect(ops.locator('#operations')).to_contain_text('Applied',timeout=12000)
                    expect(ops.locator('#kpis')).to_contain_text('50%',timeout=12000)
                    print('PASS browser: customer opening, dated proposal, explicit confirmation, one TMS write, live ops ledger/KPI',flush=True)
                    if screenshot and not live:
                        ops.locator('#link-box').evaluate("el => { el.hidden=true; el.querySelector('input').value=''; el.querySelector('a').removeAttribute('href') }")
                        ops.screenshot(path=str(Path(screenshot)/'ops.png'),full_page=True)
                        chat.screenshot(path=str(Path(screenshot)/'chat.png'),full_page=True)
                    ops.get_by_role('button',name=refs[ids[1]],exact=False).click()
                    expect(ops.locator('#detail-title')).to_contain_text(refs[ids[1]])
                    ops.locator('#takeover').click();expect(ops.locator('#badge')).to_contain_text('Human')
                    ops.locator('#invite').click();expect(ops.locator('#link')).not_to_have_value('')
                    other=browser.new_page(viewport={'width':390,'height':844});other.goto(ops.locator('#link').input_value())
                    expect(other.locator('#status')).to_contain_text('support specialist')
                    other.locator('#text').fill('Can someone help?');other.locator('#submit').click()
                    expect(other.locator('.bubble.customer')).to_have_count(1)
                    ops.locator('#reply-text').fill('A support specialist is reviewing your request.');ops.locator('#reply-send').click()
                    expect(other.locator('.bubble.human')).to_have_count(1,timeout=12000)
                    ops.locator('#release').click();expect(ops.locator('#badge')).to_contain_text('Agent')
                    other.locator('#text').fill('STOP');other.locator('#submit').click()
                    expect(other.locator('#status')).to_have_text('Opted out',timeout=30000)
                    expect(other.locator('#submit')).to_be_disabled()
                    if live:
                        state=check(sandbox.get('/v1/shipments/'+awbs[1]));assert state['opted_out'] is True
                    else:assert len(mock.applied)==2
                    assert not errors, 'JS page errors'
                    browser.close()
                    print('PASS browser: human takeover, customer turn, human reply, release, STOP and suppression',flush=True)
        finally:
            server.should_exit=True;thread.join(timeout=10);sock.close()
            if sandbox:sandbox.close()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--live',action='store_true');p.add_argument('--screenshots');p.add_argument('--brand-policy',action='store_true');a=p.parse_args()
    try:run(a.live,a.screenshots,a.brand_policy)
    except Exception as e:
        print('FAIL browser E2E:',type(e).__name__,file=sys.stderr);raise
