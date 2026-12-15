"""Cross-profile drafts commit together; tests never call Amazon."""
import pytest
from sqlalchemy import select
from app import ads_strategies as rules,auth
from app.advertising import save_profile,save_entities
from app.ads_strategy_models import AdsStrategyBinding
from app.db import Session
from test_advertising import seed,PID,client
from test_ads_workspace import HEAD
from test_ads_improvements import config

OTHER='222'
def setup(monkeypatch):
    seed()
    save_profile({'profileId':OTHER,'countryCode':'FR','currencyCode':'EUR','timezone':'Europe/Paris'},'DemoStoreA')
    save_entities(OTHER,'campaign',[{'campaignId':'1','name':'同ID另一店铺','state':'ENABLED'}])
    monkeypatch.setattr(rules,'Client',lambda p:type('Fake',(),{'pid':p,'close':lambda self:None})())
    monkeypatch.setattr(rules,'remote_one',lambda *a:{'state':'ENABLED'})
    tid=client.post('/api/advertising/strategies',json={'name':'跨店铺','country':'FR','kind':'state','config':config()},headers=HEAD).json()['id']
    return tid,'/api/advertising/strategies/'+tid+'/apply-batch'
def change(pid):return {'profile_id':pid,'entities':[{'kind':'campaign','id':'1'}]}
def records(tid):
    with Session() as db:return list(db.scalars(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==tid)))

def test_batch_cross_store_identity_reopen_exclusion_and_removal(monkeypatch):
    tid,url=setup(monkeypatch)
    for pid,amount in [(PID,5),(OTHER,None)]:
        opts=client.get('/api/advertising/strategy-options',params={'profile_id':pid,'template_id':tid}).json()['rows']
        assert next(r for r in opts if r['id']=='1')['daily_budget']==amount
    r=client.post(url,json={'profiles':[change(PID),change(OTHER)]},headers=HEAD)
    assert r.status_code==200,r.text
    assert r.json()=={'applied':2,'removed':0}
    rows=client.get('/api/advertising/strategies').json()['bindings']
    assert {r['profile_id']:r['daily_budget'] for r in rows}=={PID:5,OTHER:None}
    assert {(r['profile_id'],r['entity_id']) for r in rows}=={(PID,'1'),(OTHER,'1')}
    for pid in (PID,OTHER):
        opts=client.get('/api/advertising/strategy-options',params={'profile_id':pid,'template_id':tid}).json()['rows']
        assert not any(r['id']=='1' for r in opts)
    monkeypatch.setattr(rules,'Client',lambda *_:pytest.fail('removal must not call Amazon'))
    body={'profiles':[{'profile_id':r['profile_id'],'remove_binding_ids':[r['id']]} for r in rows]}
    assert client.post(url,json=body,headers=HEAD).json()=={'applied':0,'removed':2}
    assert all(not r.active for r in records(tid))

def test_batch_remote_failure_saves_nothing(monkeypatch):
    tid,url=setup(monkeypatch)
    monkeypatch.setattr(rules,'remote_one',lambda c,*a:None if c.pid==OTHER else {'state':'ENABLED'})
    assert client.post(url,json={'profiles':[change(PID),change(OTHER)]},headers=HEAD).status_code==409
    assert records(tid)==[]

def test_batch_transaction_conflict_rolls_back_other_profile(monkeypatch):
    tid,url=setup(monkeypatch)
    other=client.post('/api/advertising/strategies',json={'name':'冲突','country':'FR','kind':'state','config':config()},headers=HEAD).json()['id']
    assert client.post('/api/advertising/strategies/'+other+'/apply',json=change(OTHER),headers=HEAD).status_code==200
    assert client.post(url,json={'profiles':[change(PID),change(OTHER)]},headers=HEAD).status_code==409
    assert records(tid)==[]

@pytest.mark.parametrize('failure',['missing','duplicate','country','permission'])
def test_batch_checks_all_accounts_before_remote(monkeypatch,failure):
    tid,url=setup(monkeypatch)
    second=change(OTHER)
    if failure=='missing':second['profile_id']='missing'
    if failure=='duplicate':second=change(PID)
    if failure=='country':save_profile({'profileId':OTHER,'countryCode':'UK','currencyCode':'GBP','timezone':'Europe/London'},'DemoStoreA')
    if failure=='permission':monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':0,'username':'test-admin','is_admin':True,'stores':['DemoStoreD'],'default_store':'DemoStoreD','current_store':'DemoStoreD'})
    monkeypatch.setattr(rules,'Client',lambda *_:pytest.fail('invalid batch must not call Amazon'))
    response=client.post(url,json={'profiles':[change(PID),second]},headers=HEAD)
    assert response.status_code=={'missing':404,'duplicate':422,'country':422,'permission':404}[failure],response.text
    assert records(tid)==[]


def test_multi_country_sites_and_local_clock(monkeypatch):
    from datetime import datetime,timezone
    from types import SimpleNamespace
    from app.ads_strategy_worker import desired
    tid,url=setup(monkeypatch)
    save_profile({'profileId':OTHER,'countryCode':'GB','currencyCode':'GBP','timezone':'Europe/London'},'DemoStoreA')
    body={'name':'多站点','country':'FR','kind':'state','config':config(countries=['FR','GB','UK'])}
    path='/api/advertising/strategies/'+tid
    res=client.put(path,json=body,headers=HEAD)
    assert res.status_code==200,res.text
    assert res.json()['config']['countries']==['FR','UK']
    assert client.post(url,json={'profiles':[change(PID),change(OTHER)]},headers=HEAD).status_code==200
    assert client.put(path,json={**body,'config':config()},headers=HEAD).status_code==409
    t=SimpleNamespace(kind='budget',config=body['config'],enabled=True,deleted=False)
    b=SimpleNamespace(field='dailyBudget',original={'value':10},active=True)
    for month,hour in ((1,7),(7,6)):
        at=datetime(2026,month,12,hour,30,tzinfo=timezone.utc)
        assert desired(t,b,SimpleNamespace(timezone='Europe/London'),at)==(10,False)
        assert desired(t,b,SimpleNamespace(timezone='Europe/Paris'),at)==(8,False)


def test_current_bid_tracks_synced_object_and_group(monkeypatch):
    setup(monkeypatch)
    monkeypatch.setattr(rules,'remote_one',lambda *a:{'state':'ENABLED','bid':.7})
    for pid,amount in [(PID,.7),(OTHER,2)]:
        save_entities(pid,'keyword',[{'campaignId':'1','adGroupId':'3','keywordId':'9','state':'ENABLED','keywordText':'demo','bid':amount}])
    path='/api/advertising/strategies'
    tid=client.post(path,json={'name':'显示竞价','country':'FR','kind':'bid','config':config()},headers=HEAD).json()['id']
    result=client.post(path+'/'+tid+'/apply',json={'profile_id':PID,'entities':[{'kind':'keyword','id':'9'}]},headers=HEAD)
    assert result.status_code==200
    for fields,expected,inherited in [({'bid':.8},.8,False),({},.2,True)]:
        save_entities(PID,'keyword',[{'campaignId':'1','adGroupId':'3','keywordId':'9','state':'ENABLED','keywordText':'demo',**fields}])
        row=client.get(path).json()['bindings'][0]
        assert row['current_bid']==expected and row['bid_inherited']==inherited


def test_target_labels_for_options_existing_bindings_and_logs(monkeypatch):
    setup(monkeypatch)
    path='/api/advertising/strategies'
    tid=client.post(path,json={'name':'投放展示','country':'FR','kind':'bid','config':config()},headers=HEAD).json()['id']
    types=['QUERY_HIGH_REL_MATCHES','QUERY_BROAD_REL_MATCHES','ASIN_SUBSTITUTE_RELATED','ASIN_ACCESSORY_RELATED']
    save_entities(PID,'target',[{'targetId':str(i),'campaignId':'1','adGroupId':'3','state':'ENABLED',
        'expressionType':'AUTO','expression':[{'type':key}],'bid':.25} for i,key in enumerate(types,10)])
    opts=client.get('/api/advertising/strategy-options',params={'profile_id':PID,'template_id':tid}).json()['rows']
    assert {r['id']:r['name'] for r in opts if r['kind']=='target'}=={'10':'紧密匹配','11':'宽泛匹配','12':'同类商品','13':'关联商品'}
    monkeypatch.setattr(rules,'remote_one',lambda *a:{'state':'ENABLED','bid':.25})
    body={'profile_id':PID,'entities':[{'kind':'target','id':'10'}]}
    assert client.post(path+'/'+tid+'/apply',json=body,headers=HEAD).status_code==200
    binding=records(tid)[0]
    assert binding.name=='紧密匹配'
    with Session.begin() as db:
        db.get(AdsStrategyBinding,binding.id).name='10'
        db.add(rules.AdsChange(id='event',profile_id=PID,kind='target',entity_id='10',actor='test',
            status='succeeded',before={'_strategy':tid,'_name':'10'},changes={'bid':.2}))
    row=client.get(path).json()['bindings'][0]
    assert (row['entity_id'],row['name'],row['current_bid'])==('10','紧密匹配',.25)
    assert client.get(path+'/'+tid+'/logs').json()['rows'][0]['name']=='紧密匹配'
    assert rules.strategy_name('target','10','10',None)=='投放详情待同步'
    assert rules.strategy_name('target','10','10',{'expression':[{'type':'ASIN_SAME_AS','value':'B0TEST0001'}]})=='B0TEST0001'
    assert rules.strategy_name('keyword','11','demo',{'keywordText':'demo','matchType':'EXACT'})=='demo · 精准匹配'
