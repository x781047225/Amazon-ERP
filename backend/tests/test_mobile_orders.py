from datetime import datetime,timezone
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app import auth
from app.db import Session
from app.models import Order,Item,FinanceTransaction
from test_mobile_business import order,PARAMS
from test_listing import seed as listing_seed
from test_finance_records import node

client=TestClient(app)
def test_mobile_orders_scope_dates_status_search_pagination(monkeypatch):
    order();order(market='UK');order(state='CANCELLED',units=1);order(store='DemoStoreB')
    p={'id':1,'username':'limited','is_admin':False,'stores':['DemoStoreA'],'permissions':['orders.view']}
    monkeypatch.setattr(auth,'resolve_session',lambda r:p)
    params={k:v for k,v in PARAMS.items() if k!='currency'}
    r=client.get('/api/mobile/orders',params={**params,'page_size':1})
    assert r.status_code==200,r.text
    d=r.json();assert d['total']==2 and d['units']==3 and len(d['rows'])==1
    assert client.get('/api/mobile/orders',params={**params,'status':'CANCELLED'}).json()['total']==1
    assert client.get('/api/mobile/orders',params={**params,'q':'B0TEST0003'}).json()['total']==2
    assert client.get('/api/mobile/orders',params={**params,'q':'%'}).json()['total']==0
    assert client.get('/api/mobile/orders?stores=DemoStoreB').status_code==403
    with Session() as db:other=db.scalar(select(Order.id).where(Order.store=='DemoStoreB'))
    assert client.get('/api/mobile/orders/'+str(other)).status_code in (403,404)
    own=d['rows'][0]['id'];detail=client.get('/api/mobile/orders/'+str(own)).json()
    assert detail['settlement']['available'] is False and 'records' not in detail['settlement']
    p['permissions']=['listing.view']
    assert client.get('/api/mobile/orders').status_code==403
    assert client.get('/api/mobile/orders/'+str(own)).status_code==403

def test_mobile_unsettled_price_estimate_is_read_only(monkeypatch):
    from test_listing_business import priced
    l=listing_seed(priced())
    with Session() as db:listing=db.get(__import__('app.models',fromlist=['Listing']).Listing,l);sku=listing.sku;asin=listing.asin
    order(amount=None,sku=sku,asin=asin,state='PENDING')
    from app import order_estimates
    monkeypatch.setattr(order_estimates,'ensure_quote',lambda *a,**k:(_ for _ in ()).throw(AssertionError('read must not queue')))
    with Session() as db:pk=db.scalar(select(Order.id))
    d=client.get('/api/mobile/orders/'+str(pk));assert d.status_code==200,d.text
    v=d.json();assert v['estimate']['amount_estimated'] and Decimal(v['estimate']['display_amount'])>0
    assert v['settlement']['records']==[] and not v['settlement']['complete']
    summary=client.get('/api/mobile/orders',params={**PARAMS,'currency':v['estimate']['display_currency']}).json()['sales']
    assert summary['estimated'] and not summary['partial']
    assert Decimal(summary['amount'])==Decimal(v['estimate']['display_amount'])
    with Session() as db:assert db.get(Order,pk).amount is None

def test_mobile_settlement_canonical_split_sales_and_refund():
    order(units=2,amount=24,state='SHIPPED')
    with Session.begin() as db:
        o=db.scalar(select(Order))
        def tx(ident,state='RELEASED',qty=1,value=9,kind='Shipment',ids=None):
            db.add(FinanceTransaction(store=o.store,order_id=o.order_id,marketplace='DE',transaction_id=ident,transaction_type=kind,status=state,posted_at=datetime.now(timezone.utc),amount=value,currency='EUR',data={'relatedIdentifiers':ids or [],'breakdowns':[node('ProductCharges',12),node('Commission',-1),node('FBAPerUnitFulfillmentFee',-2)],'items':[{'contexts':[{'sku':'TEST-SKU','quantityShipped':qty}]}]}))
        tx('deferred','DEFERRED')
        tx('release',ids=[{'relatedIdentifierName':'DEFERRED_TRANSACTION_ID','relatedIdentifierValue':'deferred'}])
        tx('split')
        tx('refund',value=-2,kind='Refund')
        pk=o.id
    d=client.get('/api/mobile/orders/'+str(pk));assert d.status_code==200,d.text
    s=d.json()['settlement'];assert s['complete'] and len(s['records'])==3
    assert s['sales']=='24.00' and s['net']=='18.00' and s['profit']=='18.00'
    assert s['released_units']==2
    assert sum(r['category']=='refund' for r in s['records'])==1
    assert any(x['label']=='销售佣金' and x['amount']=='-1.00' for x in s['records'][1]['lines'])


def test_mobile_sales_summary_all_pages_currencies_cancellations_and_missing(monkeypatch):
    from app import mobile_orders
    monkeypatch.setattr(mobile_orders.exchange_rates,'snapshot',lambda db,currency:{'currency':currency,'rates':{'EUR':'1','GBP':'0.8'}})
    stamp='2026-12-08T10:00:00+00:00'
    order(amount=10,stamp=stamp)
    order(amount=8,currency='GBP',market='UK',stamp=stamp)
    order(amount=500,state='CANCELLED',stamp=stamp)
    order(amount=None,stamp=stamp)
    order(store='DemoStoreB',amount=900,stamp=stamp)
    p={**PARAMS,'stores':'DemoStoreA','markets':'DE,UK','page_size':1}
    a=client.get('/api/mobile/orders',params=p);assert a.status_code==200,a.text
    b=client.get('/api/mobile/orders',params={**p,'page':2}).json()
    summary=a.json()['sales']
    assert summary==b['sales']
    assert summary=={'amount':'20.00','currency':'EUR','estimated':False,'partial':True,'missing_orders':1}
    cancelled=client.get('/api/mobile/orders',params={**p,'status':'CANCELLED'}).json()
    assert cancelled['total']==1 and cancelled['sales']['amount']=='0.00'
    empty=client.get('/api/mobile/orders',params={**p,'q':'not-found'}).json()
    assert empty['sales']['amount']=='0.00' and not empty['sales']['partial']
