from datetime import date, datetime, timezone
from decimal import Decimal
import uuid
import pytest
from app.db import Session
from app.models import Order, Item, SyncJob, AdsDay
from app.advertising import save_profile, save_entities
from app.ads_workspace import persist_days
from test_advertising import seed, PID, client

START, END = date(2026,10,24), date(2026,10,30)
ASIN = 'B0TEST0003'

def history(store='DemoStoreD', market='FR', **kw):
    values=dict(id=str(uuid.uuid4()), store=store, markets=[market], mode='history', status='succeeded', start_at=datetime(2026,10,1,tzinfo=timezone.utc), end_at=datetime(2026,11,1,tzinfo=timezone.utc))
    values.update(kw)
    with Session.begin() as db: db.add(SyncJob(**values))

def order(amount, at='2026-10-25T12:00:00+00:00', store='DemoStoreD', market='FR', currency='EUR', status='SHIPPED', items=None):
    with Session.begin() as db:
        row=Order(store=store,order_id=str(uuid.uuid4()),marketplace=market,purchased_at=datetime.fromisoformat(at),updated_at=datetime.fromisoformat(at),status=status,amount=amount,currency=currency,quantity=sum(i[2] for i in items) if items else 1)
        db.add(row);db.flush()
        for index,(asin,value,qty) in enumerate(items or []):db.add(Item(order_pk=row.id,item_id=str(index),sku='sku-'+str(index),asin=asin,quantity=qty,amount=value,currency=currency))

def daily(pid=PID, level='campaign', cost=20, asin=ASIN):
    row={'date':str(START),'cost':cost,'sales7d':50,'campaignId':'1','adGroupId':'3','adId':'4','advertisedAsin':asin}
    persist_days(pid,level,START,END,[row])

def get(**kw):
    return client.get('/api/advertising/workspace-overview',params=dict(store='DemoStoreD',country='FR',start=str(START),end=str(END),**kw))

def setup():
    seed();history();daily()

def test_tacos_uses_all_sales_and_local_date_not_ad_sales_or_status_filter():
    setup()
    # Europe/Paris switches DST during this week: left 23rd 22:00Z, right 30th 23:00Z.
    order(40,'2026-10-23T22:00:00+00:00');order(60,'2026-10-30T22:59:59+00:00')
    order(900,'2026-10-23T21:59:59+00:00');order(900,'2026-10-30T23:00:00+00:00')
    order(900,status='CANCELED');order(900,status='CANCELLED');order(900,store='DemoStoreA');order(900,market='DE')
    normal=get().json();filtered=get(state='ENABLED',q='does-not-match').json()
    metric=normal['tacos']['EUR']
    assert metric['value']==20 and metric['total_sales']=='100.0000' and metric['complete']
    assert normal['summaries']['EUR']['acos']==40
    assert filtered['tacos']==normal['tacos']
    assert filtered['summaries']['EUR']['cost']==0

def test_asin_uses_product_spend_and_item_amount_without_multiplying_quantity():
    setup();daily(level='ad',cost=10)
    order(100,items=[(ASIN,60,3),('B0OTHER000',40,1)])
    order(50,items=[(ASIN,40,2),('B0OTHER000',10,1)])
    r=get(tacos_asin=ASIN,q=ASIN,search_type='asin').json()['tacos']['EUR']
    assert r['value']==10 and Decimal(r['total_sales'])==100 and r['scope']=='ASIN '+ASIN

def test_missing_reports_order_coverage_zero_or_unknown_amount_are_not_zero_tacos():
    seed();order(100)
    r=get().json()['tacos']['EUR'];assert r['value'] is None and '广告日报' in r['reason'] and '订单历史' in r['reason']
    history();daily();order(None)
    r=get().json()['tacos']['EUR'];assert r['value'] is None and '金额缺失' in r['reason']

def test_zero_spend_valid_but_zero_sales_undefined():
    setup();daily(cost=0)
    assert get().json()['tacos']['EUR']['value'] is None
    order(100)
    assert get().json()['tacos']['EUR']['value']==0

def test_multiple_profiles_count_country_sales_once_and_weight_other_countries():
    setup();order(100)
    second='second-profile';save_profile({'profileId':second,'countryCode':'FR','currencyCode':'EUR','timezone':'Europe/Paris'},'DemoStoreD');daily(second,cost=10)
    assert get().json()['tacos']['EUR']['value']==30
    de='de-profile';save_profile({'profileId':de,'countryCode':'DE','currencyCode':'EUR','timezone':'Europe/Berlin'},'DemoStoreD');daily(de,cost=10);history(market='DE');order(300,market='DE')
    gb='gb-profile';save_profile({'profileId':gb,'countryCode':'GB','currencyCode':'GBP','timezone':'Europe/London'},'DemoStoreD');daily(gb,cost=10);history(market='UK');order(50,market='UK',currency='GBP')
    r=client.get('/api/advertising/workspace-overview',params={'store':'DemoStoreD','start':str(START),'end':str(END)}).json()['tacos']
    assert r['EUR']['value']==10 and r['GBP']['value']==20

def test_asin_missing_items_and_wrong_currency_are_unavailable():
    setup();daily(level='ad');order(100)
    assert '商品明细' in get(tacos_asin=ASIN).json()['tacos']['EUR']['reason']
    order(100,currency='GBP')
    assert '币种不一致' in get().json()['tacos']['EUR']['reason']

def test_incremental_extends_history_but_does_not_prove_history():
    seed();daily();order(100)
    history(mode='incremental')
    assert get().json()['tacos']['EUR']['value'] is None
    history(end_at=datetime(2026,10,25,tzinfo=timezone.utc))
    assert get().json()['tacos']['EUR']['value']==20

def test_invalid_asin_and_store_permissions(monkeypatch):
    setup();order(100)
    assert get(tacos_asin='bad%').status_code==422
    from app import auth
    monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':4,'username':'limited','is_admin':False,'stores':['DemoStoreA'],'default_store':'DemoStoreA'})
    assert get().status_code==403

def test_bad_ad_cost_stays_unavailable():
    setup();order(100)
    with Session.begin() as db:
        db.get(AdsDay,(PID,'campaign',START)).rows=[{'date':str(START),'campaignId':'1','cost':None}]
    assert '花费缺失' in get().json()['tacos']['EUR']['reason']

def test_missing_order_amount_uses_labelled_local_estimate_then_actual_amount(monkeypatch):
    from sqlalchemy import select
    from app.models import Listing, FeeQuote
    from app.settings import MARKETS
    from app import order_estimates
    monkeypatch.setattr(order_estimates,'ensure_quote',lambda *a:(_ for _ in ()).throw(AssertionError('read must not enqueue quotes')))
    setup();daily(level='ad',cost=10)
    with Session.begin() as db:
        db.add(Listing(store='DemoStoreD',marketplace='FR',sku='sku-0',asin=ASIN,product_type='TOY',attributes={'purchasable_offer':[{'marketplace_id':MARKETS['FR'],'currency':'EUR','our_price':[{'schedule':[{'value_with_tax':20}]}]}]},listing_data={},fingerprint='tacos'))
    order(None,items=[(ASIN,None,2)])
    r=get().json()['tacos']['EUR'];assert r['value']==50 and r['estimated'] and r['estimated_count']==1
    r=get(tacos_asin=ASIN).json()['tacos']['EUR'];assert r['value']==25 and r['estimated']
    with Session.begin() as db:
        row=db.scalar(select(Order));row.amount=50
        db.scalar(select(Item)).amount=50
        assert list(db.scalars(select(FeeQuote)))==[]
    r=get().json()['tacos']['EUR'];assert r['value']==40 and not r['estimated']
    r=get(tacos_asin=ASIN).json()['tacos']['EUR'];assert r['value']==20 and not r['estimated']


def vendor(pid='vendor', country='FR', currency='EUR'):
    save_profile({'profileId':pid,'countryCode':country,'currencyCode':currency,'timezone':'Europe/Paris','accountInfo':{'type':'vendor'}},'DemoStoreD')


def test_vendor_sibling_does_not_block_seller_or_add_vendor_spend():
    setup();daily(level='ad',cost=10)
    order(100,items=[(ASIN,100,1)])
    vendor()
    # Missing Vendor reports must not invalidate complete Seller coverage.
    metric=get().json()['tacos']['EUR']
    assert metric['value']==20 and metric['complete'] and metric['reason']==''
    assert '仅卖家账户，不含 Vendor' in metric['scope']
    save_entities('vendor','campaign',[{'campaignId':'1','name':'Vendor campaign','state':'ENABLED'}])
    daily('vendor',cost=900);daily('vendor',level='ad',cost=800)
    response=get().json()
    assert response['tacos']['EUR']==metric
    assert Decimal(str(response['summaries']['EUR']['cost']))==920
    metric=get(tacos_asin=ASIN).json()['tacos']['EUR']
    assert metric['value']==10 and Decimal(metric['cost'])==10
    assert Decimal(metric['total_sales'])==100
    assert ASIN in metric['scope'] and '不含 Vendor' in metric['scope']


def test_vendor_only_does_not_claim_zero_sales_or_missing_seller_history():
    vendor();daily('vendor');order(100)
    metric=get().json()['tacos']['EUR']
    assert metric['value'] is None and not metric['complete']
    assert metric['total_sales'] is None and metric['cost'] is None
    assert metric['reason']=='仅有 Vendor 广告账户，无法使用卖家订单计算 TACOS'


def test_vendor_other_currency_keeps_seller_metric_independent():
    setup();order(100);vendor('vendor-uk','UK','GBP')
    response=client.get('/api/advertising/workspace-overview',params={'store':'DemoStoreD','start':str(START),'end':str(END)}).json()['tacos']
    assert response['EUR']['value']==20 and response['EUR']['scope']=='店铺整体'
    assert response['GBP']['value'] is None and '仅有 Vendor' in response['GBP']['reason']


def child(level='adgroup', **kw):
    return client.get('/api/advertising/workspace', params={**dict(profile_id=PID,
        level=level, campaign_id='1', include_tacos='true', start=str(START), end=str(END)), **kw})


def test_child_pages_use_campaign_group_and_asin_scope_without_duplicate_sales():
    setup()
    other='B0TEST0004'
    order(300,items=[(ASIN,100,2),(other,50,1),('B0TEST0005',150,1)])
    rows=[{'date':str(START),'campaignId':c,'adGroupId':g,'adId':a,'advertisedAsin':asin,'cost':cost}
          for c,g,a,asin,cost in [('1','3','4',ASIN,10),('1','3','5',ASIN,5),
                                ('1','9','6',ASIN,5),('1','9','7',other,6),('2','8','8','B0TEST0005',900)]]
    persist_days(PID,'ad',START,END,rows)
    sibling='other-seller'
    save_profile({'profileId':sibling,'countryCode':'FR','currencyCode':'EUR','timezone':'Europe/Paris'},'DemoStoreD')
    daily(sibling,level='ad',cost=800)
    for level in ('campaign','adgroup','ad','target'):
        metric=child(level).json()['tacos']['EUR']
        assert metric['scope']=='当前广告活动' and Decimal(metric['cost'])==26
        assert Decimal(metric['total_sales'])==150 and metric['value']==pytest.approx(26/150*100)
        metric=child(level,adgroup_id='3').json()['tacos']['EUR']
        assert metric['scope']=='当前广告组' and metric['value']==15
        assert Decimal(metric['total_sales'])==100
        # An ASIN shared across groups has shared organic sales but scoped spend.
        metric=child(level,adgroup_id='9',tacos_asin=ASIN).json()['tacos']['EUR']
        assert metric['scope']=='当前广告组 · ASIN '+ASIN and metric['value']==5
        metric=child(level,tacos_asin=ASIN,state='ENABLED',q='unmatched').json()['tacos']['EUR']
        assert metric['value']==20 and Decimal(metric['total_sales'])==100
    missing=child(adgroup_id='missing').json()['tacos']['EUR']
    assert missing['value'] is None and '没有可匹配' in missing['reason']


def test_child_missing_product_reports_or_items_never_falls_back_to_store_sales():
    setup();order(100,items=[(ASIN,100,1)])
    metric=child().json()['tacos']['EUR']
    assert metric['value'] is None and '广告日报' in metric['reason']
    daily(level='ad',cost=10)
    order(500)  # Unknown item composition cannot be silently assigned to this campaign.
    metric=child(adgroup_id='3').json()['tacos']['EUR']
    assert metric['value'] is None and '商品明细' in metric['reason']
    metric=child(tacos_asin='B0TEST0009').json()['tacos']['EUR']
    assert metric['value'] is None and '没有可匹配' in metric['reason']


def test_child_vendor_profile_does_not_borrow_sibling_seller_metrics():
    setup();daily(level='ad');order(100,items=[(ASIN,100,1)]);vendor()
    metric=child(profile_id='vendor').json()['tacos']['EUR']
    assert metric['value'] is None and '仅有 Vendor' in metric['reason']


def test_child_tacos_is_opt_in_and_overview_does_not_recompute_per_profile(monkeypatch):
    from app import ads_tacos
    setup();order(100)
    original=ads_tacos.overview
    calls=[]
    def tracked(*args, **kw):
        calls.append(1)
        return original(*args, **kw)
    monkeypatch.setattr(ads_tacos,'overview',tracked)
    response=child(include_tacos='false')
    assert response.status_code==200 and response.json()['tacos']=={} and not calls
    assert get().status_code==200 and len(calls)==1
    assert child().status_code==200 and len(calls)==2


def test_child_tacos_validates_asin_and_store_access(monkeypatch):
    setup()
    assert child(tacos_asin='invalid').status_code==422
    from app import auth
    monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':4,'username':'limited','is_admin':False,'stores':['DemoStoreA'],'default_store':'DemoStoreA'})
    assert child().status_code==403


def test_child_empty_spend_with_known_products_and_missing_asin_mapping():
    setup();daily(level='ad',cost=0);order(100,items=[(ASIN,100,1)])
    assert child(adgroup_id='3').json()['tacos']['EUR']['value']==0
    persist_days(PID,'ad',START,END,[{'date':str(START),'campaignId':'1','adGroupId':'3','adId':'bad','cost':5}])
    metric=child(adgroup_id='3').json()['tacos']['EUR']
    assert metric['value'] is None and 'ASIN 缺失' in metric['reason']


def test_child_estimates_only_each_promoted_order_line_once(monkeypatch):
    from app.models import Listing
    from app.settings import MARKETS
    from app import order_estimates
    monkeypatch.setattr(order_estimates,'ensure_quote',lambda *a:(_ for _ in ()).throw(AssertionError('read must not enqueue quotes')))
    setup();other='B0TEST0004'
    persist_days(PID,'ad',START,END,[{'date':str(START),'campaignId':'1','adGroupId':'3','adId':str(i),'advertisedAsin':a,'cost':5} for i,a in enumerate([ASIN,ASIN,other])])
    with Session.begin() as db:
        for i,a in enumerate([ASIN,other]):
            db.add(Listing(store='DemoStoreD',marketplace='FR',sku='sku-'+str(i),asin=a,product_type='TOY',attributes={'purchasable_offer':[{'marketplace_id':MARKETS['FR'],'currency':'EUR','our_price':[{'schedule':[{'value_with_tax':10}]}]}]},listing_data={},fingerprint='tacos'))
    order(None,items=[(ASIN,None,2),(other,None,1),('B0TEST0005',900,1)])
    metric=child(adgroup_id='3').json()['tacos']['EUR']
    assert metric['value']==50 and Decimal(metric['total_sales'])==30
    assert metric['estimated'] and metric['estimated_count']==2
