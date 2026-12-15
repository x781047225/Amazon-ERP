import pytest
from app import ads_strategies as rules
from app.models import User
from app.db import Session
from app.advertising import save_entities
from test_ads_strategy_batch import setup,records,client,HEAD,PID,OTHER,change

URL='/api/advertising/strategy-apply-jobs'


def create(monkeypatch):
    tid,_=setup(monkeypatch)
    with Session.begin() as db:
        db.add(User(id=0,username='test-admin',is_admin=1,password_hash='dummy',default_store='DemoStoreA'))
    return tid,'/api/advertising/strategies/'+tid+'/apply-job'



@pytest.mark.parametrize('size',[466,956,3000])
def test_batch_progress(monkeypatch,size):
    tid,url=create(monkeypatch)
    rows=[{'campaignId':str(i),'name':'test','state':'ENABLED'} for i in range(100,100+size)]
    save_entities(PID,'campaign',rows)
    body={'profiles':[{'profile_id':PID,'entities':[{'id':r['campaignId'],'kind':'campaign'} for r in rows]}]}
    checks=[]
    class Fake:
        def list(self,kind,filters):
            with Session() as db:checks.append(db.get(rules.Job,job['id']).checked)
            return [{'campaignId':i,'state':'ENABLED'} for i in filters['campaignIdFilter']['include']]
        def close(self):pass
    monkeypatch.setattr(rules,'Client',lambda pid:Fake())
    job=client.post(url,json=body,headers=HEAD).json()
    assert job['status']=='queued' and not records(tid)
    assert client.post(url,json=body,headers=HEAD).json()['id']==job['id']
    rules.run_next_apply()
    result=client.get(URL).json()['rows'][0]
    assert result['status']=='succeeded',result
    assert checks==list(range(0,size,50))
    assert len(records(tid))==result['checked']==size


def test_failure_and_retry(monkeypatch):
    tid,url=create(monkeypatch)
    class Fake:
        def __init__(self,pid):self.pid=pid
        def list(self,*args):return [] if self.pid==OTHER else [{'campaignId':'1','state':'ENABLED'}]
        def close(self):pass
    monkeypatch.setattr(rules,'Client',Fake)
    job=client.post(url,json={'profiles':[change(PID),change(OTHER)]},headers=HEAD).json()
    rules.run_next_apply()
    result=client.get(URL).json()['rows'][0]
    assert result['status']=='failed' and result['checked']==1 and not records(tid),result
    monkeypatch.setattr(rules,'Client',lambda pid:Fake(PID))
    assert client.post(URL+'/'+job['id']+'/retry',headers=HEAD,json={}).status_code==202
    rules.run_next_apply()
    assert len(records(tid))==2


def test_revoked_user(monkeypatch):
    tid,url=create(monkeypatch)
    assert client.post(url,json={'profiles':[change(PID)]},headers=HEAD).status_code==202
    with Session.begin() as db:db.get(User,0).active=0
    rules.run_next_apply()
    assert '权限' in client.get(URL).json()['rows'][0]['error']
    assert not records(tid)


def test_timeout_and_clear(monkeypatch):
    tid,url=create(monkeypatch)
    job=client.post(url,json={'profiles':[change(PID)]},headers=HEAD).json()
    ids={'ids':[job['id']]}
    assert client.post(URL+'/clear',json=ids,headers=HEAD).status_code==200
    with Session.begin() as db:
        j=db.get(rules.Job,job['id'])
        j.status='running'
        j.updated_at=rules.now()-rules.timedelta(minutes=16)
    rules.run_next_apply()
    assert client.get(URL).json()['rows'][0]['status']=='failed'
    assert not records(tid)
    assert client.post(URL+'/clear',json=ids,headers=HEAD).status_code==200
    assert client.get(URL).json()['rows']==[]


def test_apply_migration():
    from importlib import import_module
    from alembic.operations import Operations
    from alembic.migration import MigrationContext
    from app.db import engine
    migration=import_module('migrations.versions.0080_strategy_apply')
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
            migration.upgrade()
    assert client.get(URL).json()['rows']==[]


def test_combined_limit():
    entities=[{'id':str(i),'kind':'target'} for i in range(3000)]
    batch={'profiles':[{'profile_id':PID,'entities':entities[:1500]},
                       {'profile_id':OTHER,'remove_binding_ids':[str(i) for i in range(1500)]}]}
    rules.BatchApply.model_validate(batch)
    batch['profiles'][0]['entities'].append(entities[-1])
    with pytest.raises(ValueError,match='3000'):
        rules.BatchApply.model_validate(batch)
    with pytest.raises(ValueError,match='3000'):
        rules.Apply(profile_id=PID,entities=entities,remove_binding_ids=['old'])
