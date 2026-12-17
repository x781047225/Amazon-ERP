from datetime import datetime,date,timedelta,timezone
from types import SimpleNamespace
from copy import deepcopy
import pytest
from sqlalchemy import select
from app.db import Session
from app.models import AdsEntity,AdsDay,AdsProfile,AdsChange,Listing,Order,Item
from app.ads_strategy_models import AdsStrategy,AdsStrategyBinding
from app import ads_strategies as rules,ads_strategy_worker as worker,dashboard_ads,ads_creation
from app.ads_client import AdsUnknown
from test_advertising import seed,PID,client,save_entities
from test_ads_workspace import HEAD

def config(**kw):return rules.Configuration(windows=[rules.Window(start='08:00',end='23:00',percent=-20)],**kw).model_dump(mode='json')
def template(kind='bid',**kw):return SimpleNamespace(kind=kind,config=config(**kw),enabled=True,deleted=False)
def binding(field='bid',value=1):return SimpleNamespace(field=field,original={'value':value},active=True)
PROFILE=SimpleNamespace(timezone='Europe/London')
AT=datetime(2026,11,21,12,tzinfo=timezone.utc)

def test_schedule_baseline_outside_overnight_weekday_and_dst():
    t=template();b=binding()
    assert worker.desired(t,b,PROFILE,AT)[0]==.8
    assert worker.desired(t,b,PROFILE,AT+timedelta(minutes=1))[0]==.8
    assert worker.desired(t,b,PROFILE,AT.replace(hour=23))[0]==1
    c=config(mode='weekly');c['windows'][0].update(start='22:00',end='02:00',weekdays=[4])
    # Saturday after midnight belongs to Friday's window.
    assert worker.window_at(c,AT.replace(hour=1)) is not None
    assert worker.window_at(c,AT.replace(hour=3)) is None
    t.config=config();t.kind='state';t.config['windows'][0].update(start='01:00',end='02:00')
    assert worker.desired(t,binding('state','PAUSED'),PROFILE,datetime(2026,10,25,0,30,tzinfo=timezone.utc))[0]=='ENABLED'
    assert worker.desired(t,binding('state','PAUSED'),PROFILE,datetime(2026,10,25,1,30,tzinfo=timezone.utc))[0]=='ENABLED'

def test_template_overlap_invalid_and_inventory_unknown():
    with pytest.raises(ValueError):rules.Template(name='x',country='UK',kind='bid',config={'windows':[{'start':'22:00','end':'02:00'},{'start':'01:00','end':'03:00'}]})
    t=template('inventory');b=binding('state','ENABLED')
    for stock in [None,{'inventory_synced_at':str(AT),'available':0}]:
        with pytest.raises(ValueError):worker.desired(t,b,PROFILE,AT,stock)
    stock={'inventory_synced_at':AT.isoformat(),'available':2,'receiving':3,'inbound':4}
    assert worker.desired(t,b,PROFILE,AT,stock)[0]=='PAUSED'
    stock['inbound']=5;assert worker.desired(t,b,PROFILE,AT,stock)[0]=='ENABLED'
    with pytest.raises(ValueError):worker.desired(t,b,PROFILE,AT+timedelta(hours=3),stock)
    t.enabled=False;assert worker.desired(t,b,PROFILE,AT,stock)==('ENABLED',True)

class Remote:
    calls=[];unknown=False;value=1
    def __init__(self,*a):pass
    def close(self):pass
    def list(self,kind,*args):return [{'keywordId':'8','campaignId':'1','adGroupId':'3','bid':self.value,'state':'ENABLED'}]
    def update_one(self,kind,payload,create=False):
        type(self).calls.append(deepcopy(payload))
        if self.unknown:raise AdsUnknown('模拟断线')
        type(self).value=payload['bid'];return {'keywordId':'8'}

def setup_worker(monkeypatch):
    from app.settings import LOCAL
    monkeypatch.setitem(LOCAL,'ads_strategy_execution_enabled',False)
    seed();save_entities(PID,'keyword',[{'keywordId':'8','campaignId':'1','adGroupId':'3','keywordText':'bag','state':'ENABLED','bid':1}])
    Remote.calls=[];Remote.unknown=False;Remote.value=1
    monkeypatch.setattr(worker,'Client',Remote)
    with Session.begin() as db:
        db.add(AdsStrategy(id='t',owner='test-admin',name='周末',country='FR',kind='bid',config=config()))
        db.flush();db.add(AdsStrategyBinding(id='b',template_id='t',profile_id=PID,kind='keyword',entity_id='8',campaign_id='1',adgroup_id='3',name='bag',field='bid',original={'value':1},runtime={'last_value':1},next_at=AT))

def test_worker_once_baseline_and_rollback(monkeypatch):
    setup_worker(monkeypatch);worker.run_binding('b',AT);worker.run_binding('b',AT+timedelta(minutes=2))
    assert len(Remote.calls)==1 and Remote.calls[0]['bid']==.8
    with Session.begin() as db:db.get(AdsStrategy,'t').enabled=False
    worker.run_binding('b',AT+timedelta(minutes=4));worker.run_binding('b',AT+timedelta(minutes=6))
    assert [p['bid'] for p in Remote.calls]==[.8,1]
    with Session() as db:assert db.get(AdsStrategyBinding,'b').runtime['rolled_back']

def test_worker_unknown_never_replays_and_manual_change_restores(monkeypatch):
    setup_worker(monkeypatch);Remote.unknown=True;worker.run_binding('b',AT);worker.run_binding('b',AT+timedelta(hours=2))
    assert len(Remote.calls)==1
    with Session() as db:assert db.get(AdsStrategyBinding,'b').runtime['status']=='unknown'
    Remote.value=.8;worker.run_binding('b',AT+timedelta(hours=4));assert len(Remote.calls)==1
    with Session() as db:assert db.get(AdsStrategyBinding,'b').runtime['status']=='succeeded'
    # Next boundary restores the saved baseline despite a temporary bid edit.
    Remote.unknown=False;Remote.value=.5;worker.run_binding('b',AT.replace(hour=23));assert Remote.value==1 and len(Remote.calls)==2
    with Session() as db:assert db.get(AdsStrategyBinding,'b').runtime['status']=='succeeded'

@pytest.mark.parametrize('legacy_conflict',[False,True,'rebased'])
def test_manual_budget_change_preserves_baseline(monkeypatch,legacy_conflict):
    seed()
    remote={'campaignId':'1','state':'ENABLED','budget':{'budgetType':'DAILY','budget':10}}
    writes=[]
    class BudgetRemote:
        def __init__(self,*a):pass
        def close(self):pass
        def update_one(self,kind,payload,create=False):
            assert kind=='campaign'
            writes.append(payload['budget']['budget'])
            remote.update(payload)
    monkeypatch.setattr(worker,'Client',BudgetRemote)
    monkeypatch.setattr(worker,'remote_one',lambda *_:deepcopy(remote))
    with Session.begin() as db:
        cfg=config()
        cfg['windows'][0].update(start='07:30',end='18:30',percent=-50)
        db.add(AdsStrategy(id='t',owner='test-admin',name='分时预算',country='FR',kind='budget',config=cfg))
        db.flush()
        db.add(AdsStrategyBinding(id='b',template_id='t',profile_id=PID,kind='campaign',entity_id='1',campaign_id='1',name='测试活动',field='dailyBudget',original={'value':10},runtime={'last_value':10},next_at=AT))
    worker.run_binding('b',AT)
    assert writes==[5]
    remote['budget']['budget']=7
    with Session.begin() as db:
        b=db.get(AdsStrategyBinding,'b')
        if legacy_conflict=='rebased':
            b.runtime={'last_value':3.5,'status':'succeeded','budget_baseline':7}
            b.updated_at=AT
            remote['budget']['budget']=3.5
        elif legacy_conflict:
            b.runtime={**b.runtime,'status':'conflict'}
        else:
            e=db.get(AdsEntity,(PID,'campaign','1'))
            e.data=deepcopy(remote);e.synced_at=AT+timedelta(seconds=20)
    worker.run_binding('b',AT+timedelta(minutes=1))
    worker.run_binding('b',AT+timedelta(minutes=2))
    assert writes==[5] and remote['budget']['budget']==(3.5 if legacy_conflict=='rebased' else 7)
    worker.run_binding('b',AT.replace(hour=23))
    assert writes==[5,10]
    with Session() as db:
        b=db.get(AdsStrategyBinding,'b')
        assert b.active and b.original=={'value':10} and 'budget_baseline' not in b.runtime
        events=list(db.scalars(select(AdsChange).where(AdsChange.before['_binding'].astext=='b')))
        assert sum('已更新策略基准' in (log.error or '') for log in events)==0
    with Session.begin() as db:db.get(AdsStrategy,'t').enabled=False
    worker.run_binding('b',AT.replace(hour=23,minute=1))
    assert writes==[5,10]


def test_strategy_apply_conflict_scoping_and_group_visibility(monkeypatch):
    from app.settings import LOCAL
    monkeypatch.setitem(LOCAL,'ads_strategy_execution_enabled',False)
    seed();save_entities(PID,'keyword',[{'keywordId':'8','campaignId':'1','adGroupId':'3','keywordText':'bag','state':'ENABLED','bid':1}]);monkeypatch.setattr(rules,'Client',Remote)
    r=client.post('/api/advertising/strategies',json={'name':'周末','country':'FR','kind':'bid','config':config()},headers=HEAD);assert r.status_code==200,r.text
    tid=r.json()['id'];apply={'profile_id':PID,'entities':[{'kind':'keyword','id':'8'}]}
    r=client.post('/api/advertising/strategies/'+tid+'/apply',json=apply,headers=HEAD);assert r.status_code==200,r.text
    # Bound targets disappear from candidates; direct duplicate requests fail before remote reads.
    assert client.get('/api/advertising/strategy-options',params={'profile_id':PID,'template_id':tid}).json()['rows']==[]
    with monkeypatch.context() as blocked:
        blocked.setattr(rules,'Client',lambda *_:pytest.fail('duplicate application must not call Amazon'))
        duplicate=client.post('/api/advertising/strategies/'+tid+'/apply',json=apply,headers=HEAD)
    assert duplicate.status_code==409 and '已应用此策略' in duplicate.json()['detail']
    with Session() as db:
        assert len(list(db.scalars(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==tid))))==1
    other=client.post('/api/advertising/strategies',json={'name':'另一个策略','country':'FR','kind':'bid','config':config()},headers=HEAD).json()['id']
    assert len(client.get('/api/advertising/strategy-options',params={'profile_id':PID,'template_id':other}).json()['rows'])==1
    r=client.get('/api/advertising/strategies',params={'profile_id':PID,'adgroup_id':'3'});assert len(r.json()['templates'])==1
    assert client.get('/api/advertising/strategy-options',params={'profile_id':'wrong','template_id':tid}).status_code==404

def test_placement_report_is_not_campaign_metrics():
    seed()
    with Session.begin() as db:
        db.add(AdsDay(profile_id=PID,level='campaign',day=date(2026,11,20),rows=[{'campaignId':'1','date':'2026-11-20','cost':99}]))
        db.add(AdsDay(profile_id=PID,level='placement',day=date(2026,11,20),rows=[{'campaignId':'1','date':'2026-11-20','placementClassification':'Top of Search on-Amazon','cost':2,'clicks':5,'sales7d':10}]))
    r=client.get('/api/advertising/workspace',params={'profile_id':PID,'level':'placement','campaign_id':'1','start':'2026-11-20','end':'2026-11-20'})
    assert r.status_code==200,r.text
    d=r.json();assert d['total']==3 and d['summary']['cost']==2
    assert next(r for r in d['rows'] if r['placement_field']=='placementTop')['metrics']['clicks']==5

def test_home_ads_dates_currency_empty_and_no_heavy_recalculation(monkeypatch):
    seed();monkeypatch.setattr(dashboard_ads,'now',lambda:AT)
    from app import dashboard
    monkeypatch.setattr(dashboard,'calculate_dashboard',lambda *a,**k:pytest.fail('不应重算整页'))
    with Session.begin() as db:
        db.add_all([AdsDay(profile_id=PID,level='campaign',day=AT.date()-timedelta(days=i),rows=[{'cost':i,'sales7d':i*5,'purchases7d':2,'impressions':100,'clicks':4}]) for i in range(8)])
    r=client.get('/api/dashboard/trend',params={'store':'DemoStoreD','marketplace':'FR','trend':'7','currency':'EUR'})
    assert r.status_code==200,r.text
    d=r.json();assert d['trend']['end']=='2026-11-20' and len(d['trend']['points'])==7
    assert float(d['ads']['7']['cost'])==28 and d['ads']['7']['acos']==20 and d['ads']['7']['complete']
    assert float(d['ads']['today']['cost'])==0
    r=client.get('/api/dashboard/trend',params={'store':'DemoStoreA'}).json();assert r['ads']['7']['cost'] is None

def test_today_top_keeps_stores_separate(monkeypatch):
    monkeypatch.setattr(dashboard_ads,'now',lambda:AT)
    with Session.begin() as db:
        for i in range(2):
            o=Order(store=['DemoStoreA','DemoStoreD'][i],order_id='o'+str(i),marketplace='UK',purchased_at=AT-timedelta(hours=1),updated_at=AT,status='SHIPPED',quantity=3,amount=20,currency='GBP');db.add(o);db.flush()
            db.add(Item(order_pk=o.id,item_id=str(i),sku='s'+str(i),asin='B012345678',title='同款',quantity=3,amount=20,currency='GBP'))
    r=client.get('/api/dashboard/today-best');assert r.status_code==200,r.text
    assert r.json()['total']==2 and all(row['units']==3 for row in r.json()['rows'])
    assert {row['store'] for row in r.json()['rows']}=={'DemoStoreA','DemoStoreD'}

def test_add_products_only_writes_ad_and_does_not_enable_parent(monkeypatch):
    seed();save_entities(PID,'ad',[])
    with Session.begin() as db:db.add(Listing(store='DemoStoreD',marketplace='FR',sku='FX-Test',asin='B0TEST0003',title='product',product_type='TEST',attributes={},fingerprint='x',listing_data={}))
    calls=[]
    class Fake:
        def __init__(self,*a):pass
        def close(self):pass
        def list(self,kind,*args):return [{'adGroupId':'3','campaignId':'1','state':'PAUSED'}] if kind=='adgroup' else [{'campaignId':'1','state':'PAUSED'}] if kind=='campaign' else []
        def update_one(self,k,p,create):calls.append((k,p,create));return {'adId':'new'}
    monkeypatch.setattr(ads_creation,'Client',Fake)
    r=client.post('/api/advertising/create/preview',headers=HEAD,json={'profile_id':PID,'mode':'ad','campaign_id':'1','adgroup_id':'3','products':[{'sku':'FX-Test','asin':'B0TEST0003'}]});assert r.status_code==200,r.text
    assert not calls
    r=client.post('/api/advertising/create/confirm',headers=HEAD,json={'id':r.json()['id']});assert r.status_code==200,r.text
    assert len(calls)==1 and calls[0][0]=='ad' and calls[0][1]['state']=='ENABLED'


def test_invalid_target_and_delete_unapplied_template(monkeypatch):
    monkeypatch.setattr(rules,'Client',lambda *a:pytest.fail('Invalid targets must not reach Amazon'))
    seed()
    created=client.post('/api/advertising/strategies',json={'name':'未应用','country':'FR','kind':'bid','config':config()},headers=HEAD)
    assert created.status_code==200
    tid=created.json()['id']
    applied=client.post('/api/advertising/strategies/'+tid+'/apply',json={'profile_id':PID,'entities':[{'kind':'keyword','id':'8'}]},headers=HEAD)
    assert applied.status_code==422
    assert client.get('/api/advertising/strategies').json()['bindings']==[]
    assert client.delete('/api/advertising/strategies/'+tid,headers=HEAD).status_code==200
    assert client.get('/api/advertising/strategies').json()['templates']==[]


def test_template_creation_metadata_immutable():
    body={'name':'创建记录','country':'UK','kind':'state','config':config()}
    created=client.post('/api/advertising/strategies',json=body,headers=HEAD)
    assert created.status_code==200,created.text
    first=created.json();assert first['owner']=='test-admin' and first['created_at']
    edited=client.put('/api/advertising/strategies/'+first['id'],json={**body,'name':'改名'},headers=HEAD)
    assert edited.status_code==200 and edited.json()['created_at']==first['created_at']
    assert edited.json()['owner']==first['owner']
    row=client.get('/api/advertising/strategies').json()['templates'][0]
    assert row['created_at']==first['created_at'] and row['country']=='UK'


@pytest.mark.parametrize('kind,entity_kind,entity_id',[
    ('state','campaign','1'),('budget','campaign','1'),
    ('bid','keyword','8'),('inventory','ad','4'),
])
@pytest.mark.parametrize('legacy_flag',[None,False])
def test_all_strategies_apply_without_global_switch(monkeypatch,kind,entity_kind,entity_id,legacy_flag):
    from app.settings import LOCAL
    if legacy_flag is None:monkeypatch.delitem(LOCAL,'ads_strategy_execution_enabled',raising=False)
    else:monkeypatch.setitem(LOCAL,'ads_strategy_execution_enabled',legacy_flag)
    seed()
    save_entities(PID,'keyword',[{'keywordId':'8','campaignId':'1','adGroupId':'3','keywordText':'bag','state':'ENABLED','bid':1}])
    monkeypatch.setattr(rules,'Client',Remote)
    monkeypatch.setattr(rules,'remote_one',lambda *a:{'state':'ENABLED','bid':1,'budget':{'budget':5,'budgetType':'DAILY'}})
    created=client.post('/api/advertising/strategies',json={'name':kind,'country':'FR','kind':kind,'config':config()},headers=HEAD)
    assert created.status_code==200,created.text
    assert created.json()['enabled'] is True
    listing=client.get('/api/advertising/strategies').json()
    assert listing['execution_enabled'] is True and listing['bindings']==[]
    applied=client.post('/api/advertising/strategies/'+created.json()['id']+'/apply',json={'profile_id':PID,'entities':[{'kind':entity_kind,'id':entity_id}]},headers=HEAD)
    assert applied.status_code==200,applied.text
    assert applied.json()['applied']==1
    with Session() as db:
        b=db.scalar(select(AdsStrategyBinding))
        assert b.active and b.entity_id==entity_id


def test_strategy_scheduler_is_registered_without_global_switch():
    from app.tasks import celery
    assert celery.conf.beat_schedule['ads_strategies']=={'task':'erp.ads_strategies','schedule':60.0}


def staged_setup(monkeypatch):
    seed()
    save_entities(PID,'keyword',[{'keywordId':str(i),'campaignId':'1','adGroupId':'3','keywordText':'bag '+str(i),'state':'ENABLED','bid':1} for i in (8,9)])
    monkeypatch.setattr(rules,'Client',Remote)
    monkeypatch.setattr(rules,'remote_one',lambda *a:{'state':'ENABLED','bid':1})
    tid=client.post('/api/advertising/strategies',json={'name':'批量暂存','country':'FR','kind':'bid','config':config()},headers=HEAD).json()['id']
    url='/api/advertising/strategies/'+tid+'/apply'
    assert client.post(url,json={'profile_id':PID,'entities':[{'kind':'keyword','id':'8'}]},headers=HEAD).status_code==200
    with Session() as db:bid=db.scalar(select(AdsStrategyBinding.id).where(AdsStrategyBinding.template_id==tid))
    return tid,url,bid


def test_staged_add_remove_atomic_and_remove_only(monkeypatch):
    tid,url,bid=staged_setup(monkeypatch)
    body={'profile_id':PID,'entities':[{'kind':'keyword','id':'9'}],'remove_binding_ids':[bid]}
    # Failure while preparing additions must not remove the current binding.
    with monkeypatch.context() as m:
        m.setattr(rules,'remote_one',lambda *a:None)
        assert client.post(url,json=body,headers=HEAD).status_code==409
    with Session() as db:assert db.get(AdsStrategyBinding,bid).active
    r=client.post(url,json=body,headers=HEAD);assert r.status_code==200,r.text
    assert r.json()=={'applied':1,'removed':1}
    with Session() as db:
        old=db.get(AdsStrategyBinding,bid)
        assert not old.active and old.runtime['rolled_back'] is False
        new=db.scalar(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==tid,AdsStrategyBinding.active==True));new_id=new.id
        assert new.entity_id=='9'
    monkeypatch.setattr(rules,'Client',lambda *a:pytest.fail('removal only must not call Amazon'))
    r=client.post(url,json={'profile_id':PID,'remove_binding_ids':[new_id]},headers=HEAD)
    assert r.status_code==200 and r.json()['applied']==0
    with Session() as db:assert not db.get(AdsStrategyBinding,new_id).active


def test_staged_removal_cannot_touch_other_template_or_missing_binding(monkeypatch):
    tid,url,bid=staged_setup(monkeypatch)
    other=client.post('/api/advertising/strategies',json={'name':'另一策略','country':'FR','kind':'bid','config':config()},headers=HEAD).json()['id']
    for path,ids in [('/api/advertising/strategies/'+other+'/apply',[bid]),(url,[bid,'missing'])]:
        r=client.post(path,json={'profile_id':PID,'remove_binding_ids':ids},headers=HEAD)
        assert r.status_code==404
    assert client.post(url,json={'profile_id':PID,'remove_binding_ids':[bid,bid]},headers=HEAD).status_code==422
    assert client.post(url,json={'profile_id':PID},headers=HEAD).status_code==422
    with Session() as db:assert db.get(AdsStrategyBinding,bid).active


def test_budget_preview_by_local_time(monkeypatch):
    seed()
    cfg=config()
    cfg['windows'][0].update(start='07:30',end='18:30',percent=-50)
    path='/api/advertising/strategies'
    tid=client.post(path,json={'name':'预算预览','kind':'budget','country':'FR','config':cfg},headers=HEAD).json()['id']
    with Session.begin() as db:
        db.add(AdsStrategyBinding(id='preview',template_id=tid,profile_id=PID,kind='campaign',entity_id='1',
            campaign_id='1',name='demo',field='dailyBudget',original={'value':6},
            runtime={'last_value':4,'budget_baseline':4,'status':'idle'}))
    def preview(hour):
        monkeypatch.setattr(rules,'now',lambda:AT.replace(hour=hour,minute=30))
        return client.get(path).json()['bindings'][0]
    row=preview(6)  # 07:30 Paris
    assert row['base_budget']==6 and row['target_budget']==3 and row['runtime']['last_value']==4
    assert preview(17)['target_budget']==6
    url='/api/advertising/strategy-bindings/preview/baseline'
    assert client.post(url,json={'expected':6,'value':0.5},headers=HEAD).status_code==422
    assert client.post(url,json={'expected':6,'value':1},headers=HEAD).status_code==422
    assert client.post(url,json={'expected':6,'value':8},headers=HEAD).status_code==200
    assert client.post(url,json={'expected':6,'value':10},headers=HEAD).status_code==409
    assert preview(6)['target_budget']==4 and preview(17)['target_budget']==8
    with Session.begin() as db:
        t=db.get(AdsStrategy,tid)
        t.config={**t.config,'start':'2026-11-22'}
    row=preview(6)
    assert row['target_budget'] is None and '未生效' in row['budget_note']


def test_budget_preview_fixed_and_rollback():
    b=binding('dailyBudget',4)
    b.runtime={}
    t=template('budget',baseline='fixed',fixed=10)
    assert rules.budget_preview(t,b,PROFILE,AT)['target_budget']==8
    t.enabled=False
    assert rules.budget_preview(t,b,PROFILE,AT)['target_budget']==4
    t.config['rollback']='none'
    assert rules.budget_preview(t,b,PROFILE,AT)['target_budget'] is None
    assert rules.budget_preview(template('state'),b,PROFILE,AT)=={}


def test_explicit_bid_baseline_edit_and_temporary_bid(monkeypatch):
    setup_worker(monkeypatch)
    worker.run_binding('b',AT)
    Remote.value=2
    worker.run_binding('b',AT+timedelta(minutes=1))
    assert Remote.value==2
    monkeypatch.setattr(rules,'now',lambda:AT+timedelta(minutes=2))
    url='/api/advertising/strategy-bindings/b/baseline'
    assert client.post(url,json={'expected':1,'value':1.5},headers=HEAD).status_code==200
    assert Remote.value==2
    worker.run_binding('b',AT+timedelta(minutes=3))
    assert Remote.value==1.2
    Remote.value=.7
    worker.run_binding('b',AT.replace(hour=23))
    assert Remote.value==1.5
