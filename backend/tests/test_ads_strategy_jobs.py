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
    assert result['status']=='partial' and result['checked']==2 and len(records(tid))==1,result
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


def test_missing_bid_locations_and_ownership(monkeypatch):
    from test_ads_improvements import config
    create(monkeypatch)
    base='/api/advertising/strategies'
    tid=client.post(base,json={'name':'竞价测试','kind':'bid','country':'FR','config':config()},headers=HEAD).json()['id']
    rows=[{'campaignId':'1','adGroupId':'3','keywordId':str(i),'keywordText':'demo'+str(i),'matchType':'EXACT','state':'ENABLED','bid':.3} for i in range(51)]
    save_entities(PID,'keyword',rows)
    class Fake:
        def list(self,kind,filters):
            if kind=='adgroup':return []
            return [{k:v for k,v in row.items() if k!='bid' or row['keywordId'] not in ('1','50')} for row in rows if row['keywordId'] in filters['keywordIdFilter']['include']]
        def close(self):pass
    monkeypatch.setattr(rules,'Client',lambda pid:Fake())
    body={'profiles':[{'profile_id':PID,'entities':[{'id':r['keywordId'],'kind':'keyword'} for r in rows]}]}
    job=client.post(base+'/'+tid+'/apply-job',headers=HEAD,json=body).json()
    rules.run_next_apply()
    result=client.get(URL).json()['rows'][0]
    assert result['status']=='partial' and result['checked']==51 and len(records(tid))==49
    assert result['bid_details'] and result['failed_count']==2 and 'demo1' not in result['error']
    path=URL+'/'+job['id']+'/missing-bids'
    details=client.get(path).json()['rows']
    assert len(details)==2 and 'demo1 · 精准匹配' in details[0] and 'demo50' in details[1]
    assert all('DemoStoreD' in line and 'FR' in line and '橙色袋' in line and '橙色广告组' in line for line in details)
    with Session.begin() as db:
        j=db.get(rules.Job,job['id'])
        j.payload=body
        j.status='failed'
        db.get(rules.Job,job['id']).error='未取得原始值，请先同步广告'
        local=db.get(rules.AdsEntity,(PID,'keyword','1'))
        local.data={k:v for k,v in local.data.items() if k!='bid'}
    assert client.get(URL).json()['rows'][0]['bid_snapshot']
    assert len(client.get(path).json()['rows'])==1
    with Session.begin() as db:db.get(rules.Job,job['id']).user_id=999
    assert client.get(path).status_code==404


def test_inherited_bid_worker_and_retry(monkeypatch):
    from app import ads_strategy_worker as worker
    from test_ads_improvements import config,AT
    create(monkeypatch)
    base='/api/advertising/strategies'
    tid=client.post(base,json={'name':'默认竞价','kind':'bid','country':'FR','config':config()},headers=HEAD).json()['id']
    rows=[{'campaignId':'1','adGroupId':'3','keywordId':i,'keywordText':'demo'+i,'state':'ENABLED'} for i in ('1','2','3')]
    rows[0]['bid']=.4
    save_entities(PID,'keyword',rows)
    group={'campaignId':'1','adGroupId':'3','state':'ENABLED','defaultBid':.2}
    writes=[]
    class Fake:
        def list(self,kind,filters):
            if kind=='adgroup':return [group]
            return [r for r in rows[:2] if r['keywordId'] in filters['keywordIdFilter']['include']]
        def close(self):pass
        def update_one(self,kind,payload,*args):
            assert kind=='keyword'
            writes.append(payload['bid'])
            rows[1].update(payload)
    for mod in (rules,worker):monkeypatch.setattr(mod,'Client',lambda pid:Fake())
    monkeypatch.setattr(rules,'now',lambda:AT)
    body={'profiles':[{'profile_id':PID,'entities':[{'id':r['keywordId'],'kind':'keyword'} for r in rows]}]}
    job=client.post(base+'/'+tid+'/apply-job',headers=HEAD,json=body).json()
    rules.run_next_apply()
    result=client.get(URL).json()['rows'][0]
    assert result['status']=='partial' and result['failed_count']==1
    with Session() as db:
        bindings=list(db.scalars(rules.select(rules.AdsStrategyBinding).where(rules.AdsStrategyBinding.template_id==tid)))
    assert len(bindings)==2
    inherited=next(b for b in bindings if b.entity_id=='2')
    assert inherited.original=={'value':.2,'bid_inherited':True}
    worker.run_binding(inherited.id,AT)
    worker.run_binding(inherited.id,AT.replace(hour=22))
    assert writes==[.16,.2] and group['defaultBid']==.2
    retry=client.post(URL+'/'+job['id']+'/retry',headers=HEAD,json={}).json()
    assert retry['total']==1

@pytest.mark.parametrize('during_check',[False,True])
def test_rename_preserves_apply_job(monkeypatch,during_check):
    tid,url=create(monkeypatch)
    with Session.begin() as db:
        t=db.get(rules.AdsStrategy,tid)
        t.config={k:v for k,v in t.config.items() if k not in ('countries','budget_step_mode')}
        body={'name':'新标题','country':t.country,'enabled':t.enabled,'kind':t.kind,
              'config':{**t.config,'countries':[t.country],'budget_step_mode':'fixed'}}
        revision=t.revision
    def rename():
        result=client.put(url.removesuffix('/apply-job'),headers=HEAD,json=body)
        assert result.status_code==200,result.text
        assert result.json()['revision']==revision and result.json()['name']=='新标题'
    class Fake:
        def list(self,*args):
            if during_check:rename()
            return [{'campaignId':'1','state':'ENABLED'}]
        def close(self):pass
    monkeypatch.setattr(rules,'Client',lambda pid:Fake())
    assert client.post(url,json={'profiles':[change(PID)]},headers=HEAD).status_code==202
    if not during_check:rename()
    rules.run_next_apply()
    assert client.get(URL).json()['rows'][0]['status']=='succeeded'
    binding=records(tid)[0]
    body['name']='再改名'
    assert client.put(url.removesuffix('/apply-job'),headers=HEAD,json=body).json()['revision']==revision
    assert records(tid)[0].next_at==binding.next_at

def test_rule_change_still_invalidates_job(monkeypatch):
    tid,url=create(monkeypatch)
    job=client.post(url,json={'profiles':[change(PID)]},headers=HEAD).json()
    with Session() as db:
        t=db.get(rules.AdsStrategy,tid)
        body={'name':'同时改名','country':t.country,'kind':t.kind,'config':t.config}
        revision=t.revision
    body['config']['windows'][0]['end']='22:00'
    assert client.put(url.removesuffix('/apply-job'),headers=HEAD,json=body).json()['revision']==revision+1
    rules.run_next_apply()
    assert client.get(URL).json()['rows'][0]['status']=='failed'
    assert client.post(URL+'/'+job['id']+'/retry',headers=HEAD,json={}).status_code==409
    assert not records(tid)
