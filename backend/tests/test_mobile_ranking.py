from datetime import date,datetime,timezone
from fastapi.testclient import TestClient
from app.main import app
from app.db import Session
from app.models import Listing
from app import auth,mobile
from app.settings import MARKETS
from test_mobile_business import order,PARAMS
from test_listing import seed,payload
from test_listing_business import priced
client=TestClient(app)


def listing(asin,sku,parent=None,store='DemoStoreA'):
    data=payload(sku=sku);data['summaries'][0]['asin']=asin
    pk=seed(data,store=store)
    if parent:
        with Session.begin() as db:
            db.get(Listing,pk).catalog_data={'asin':asin,'relationships':[{'marketplaceId':MARKETS['DE'],'relationships':[{'type':'VARIATION','parentAsins':[parent]}]}]}
    return pk


def test_dimensions_amount_ordering_and_pagination():
    listing('CHILD-A','SKU-A','PARENT-A');listing('CHILD-B','SKU-B','PARENT-A')
    order(asin='CHILD-A',sku='SKU-A',units=3,amount=9)
    order(asin='CHILD-B',sku='SKU-B',units=2,amount=20)
    order(asin='UNKNOWN',sku='SKU-X',units=1,amount=50)
    order(asin='CHILD-A',sku='SKU-A',units=99,amount=999,state='Cancelled')
    order(store='DemoStoreB',asin='CHILD-A',sku='SKU-A',units=4,amount=8)
    params={**PARAMS,'stores':'DemoStoreA','markets':'DE'}
    a=client.get('/api/mobile/ranking',params=params).json()
    assert [r['name'] for r in a['rows']]==['CHILD-A','CHILD-B','UNKNOWN']
    p=client.get('/api/mobile/ranking',params={**params,'dimension':'parent'}).json()
    assert p['rows'][0]['name']=='PARENT-A' and p['rows'][0]['units']==5 and p['rows'][0]['child_count']==2
    assert p['rows'][0]['sales']=='29.00' and p['rows'][1]['parent_missing']
    a=client.get('/api/mobile/ranking',params={**params,'metric':'sales','page_size':1,'page':2}).json()
    assert a['total']==3 and a['rows'][0]['name']=='CHILD-B'
    a=client.get('/api/mobile/ranking',params={**params,'stores':'DemoStoreA,DemoStoreB','dimension':'store'}).json()
    assert [(r['name'],r['units']) for r in a['rows']]==[('DemoStoreA',6),('DemoStoreB',4)]
    assert a['rows'][0]['sales']=='79.00'


def test_parent_sku_resolution_is_store_scoped():
    listing('PARENT-A','PARENT-SKU')
    pk=listing('CHILD-A','SKU-A')
    listing('WRONG-PARENT','PARENT-SKU',store='DemoStoreB')
    with Session.begin() as db:
        l=db.get(Listing,pk);l.listing_data={**l.listing_data,'relationships':[{'marketplaceId':MARKETS['DE'],'relationships':[{'type':'VARIATION','parentSkus':['PARENT-SKU']}]}]}
    order(asin='CHILD-A',sku='SKU-A')
    d=client.get('/api/mobile/ranking',params={**PARAMS,'dimension':'parent','stores':'DemoStoreA,DemoStoreB'}).json()
    assert d['rows'][0]['name']=='PARENT-A'


def test_missing_amount_uses_price_and_never_allocates_mixed_order_total():
    seed(priced());order(amount=None,units=2)
    order(asin='OTHER',sku='NO-PRICE',amount=None)
    order(asin='B0TEST0003',sku='TEST-SKU',amount=None,extra=True)
    d=client.get('/api/mobile/ranking',params={**PARAMS,'stores':'DemoStoreA','metric':'sales'}).json()
    row=next(r for r in d['rows'] if r['name']=='B0TEST0003')
    assert row['estimated'] and float(row['sales'])>0
    assert next(r for r in d['rows'] if r['name']=='OTHER')['sales'] is None


def test_month_windows_and_permissions(monkeypatch):
    monkeypatch.setattr(mobile,'now',lambda:datetime(2026,1,1,0,30,tzinfo=timezone.utc))
    assert mobile.window('month','DE')==(date(2026,1,1),date(2026,1,1))
    assert mobile.window('last_month','DE')==(date(2025,12,1),date(2025,12,31))
    monkeypatch.setattr(mobile,'now',lambda:datetime(2024,3,2,12,tzinfo=timezone.utc))
    assert mobile.window('last_month','UK')==(date(2024,2,1),date(2024,2,29))
    order();order(store='DemoStoreB')
    p={'id':1,'username':'limited','is_admin':False,'stores':['DemoStoreA'],'permissions':['home.view']}
    monkeypatch.setattr(auth,'resolve_session',lambda r:p)
    assert client.get('/api/mobile/ranking',params=PARAMS).json()['rows'][0]['units']==2
    assert client.get('/api/mobile/ranking',params={**PARAMS,'stores':'DemoStoreB'}).status_code==403
    p['permissions']=['listing.view']
    assert client.get('/api/mobile/ranking',params=PARAMS).status_code==403


def test_month_shortcuts_reach_all_home_endpoints(monkeypatch):
    from app import dashboard_financials
    monkeypatch.setattr(mobile,'now',lambda:datetime(2026,12,8,12,tzinfo=timezone.utc))
    order(stamp='2026-12-01T00:00:00+00:00',amount=12)
    order(stamp='2026-11-30T12:00:00+00:00',amount=7)
    for period,total in [('month','12.00'),('last_month','7.00')]:
        params={'stores':'DemoStoreA','markets':'DE','currency':'EUR','period':period}
        response=client.get('/api/mobile/sales',params=params)
        assert response.status_code==200 and response.json()['sales']==total
        assert client.get('/api/mobile/advertising-summary',params=params).status_code==200
        assert client.get('/api/mobile/ranking',params=params).json()['rows'][0]['sales']==total
    seen=[]
    def fake(**kwargs):
        seen.append(kwargs)
        return {'summary':{'sales':'12','estimated_profit':'3'},'points':[]}
    monkeypatch.setattr(dashboard_financials,'financials',fake)
    response=client.get('/api/mobile/financials',params={'stores':'DemoStoreA','markets':'DE','period':'last_month'})
    assert response.status_code==200
    assert seen[0]['period']=='custom' and seen[0]['start']==date(2026,11,1) and seen[0]['end']==date(2026,11,30)


def test_all_store_ranking_above_postgres_parameter_limit():
    """A month across stores can exceed 65,535 orders; never truncate the total."""
    from sqlalchemy import insert,select
    from app.db import engine
    from app.models import Order,Item
    assert engine.url.database=='amazon_erp_test'
    size=65536
    stamp=datetime(2026,12,8,12,tzinfo=timezone.utc)
    with Session.begin() as db:
        for start in range(0,size,1000):
            batch=[{'store':'DemoStoreA' if n%2==0 else 'DemoStoreB','marketplace':'DE','order_id':f'large-{n}','purchased_at':stamp,'updated_at':stamp,'status':'Shipped','amount':2,'currency':'EUR','quantity':1} for n in range(start,min(start+1000,size))]
            ids=list(db.scalars(insert(Order).returning(Order.id),batch))
            db.execute(insert(Item),[{'order_pk':pk,'item_id':'one','asin':'LARGE-ASIN','sku':'LARGE-SKU','quantity':1,'currency':'EUR'} for pk in ids])
    params={**PARAMS,'stores':'DemoStoreA,DemoStoreB','markets':'DE'}
    response=client.get('/api/mobile/ranking',params=params)
    assert response.status_code==200,response.text
    row=response.json()['rows'][0]
    assert row['units']==size and row['orders']==size and float(row['sales'])==size*2
    response=client.get('/api/mobile/sales',params=params)
    assert response.status_code==200,response.text
    assert response.json()['orders']==size and float(response.json()['sales'])==size*2
    response=client.get('/api/mobile/statistics',params=params)
    assert response.status_code==200,response.text
    assert response.json()['rows'][0]['units']==size


def test_all_store_dimensions_and_metrics_preserve_mixed_order_amounts():
    from sqlalchemy import select
    from app.models import Order,Item
    listing('CHILD-A','SKU-A','PARENT-A')
    listing('CHILD-B','SKU-B','PARENT-A',store='DemoStoreB')
    order(asin='CHILD-A',sku='SKU-A',units=3,amount=9)
    order(store='DemoStoreB',asin='CHILD-B',sku='SKU-B',units=2,amount=20)
    order(asin='MIXED',sku='MISSING',units=1,amount=100,extra=True)
    with Session.begin() as db:
        i=db.scalar(select(Item).where(Item.asin=='MIXED'));i.amount=None
    for dimension in ('asin','parent','store'):
        for metric in ('units','sales'):
            response=client.get('/api/mobile/ranking',params={**PARAMS,'stores':'DemoStoreA,DemoStoreB','markets':'DE','dimension':dimension,'metric':metric})
            assert response.status_code==200,response.text
            rows=response.json()['rows']
            assert sum(r['units'] for r in rows)==9
            # The mixed order's 100 total cannot be assigned to its missing-price item.
            assert sum(float(r['sales'] or 0) for r in rows)==1028
            if dimension=='parent':assert next(r for r in rows if r['name']=='PARENT-A')['units']==5
            if dimension=='store':assert len(rows)==2
