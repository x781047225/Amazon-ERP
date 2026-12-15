from datetime import datetime, timezone
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.db import Session,engine
from app.models import Order,Item,AdsChange,ListingEvent
from app import auth
from test_listing import seed as listing_seed
from test_advertising import seed as ads_seed,PID
from test_ads_workspace import fake

client=TestClient(app)
HEAD={'X-ERP-Client':'mobile'}
def order(store='DemoStoreA',market='DE',asin='B0TEST0003',units=2,amount=10,stamp='2026-12-07T23:30:00+00:00',currency='EUR',state='Shipped',extra=False,sku='TEST-SKU'):
    assert engine.url.database=='amazon_erp_test'
    with Session.begin() as db:
        r=Order(store=store,marketplace=market,order_id=str(uuid4()),purchased_at=datetime.fromisoformat(stamp),updated_at=datetime.now(timezone.utc),status=state,amount=amount,currency=currency,quantity=units)
        db.add(r);db.flush();db.add(Item(order_pk=r.id,item_id=str(uuid4()),asin=asin,sku=sku,title='测试商品',quantity=units,amount=amount,currency=currency))
        if extra:db.add(Item(order_pk=r.id,item_id=str(uuid4()),asin='B0OTHER001',sku='OTHER',title='另一商品',quantity=3,amount=999,currency=currency))
PARAMS={'period':'custom','start':'2026-12-08','end':'2026-12-08','currency':'EUR'}
def test_market_local_dates_amounts_and_cancelled():
    order();order(market='UK');order(state='Cancelled',amount=99);order(store='DemoStoreB',amount=None)
    d=client.get('/api/mobile/sales',params={**PARAMS,'stores':'DemoStoreA'}).json()
    assert d['orders']==1 and d['units']==2 and d['sales']=='10.00'
    d=client.get('/api/mobile/sales',params={**PARAMS,'stores':'DemoStoreA,DemoStoreB'}).json()
    assert d['orders']==2 and d['sales']=='10.00' and d['missing_amounts']==1 and d['partial']
    assert client.get('/api/mobile/sales',params={**PARAMS,'start':'2024-01-01'}).status_code==422
    assert client.get('/api/mobile/sales?markets=UNKNOWN').status_code==422

def test_statistics_exact_asin_pagination_and_no_order_double_count():
    order(extra=True);order(store='DemoStoreB',units=5,amount=20)
    d=client.get('/api/mobile/statistics',params={**PARAMS,'stores':'DemoStoreA,DemoStoreB','page_size':1}).json()
    assert d['total']==2 and len(d['rows'])==1
    assert d['rows'][0]['units']==7 and d['rows'][0]['sales']=='30.00' and d['rows'][0]['orders']==2
    d=client.get('/api/mobile/statistics-detail',params={**PARAMS,'asin':'B0TEST0003','market':'DE','stores':'DemoStoreA'}).json()
    assert d['total']==1 and d['daily'][0]['units']==2 and float(d['daily'][0]['sales'])==10
    assert d['orders'][0]['units']==2
    assert client.get('/api/mobile/statistics-detail',params={**PARAMS,'asin':'B0TEST000','market':'DE'}).json()['total']==0

def test_mobile_scope_and_module_permissions(monkeypatch):
    order();order(store='DemoStoreB');listing_seed();listing_seed(store='DemoStoreB')
    p={'id':1,'username':'limited','is_admin':False,'stores':['DemoStoreA'],'permissions':['orders.view']}
    monkeypatch.setattr(auth,'resolve_session',lambda r:p)
    assert client.get('/api/mobile/statistics',params=PARAMS).json()['rows'][0]['units']==2
    assert client.get('/api/mobile/statistics',params={**PARAMS,'stores':'DemoStoreB'}).status_code==403
    assert client.get('/api/mobile/products').status_code==403
    assert client.get('/api/mobile/advertising-summary').status_code==403
    p['permissions']=['listing.view']
    d=client.get('/api/mobile/products').json();assert d['total']==1 and d['rows'][0]['store']=='DemoStoreA'
    assert d['rows'][0]['inventory']['available'] is None
    assert client.get('/api/mobile/sales').status_code==403

def test_ad_audit_retains_source_and_terminal_job(monkeypatch):
    ads_seed();fake(monkeypatch)
    preview=client.post('/api/advertising/edit/preview',json={'profile_id':PID,'kind':'ad','entity_id':'4','changes':{'state':'PAUSED'}},headers=HEAD)
    assert preview.status_code==200,preview.text
    rid=str(uuid4())
    result=client.post('/api/advertising/edit/bulk-submit',headers=HEAD,json={'request_id':rid,'ids':[preview.json()['id']]})
    assert result.status_code==200,result.text
    history=client.get('/api/auth/mobile-logs').json();jobs=[j for r in history['rows'] for j in r['jobs']]
    assert any(j['id']==rid and j['status']=='succeeded' for j in jobs)
    with Session() as db:assert db.get(AdsChange,rid).before['_source']=='mobile'
    assert all(r['source_label']=='移动端' for r in history['rows'])
    entity=client.get('/api/advertising/entity-logs',params={'profile_id':PID,'kind':'ad','entity_id':'4'}).json()
    assert any(r['id']==preview.json()['id'] and r['source']=='mobile' for r in entity['rows'])
    assert all('_source' not in r['changes'] and '_source' not in r['before'] for r in entity['rows'])

def test_listing_business_log_marks_mobile():
    pk=listing_seed();d=client.get(f'/api/listings/{pk}').json()
    r=client.post(f'/api/listings/{pk}/draft',headers=HEAD,json={'expected_listing_version':d['version'],'expected_draft_revision':0,'changes':{'item_name':['Changed']},'rebase_fields':[]})
    assert r.status_code==200,r.text
    with Session() as db:
        log=db.scalar(select(ListingEvent).where(ListingEvent.action=='draft_saved'))
        assert log.detail['source']=='mobile' and log.detail['mobile_audit_id']
    assert any(r['jobs'] for r in client.get('/api/auth/mobile-logs').json()['rows'])

def test_missing_ads_are_not_zero():
    d=client.get('/api/mobile/advertising-summary',params={'period':'7'}).json()
    assert d['summary']['cost'] is None and not d['complete'] and d['trend']==[]


def test_mobile_price_queue_is_idempotent_and_logs_source(monkeypatch):
    from test_listing_business import priced
    from app.models import ListingSubmission
    from app import listing_price_jobs
    pk=listing_seed(priced())
    monkeypatch.setattr(listing_price_jobs,'patch_listing',lambda *a,**kw: (_ for _ in ()).throw(AssertionError('No upstream writes during enqueue')))
    pricing=client.get(f'/api/listings/{pk}/price').json()
    body={'request_id':str(uuid4()),'price':'12.99','expected_currency':pricing['currency'],'expected_fingerprint':pricing['fingerprint']}
    endpoint=f'/api/listings/{pk}/price-only/queue'
    first=client.post(endpoint,headers=HEAD,json=body)
    assert first.status_code==202,first.text
    assert client.post(endpoint,headers=HEAD,json=body).json()['id']==first.json()['id']
    with Session() as db:
        assert len(list(db.scalars(select(ListingSubmission))))==1
        event=db.scalar(select(ListingEvent).where(ListingEvent.action=='amazon_submit'))
        assert event.detail['source']=='mobile' and event.detail['before']['price']=='10'
    jobs=[j for row in client.get('/api/auth/mobile-logs').json()['rows'] for j in row['jobs']]
    assert any(j['id']==body['request_id'] and j['status']=='queued' and j['changes']['price']=='12.99' for j in jobs)

def test_mobile_financials_aggregation_and_permission(monkeypatch):
    from app import dashboard_financials
    calls=[]
    def cached(**kwargs):
        calls.append(kwargs)
        return {'summary':{'sales':'100','estimated_profit':'20','settlement_profit':None,'gross_profit':'30','orders':2,'units':3,'unknown_estimates':1}}
    monkeypatch.setattr(dashboard_financials,'financials',cached)
    result=client.get('/api/mobile/financials?stores=DemoStoreA,DemoStoreB&markets=UK&currency=GBP').json()
    assert result['summary']['sales']=='200' and result['summary']['estimated_margin']==20
    assert result['summary']['settlement_profit'] is None
    assert len(calls)==2 and all(c['marketplace']=='UK' and not c['refresh'] for c in calls)
    p={'id':1,'username':'reader','is_admin':False,'stores':['DemoStoreA'],'permissions':['orders.view']}
    monkeypatch.setattr(auth,'resolve_session',lambda r:p)
    assert client.get('/api/mobile/financials').status_code==403


def test_home_sales_estimates_comparison_and_ranking(monkeypatch):
    from test_listing_business import priced
    from app import order_estimates
    listing_seed(priced())
    monkeypatch.setattr(order_estimates,'ensure_quote',lambda *a,**k: (_ for _ in ()).throw(AssertionError('Home must not queue fees')))
    order(amount=None)
    order(amount=5,stamp='2026-12-06T23:30:00+00:00')
    current=client.get('/api/mobile/sales',params={**PARAMS,'stores':'DemoStoreA','markets':'DE'}).json()
    assert current['sales']=='20.00' and current['estimated_orders']==1 and not current['partial']
    assert current['trend'][0]['sales']=='20.00'
    assert current['ranking'][0]['sales']=='20.00' and current['ranking'][0]['orders']==1
    previous=client.get('/api/mobile/sales',params={**PARAMS,'stores':'DemoStoreA','markets':'DE','comparison':'previous'}).json()
    assert previous['sales']=='5.00' and previous['trend'][0]['date']=='2026-12-07'
    assert client.get('/api/mobile/sales',params={**PARAMS,'comparison':'year'}).json()['orders']==0


def test_home_inventory_shared_fba_dedup_and_ownership(monkeypatch):
    from app import dashboard
    from app.models import LocalProduct,ProductLink
    from app.warehouse_models import Warehouse,StockLot
    from decimal import Decimal
    pk=listing_seed()
    with Session.begin() as db:
        product=LocalProduct(code='home-inventory',name='Test',cost_cny=Decimal(2));db.add(product);db.flush()
        db.add(ProductLink(listing_pk=pk,product_id=product.id,actor="test"))
        for shop in ['DemoStoreA','DemoStoreB',None]:
            w=Warehouse(name='home-'+str(shop),manager='test',store=shop);db.add(w);db.flush()
            db.add(StockLot(warehouse_id=w.id,product_id=product.id,quantity=7,pending=3,unit_cost=2))
    def snapshot(db,shop,market):
        row={'region':'EU','sku':'TEST-SKU','marketplace':market,'synced_at':datetime.now(timezone.utc),'data':{'fnSku':'shared','inventoryDetails':{'fulfillableQuantity':10,'inboundReceivingQuantity':2,'inboundShippedQuantity':5,'reservedQuantity':{'pendingTransshipmentQuantity':1,'fcProcessingQuantity':0}}}}
        unlinked={**row,'sku':'UNLINKED-SKU','data':{**row['data'],'fnSku':'unlinked'}}
        return {'as_of':None,'totals':{'in_stock':26}},[row,unlinked]
    monkeypatch.setattr(dashboard,'inventory_snapshot',snapshot)
    d=client.get('/api/mobile/inventory?stores=DemoStoreA&markets=DE,FR&currency=CNY').json()
    assert d['totals']['stock']==33 and d['totals']['transit']==13
    assert [r['name'] for r in d['warehouses']]==['FBA','本地仓']
    assert Decimal(d['totals']['stock_value'])==40
    assert Decimal(d['totals']['transit_value'])==16
    assert Decimal(d['totals']['total_value'])==56
    # With no linked products, real inventory still counts and its value is zero.
    from sqlalchemy import delete
    with Session.begin() as db:db.execute(delete(ProductLink))
    d=client.get('/api/mobile/inventory?stores=DemoStoreA&markets=DE,FR&currency=CNY').json()
    fba=d['warehouses'][0]
    assert fba['stock']==26 and fba['transit']==10
    assert all(Decimal(fba[k])==0 for k in ['stock_value','transit_value','total_value'])
    assert Decimal(d['totals']['stock_value'])==14



def test_mobile_historical_window_ends_yesterday(monkeypatch):
    from app import mobile
    from datetime import date
    monkeypatch.setattr(mobile,'now',lambda:datetime(2026,12,8,12,tzinfo=timezone.utc))
    assert mobile.window('7','DE')==(date(2026,12,1),date(2026,12,7))
    assert mobile.window('today','DE')==(date(2026,12,8),date(2026,12,8))


def test_home_ranking_country_units_match_selected_scope():
    order(units=2)
    order(market='UK',units=3)
    order(store='DemoStoreB',market='DE',units=5)
    order(asin='OTHER-ASIN',units=99)
    order(state='Cancelled',units=99)
    params={**PARAMS,'start':'2026-12-07','stores':'DemoStoreA,DemoStoreB','markets':'DE,UK'}
    result=client.get('/api/mobile/sales',params=params).json()
    row=next(r for r in result['ranking'] if r['asin']=='B0TEST0003')
    assert row['country_units']=={'DE':7,'UK':3}
    assert sum(row['country_units'].values())==row['units']==10
    params.update(stores='DemoStoreA',markets='DE')
    row=next(r for r in client.get('/api/mobile/sales',params=params).json()['ranking'] if r['asin']=='B0TEST0003')
    assert row['country_units']=={'DE':2}


def test_asin_detail_series_scope_and_unknown_metrics(monkeypatch):
    from app import mobile
    monkeypatch.setattr(mobile,'now',lambda:datetime(2026,12,8,12,tzinfo=timezone.utc))
    order(extra=True)
    order(units=3,amount=15,stamp='2026-12-06T23:30:00+00:00')
    order(units=4,amount=20,stamp='2025-12-07T23:30:00+00:00')
    order(store='DemoStoreB',units=100)
    order(state='Cancelled',units=200)
    d=client.get('/api/mobile/statistics-detail',params={**PARAMS,'asin':'B0TEST0003','market':'DE','stores':'DemoStoreA'}).json()
    assert d['summary']['units']==2 and d['summary']['orders']==1 and float(d['summary']['sales'])==10
    assert len(d['trend'])==24 and d['trend'][0]['units']==2
    assert sum(p['units'] for p in d['previous'])==3
    assert sum(p['units'] for p in d['year'])==4
    assert d['summary']['b2b_units'] is None and d['summary']['net_sales'] is None
    assert d['inventory']['stock'] is None
    listing=client.get('/api/mobile/statistics',params={**PARAMS,'stores':'DemoStoreA'}).json()
    row=next(r for r in listing['rows'] if r['asin']=='B0TEST0003')
    assert row['yesterday_units']==3 and row['fba_stock'] is None
    reader={'id':1,'username':'limited','is_admin':False,'stores':['DemoStoreA'],'permissions':['orders.view']}
    monkeypatch.setattr(auth,'resolve_session',lambda r:reader)
    assert client.get('/api/mobile/statistics-detail',params={**PARAMS,'asin':'B0TEST0003','market':'DE','stores':'DemoStoreB'}).status_code==403


def test_mobile_image_proxy_allowlist_and_upstream(monkeypatch):
    import httpx
    calls=[]
    class ImageResponse:
        status_code=200
        headers={'content-type':'image/jpeg'}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def iter_bytes(self):yield b'jpeg-image'
    def stream(*args,**kwargs):calls.append((args,kwargs));return ImageResponse()
    monkeypatch.setattr(httpx,'stream',stream)
    for url in ['https://m.media-amazon.com:bad/images/I/a.jpg','https://[invalid/images/I/a.jpg','https://127.0.0.1/private','http://m.media-amazon.com/images/I/a.jpg','https://m.media-amazon.com.evil.test/images/I/a.jpg','https://m.media-amazon.com/private','https://user:pass@m.media-amazon.com/images/I/a.jpg']:
        assert client.get('/api/mobile/image',params={'url':url}).status_code==422
    assert calls==[]
    response=client.get('/api/mobile/image',params={'url':'https://m.media-amazon.com/images/I/a.jpg'})
    assert response.status_code==200 and response.content==b'jpeg-image'
    assert calls[0][1]['follow_redirects'] is False
    assert 'private' in response.headers['cache-control']
    from io import BytesIO
    from PIL import Image
    source=BytesIO()
    Image.new('RGB',(900,450)).save(source,'JPEG')
    ImageResponse.iter_bytes=lambda self:iter([source.getvalue()])
    thumb=client.get('/api/mobile/image',params={'url':'https://m.media-amazon.com/images/I/a.jpg','thumbnail':True})
    assert thumb.status_code==200 and Image.open(BytesIO(thumb.content)).size==(180,90)
    ImageResponse.status_code=302
    assert client.get('/api/mobile/image',params={'url':'https://m.media-amazon.com/images/I/a.jpg'}).status_code==502


def test_products_today_sales_sort_before_pagination(monkeypatch):
    from app import mobile,listing_business
    from test_listing import payload
    at=datetime(2026,12,8,0,30,tzinfo=timezone.utc)
    monkeypatch.setattr(mobile,'now',lambda:at)
    monkeypatch.setattr(listing_business,'now',lambda:at)
    base=listing_seed()
    from app.settings import MARKETS
    uk_data=payload();uk_data['summaries'][0]['marketplaceId']=MARKETS['UK']
    uk=listing_seed(uk_data,market='UK')
    listing_seed(store='DemoStoreB')
    hot=listing_seed(payload(title='Z hot product',sku='HOT'))
    tie=listing_seed(payload(title='A tied product',sku='TIE'))
    zero=listing_seed(payload(title='First alphabetically',sku='ZERO'))
    order(units=4)  # DE: today; the same timestamp in UK is yesterday.
    order(market='UK',units=5)
    order(store='DemoStoreB',units=30)
    order(sku='HOT',units=8)
    order(sku='TIE',units=8)
    order(sku='HOT',units=100,state='CANCELLED')
    order(sku='HOT',asin='B0OTHER001',units=200)
    order(units=100,stamp='2026-12-07T22:00:00+00:00')
    params={'stores':'DemoStoreA','markets':'DE,UK','page_size':2}
    first=client.get('/api/mobile/products',params=params)
    assert first.status_code==200,first.text
    result=first.json()
    assert result['total']==5
    assert [r['id'] for r in result['rows']]==[hot,tie]
    assert [r['sales']['values']['today']['units'] for r in result['rows']]==[8,8]
    second=client.get('/api/mobile/products',params={**params,'page':2}).json()['rows']
    assert [r['id'] for r in second]==[base,uk]
    assert [r['sales']['values']['today']['units'] for r in second]==[4,0]
    assert [r['sales']['values']['yesterday']['units'] for r in second]==[100,5]
    third=client.get('/api/mobile/products',params={**params,'page':3}).json()['rows']
    assert [r['id'] for r in third]==[zero]
    assert third[0]['sales']['values']['today']['units']==0
    filtered=client.get('/api/mobile/products',params={**params,'q':'HOT','markets':'DE'}).json()
    assert filtered['total']==1 and filtered['rows'][0]['id']==hot


def test_asin_inventory_reserved_cost_and_partial_total():
    from decimal import Decimal
    from app.models import ListingInventory,LocalProduct,ProductLink
    from app.warehouse_models import Warehouse,StockLot
    from test_listing_business import priced
    pk=listing_seed(priced())
    with Session.begin() as db:
        db.add(ListingInventory(listing_pk=pk,data={'asin':'B0TEST0003','fnSku':'X-TEST','inventoryDetails':{'fulfillableQuantity':64,'inboundShippedQuantity':9,'inboundReceivingQuantity':0,'reservedQuantity':{'pendingCustomerOrderQuantity':18,'fcProcessingQuantity':1,'pendingTransshipmentQuantity':3,'totalReservedQuantity':22}}},synced_at=datetime.now(timezone.utc),error='Temporary sync failure'))
    params={**PARAMS,'currency':'CNY','asin':'B0TEST0003','market':'DE','stores':'DemoStoreA'}
    data=client.get('/api/mobile/statistics-detail',params=params).json()['inventory']
    rows={r['key']:r for r in data['rows']}
    assert rows['reserved']['count']==19 and rows['transfer']['count']==3
    assert data['stock']==95 and Decimal(data['stock_value'])==0 and data['stock_partial']
    assert data['local_reasons']==['unlinked_product']
    with Session.begin() as db:
        p=LocalProduct(code='asin-cost',name='Test',cost_cny=2);db.add(p);db.flush()
        db.add(ProductLink(listing_pk=pk,product_id=p.id,actor='test'))
        w=Warehouse(name='Bound warehouse',manager='test',store='DemoStoreA');db.add(w);db.flush()
        db.add(StockLot(warehouse_id=w.id,product_id=p.id,quantity=7,locked=2,unit_cost=2))
    data=client.get('/api/mobile/statistics-detail',params=params).json()['inventory']
    assert data['stock']==100 and Decimal(data['stock_value'])==200 and not data['stock_partial']
    assert data['local_reasons']==[]
    with Session.begin() as db:
        inv=db.get(ListingInventory,pk);inv.data={**inv.data,'asin':'B0CHANGED1'}
    data=client.get('/api/mobile/statistics-detail',params=params).json()['inventory']
    assert next(r for r in data['rows'] if r['key']=='reserved')['count'] is None
    assert data['stock']==5 and data['stock_partial']


def test_asin_estimates_missing_amount_without_overwriting_actual_or_mixed_order(monkeypatch):
    from decimal import Decimal
    from app import listing_business,order_estimates
    from test_listing_business import priced
    monkeypatch.setattr(listing_business,'now',lambda:datetime(2026,12,8,12,tzinfo=timezone.utc))
    monkeypatch.setattr(order_estimates,'ensure_quote',lambda *args: (_ for _ in ()).throw(AssertionError('Read must not queue quotes')))
    listing_seed(priced())  # Expired promotion: regular unit price 10.
    order(units=2,amount=None,extra=True)
    order(units=1,amount=7)
    data=client.get('/api/mobile/statistics-detail',params={**PARAMS,'asin':'B0TEST0003','market':'DE','stores':'DemoStoreA'}).json()
    summary=data['summary']
    assert summary['sales']=='27.00' and summary['average']=='9.00'
    assert summary['estimated_sales'] and summary['profit_partial']
    assert Decimal(summary['profit'])==Decimal('22.50') and Decimal(summary['margin'])==Decimal('83.33')
    assert data['daily'][0]['sales']=='27.00'
    with Session() as db:
        amounts=list(db.scalars(select(Item.amount).where(Item.asin=='B0TEST0003')))
        assert None in amounts and Decimal(7) in amounts


def test_mobile_combined_price_and_promotion_queue_is_atomic_and_logged():
    from datetime import timedelta
    from app.models import ListingSubmission
    from test_listing_business import priced
    pk=listing_seed(priced());p=client.get(f'/api/listings/{pk}/price').json()
    at=datetime.now(timezone.utc)
    body={'request_id':str(uuid4()),'price':'14.00','sale_price':'11.00','sale_start':at.isoformat(),'sale_end':(at+timedelta(days=7)).isoformat(),'expected_currency':p['currency'],'expected_fingerprint':p['fingerprint']}
    path=f'/api/listings/{pk}/promotion/queue'
    result=client.post(path,json=body,headers=HEAD)
    assert result.status_code==202,result.text
    assert client.post(path,json=body,headers=HEAD).status_code==202
    assert client.post(path,json={**body,'price':'15.00'},headers=HEAD).status_code==409
    with Session() as db:
        job=db.get(ListingSubmission,body['request_id']);offer=job.proposed['purchasable_offer'][0]
        assert offer['our_price'][0]['schedule'][0]['value_with_tax']==14
        assert offer['discounted_price'][0]['schedule'][0]['value_with_tax']==11
        assert job.status=='queued'
        event=db.scalar(select(ListingEvent).where(ListingEvent.listing_pk==pk,ListingEvent.action=='amazon_submit'))
        assert event.detail['source']=='mobile'
