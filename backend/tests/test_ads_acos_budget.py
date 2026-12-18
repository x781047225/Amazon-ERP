from copy import deepcopy
from datetime import timedelta
import pytest
from app import ads_strategy_worker as worker
from app.models import AdsDay
from app.ads_strategy_models import AdsStrategyBinding
from app.db import Session
from app.ads_client import AdsUnknown
from test_advertising import seed,PID,client
from test_ads_workspace import HEAD
from test_ads_improvements import AT

PATH='/api/advertising/strategies'


def setup_rule(monkeypatch,start='13:00',end='15:00'):
    seed()
    remote={'campaignId':'1','state':'ENABLED','extendedData':{'servingStatus':'CAMPAIGN_OUT_OF_BUDGET'},'budget':{'budgetType':'DAILY','budget':5}}
    writes=[]
    class Fake:
        def __init__(self,*args):pass
        def close(self):pass
        def update_one(self,kind,payload,*args):
            writes.append(payload['budget']['budget'])
            remote.update(payload)
    from app import ads_strategies as rules
    for mod in (worker,rules):
        monkeypatch.setattr(mod,'Client',Fake)
        monkeypatch.setattr(mod,'remote_one',lambda *_:deepcopy(remote))
    monkeypatch.setattr(rules,'now',lambda:AT)
    config={'windows':[{'start':start,'end':end}]}
    body={'name':'demo','country':'FR','kind':'acos_budget','config':config}
    tid=client.post(PATH,json=body,headers=HEAD).json()['id']
    result=client.post(PATH+'/'+tid+'/apply',headers=HEAD,json={'profile_id':PID,'entities':[{'kind':'campaign','id':'1'}]})
    assert result.status_code==200,result.text
    row=client.get(PATH).json()['bindings'][0]
    assert row['field']=='dailyBudget'
    return row['id'],remote,writes,Fake


def check(b,at,cost=1,sales=10,days=7):
    with Session.begin() as db:
        for offset in range(1,days+1):
            day=(at+timedelta(hours=1)).date()-timedelta(days=offset)
            db.merge(AdsDay(profile_id=PID,level='campaign',day=day,fetched_at=at,
                rows=[{'campaignId':'1','cost':cost,'sales7d':sales},{'campaignId':'2','cost':10,'sales7d':1}]))
    worker.run_binding(b,at)
    with Session() as db:return db.get(AdsStrategyBinding,b).runtime


@pytest.mark.parametrize('manual,expected',[(10,9),(1,1)])
def test_hourly_increments_manual_edit_and_restore(monkeypatch,manual,expected):
    b,remote,writes,_=setup_rule(monkeypatch)
    assert check(b,AT)['acos_added']==1
    check(b,AT+timedelta(minutes=1))
    remote['budget']['budget']=manual
    assert check(b,AT+timedelta(hours=1))['acos_added']==2
    assert check(b,AT+timedelta(hours=2))['acos_added']==0
    check(b,AT+timedelta(hours=2,minutes=1))
    assert writes==[6,manual+1,expected]


@pytest.mark.parametrize('cost,sales',[(2,10),(2.001,10),(0,0),(None,20),(-1,10),(0,None)])
def test_no_increment(monkeypatch,cost,sales):
    b,_,writes,_=setup_rule(monkeypatch)
    check(b,AT,cost,sales)
    check(b,AT+timedelta(minutes=5))
    assert writes==[]


def test_cross_midnight(monkeypatch):
    b,remote,writes,_=setup_rule(monkeypatch,'23:30','00:30')
    at=AT.replace(hour=22,minute=30)
    check(b,at)
    check(b,at+timedelta(minutes=30))
    remote['budget']['budget']=8
    check(b,at+timedelta(hours=1))
    assert writes==[6,7,6]


def test_missing_report_and_cancel(monkeypatch):
    b,remote,writes,_=setup_rule(monkeypatch)
    check(b,AT,days=6)
    assert not writes
    check(b,AT+timedelta(hours=1))
    remote['budget']['budget']=9
    from app.ads_strategies import deactivate_binding
    with Session.begin() as db:deactivate_binding(db.get(AdsStrategyBinding,b))
    assert check(b,AT+timedelta(minutes=63))['rolled_back']
    assert writes==[6,8]


def test_uncertain_write_not_repeated(monkeypatch):
    b,remote,writes,fake=setup_rule(monkeypatch)
    original=fake.update_one
    def uncertain(*args):
        original(*args)
        raise AdsUnknown('unknown')
    monkeypatch.setattr(fake,'update_one',uncertain)
    assert check(b,AT)['status']=='unknown'
    assert check(b,AT+timedelta(minutes=1))['acos_added']==1
    check(b,AT+timedelta(minutes=2))
    monkeypatch.setattr(fake,'update_one',original)
    assert check(b,AT+timedelta(hours=2))['acos_added']==0
    assert writes==[6,5]


@pytest.mark.parametrize('status',['CAMPAIGN_STATUS_ENABLED','PORTFOLIO_OUT_OF_BUDGET','BUDGET_UPDATING',None])
def test_must_be_out_of_budget(monkeypatch,status):
    b,remote,writes,_=setup_rule(monkeypatch)
    remote['extendedData']['servingStatus']=status
    check(b,AT)
    assert not writes
    remote['extendedData']['servingStatus']='OUT_OF_BUDGET'
    check(b,AT+timedelta(hours=1))
    remote['extendedData']['servingStatus']='CAMPAIGN_STATUS_ENABLED'
    check(b,AT+timedelta(hours=2))
    assert writes==[6,5]


def test_ratio_of_totals_excludes_today(monkeypatch):
    b,_,writes,_=setup_rule(monkeypatch)
    with Session.begin() as db:
        for i in range(8):
            cost,sales=(1000,1) if not i else (1,1) if i<7 else (4,94)
            db.add(AdsDay(profile_id=PID,level='campaign',day=AT.date()-timedelta(days=i),
                rows=[{'campaignId':'1','cost':cost,'sales7d':sales}]))
    worker.run_binding(b,AT)
    with Session() as db:assert db.get(AdsStrategyBinding,b).runtime['acos_value']==10
    assert writes==[6]


def stock_data(n,stamp=AT):
    return {'DE':{'synced_at':stamp.isoformat(),'rows':[
        {'sellerSku':sku,'asin':asin,'fnSku':sku,'inventoryDetails':{'fulfillableQuantity':qty,'inboundReceivingQuantity':200}}
        for sku,asin,qty in [('FX-Test','B0TEST0003',n),('slow','B000000002',60),('zero','B000000003',400)]]}}


def setup_cover(monkeypatch,minimum):
    from app.models import StoreInventory, Order, Item, SyncJob
    from app.advertising import save_entities
    from app.ads_strategy_models import AdsStrategy
    b,remote,writes,_=setup_rule(monkeypatch)
    store='DemoStoreD'
    save_entities(PID,'ad',[
        {'campaignId':'1','adGroupId':'3','adId':str(idx),'sku':sku,'asin':asin,'state':'ENABLED'}
        for idx,sku,asin in [(4,'FX-Test','B0TEST0003'),(5,'slow','B000000002'),(6,'zero','B000000003'),(7,'slow','B000000002')]])
    with Session.begin() as db:
        tid=db.get(AdsStrategyBinding,b).template_id
        template=db.get(AdsStrategy,tid)
        template.config={**template.config,'min_stock_days':minimum}
        db.add(StoreInventory(store=store,data=stock_data(27)))
        db.add(SyncJob(id='history',store=store,markets=['FR','DE'],mode='history',status='succeeded',start_at=AT-timedelta(days=9),end_at=AT))
        for market,qty in [('FR',33),('DE',30),('UK',999)]:
            order=Order(store=store,order_id=market,marketplace=market,purchased_at=AT-timedelta(days=1),updated_at=AT,status='SHIPPED')
            db.add(order);db.flush()
            db.add(Item(order_pk=order.id,item_id='1',sku='FX-Test',asin='B0TEST0003',quantity=qty))
            if market=='FR':db.add(Item(order_pk=order.id,item_id='2',sku='slow',asin='B000000002',quantity=7))
    return b,tid,writes


@pytest.mark.parametrize('minimum',[7,14,30])
def test_weighted_cover_and_live_recheck(monkeypatch,minimum):
    from app.models import StoreInventory
    b,tid,writes=setup_cover(monkeypatch,minimum)
    preview=client.get('/api/advertising/strategy-options',params={'profile_id':PID,'template_id':tid}).json()['stock_cover']['1']
    assert preview['days']==8.7 and len(preview['products'])==3
    assert check(b,AT)['stock_days']==8.7
    with Session.begin() as db:
        db.get(StoreInventory,'DemoStoreD').data=stock_data(10)
    assert check(b,AT+timedelta(hours=1))['stock_days']==7
    check(b,AT+timedelta(hours=2))
    assert writes==([6,7,5] if minimum==7 else [])


def test_cover_shortage_does_not_block_restore(monkeypatch):
    from app.models import StoreInventory
    b,_,writes=setup_cover(monkeypatch,7)
    check(b,AT)
    with Session.begin() as db:
        db.get(StoreInventory,'DemoStoreD').data=stock_data(0)
    assert check(b,AT+timedelta(hours=1))['stock_days']==6
    check(b,AT+timedelta(hours=2))
    assert writes==[6,5]


def test_stale_cover_skips(monkeypatch):
    from app.models import StoreInventory
    b,_,writes=setup_cover(monkeypatch,7)
    with Session.begin() as db:
        db.get(StoreInventory,'DemoStoreD').data=stock_data(500,AT-timedelta(days=2))
    assert '未同步' in check(b,AT)['message']
    assert not writes


def test_percent_not_compounded_and_restore(monkeypatch):
    from app.ads_strategy_models import AdsStrategy
    b,remote,writes,_=setup_rule(monkeypatch)
    with Session.begin() as db:
        t=db.get(AdsStrategy,db.get(AdsStrategyBinding,b).template_id)
        t.config={**t.config,'budget_step_mode':'percent','budget_percent':12.5}
    assert check(b,AT)['acos_base']==5
    remote['budget']['budget']=10
    assert check(b,AT+timedelta(hours=1))['acos_added']==1.26
    assert check(b,AT+timedelta(hours=2))['acos_base'] is None
    assert writes==[5.63,10.63,9.37]


def test_zero_sales_cover_preview_and_threshold(monkeypatch):
    from app import ads_campaign_cover as cover
    b,tid,writes=setup_cover(monkeypatch,30)
    monkeypatch.setattr(cover,'recent_sales',lambda *args:{})
    preview=client.get('/api/advertising/strategy-options',params={'profile_id':PID,'template_id':tid}).json()['stock_cover']['1']
    assert preview['days']==1000
    assert all(p['days']==1000 for p in preview['products'])
    assert check(b,AT)['stock_days']==1000
    assert writes==[6]


def test_zero_sales_cover_requires_stock_and_complete_history():
    from app.ads_campaign_cover import estimate,summarize
    def product(qty,units):
        days,_=estimate({'available':qty,'inventory_synced_at':AT.isoformat()},units,AT)
        return dict(available=qty,units=units,days=days)
    sold_out=product(0,0)
    assert summarize([sold_out])['days']==0
    assert summarize([sold_out,product(2,0)])['days']==1000
    assert summarize([product(2,0),product(3,None)])['days'] is None
    assert summarize([product(None,0)])['days'] is None
