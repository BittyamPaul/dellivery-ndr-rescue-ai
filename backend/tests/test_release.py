"""Production-facing configuration and narrowly scoped maintenance checks."""
import time,httpx,pytest
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from sqlalchemy import update
from test_backend import MockTMS,setup,start,ADMIN,KEY
from app.config import Settings
from app.main import create_app
from app.store import conversations
TOKEN='m'*40
def configured(tmp_path,m,**kw):
    d=dict(database_url='sqlite:///'+str(tmp_path/'release.db'),encryption_key=Fernet.generate_key().decode(),fingerprint_key='f'*40,admin_token='a'*40,allow_local_limiter=True,eval_enabled=True,maintenance_token=TOKEN)
    return TestClient(create_app(Settings(**(d|kw)),httpx.MockTransport(m)))
def test_livez_without_dependency_probe(tmp_path):
    with setup(tmp_path,MockTMS()) as c:
        assert c.get('/livez').json()=={'status':'alive'}
        # Probe is not an admin/evaluator operation and returns no config.
        assert c.post('/api/maintenance/tick',headers=ADMIN).status_code==404
def test_scoped_maintenance(tmp_path):
    m=MockTMS()
    with configured(tmp_path,m,maintenance_key=KEY) as c:
        cid=start(c);store=c.app.state.service.store
        with store.tx() as db:db.execute(update(conversations).where(conversations.c.id==cid).values(created=time.time()-3600))
        assert c.post('/api/maintenance/tick',headers=ADMIN).status_code==401
        assert c.post('/api/maintenance/tick').status_code==401
        auth={'Authorization':'Bearer '+TOKEN}
        assert c.get('/api/admin/conversations',headers=auth).status_code==401
        r=c.post('/api/maintenance/tick',headers=auth)
        assert r.status_code==200,r.text
        d=r.json();assert d['status']=='ok' and d['reminders']['reminders_created']==1 and d['poll']['pages']==2
        assert KEY not in r.text
        assert c.post('/api/maintenance/tick',headers=auth).json()['reminders']['reminders_created']==0
def test_no_maintenance_poll_without_key(tmp_path):
    m=MockTMS()
    with configured(tmp_path,m) as c:
        assert c.post('/api/maintenance/tick',headers={'Authorization':'Bearer '+TOKEN}).json()['poll'] is None
        assert not m.pages
def test_maintenance_token_must_be_distinct(tmp_path):
    with pytest.raises(ValueError):
        with configured(tmp_path,MockTMS(),maintenance_token='a'*40):pass
