from datetime import datetime,timezone,timedelta
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.db import Session
from app.models import ListingInventory,LocalProduct,ProductLink,Order,Item,AdsProfile,AdsDay
from app.warehouse_models import Warehouse,StockLot
from app import auth,listing_summary
from test_listing import seed,payload
from app.settings import MARKETS

client=TestClient(app)
AT=datetime(2026,12,5,12,tzinfo=timezone.utc)

def setup_data():
 ids=[seed(payload(sku=f'MATCH-{i}')) for i in range(27)]
 other=seed(payload(sku='OTHER'),store='DemoStoreB')
 uk=payload(sku='MATCH-UK');uk['summaries'][0]['marketplaceId']=MARKETS['UK'];ukid=seed(uk,market='UK')
 with Session.begin() as db:
  p=LocalProduct(code='LOCAL',name='Matched product',cost_cny=1);w=Warehouse(name='Bound',manager='M',store='DemoStoreA');db.add_all([p,w]);db.flush()
  db.add(StockLot(product_id=p.id,warehouse_id=w.id,quantity=12,locked=2,pending=0,unit_cost=1))
  for i,lid in enumerate(ids):
   db.add(ProductLink(listing_pk=lid,product_id=p.id,actor='test'))
   if i!=26:db.add(ListingInventory(listing_pk=lid,synced_at=AT,data={'asin':'B0TEST0003' if i!=25 else 'WRONG','inventoryDetails':{'fulfillableQuantity':2,'inboundShippedQuantity':4,'inboundReceivingQuantity':3,'reservedQuantity':{'pendingTransshipmentQuantity':5,'fcProcessingQuantity':6}}}))
  for name,market,sku,qty,status,when in [('one','DE','MATCH-0',3,'Shipped',AT-timedelta(hours=1)),('two','DE','MATCH-26',7,'Shipped',AT-timedelta(days=1)),('cancel','DE','MATCH-0',100,'CANCELLED',AT),('foreign','DE','OTHER',500,'Shipped',AT-timedelta(hours=1))]:
   o=Order(store='DemoStoreB' if name=='foreign' else 'DemoStoreA',marketplace=market,order_id=name,purchased_at=when,updated_at=when,status=status);db.add(o);db.flush();db.add(Item(order_pk=o.id,item_id=name,sku=sku,asin='B0TEST0003',quantity=qty))
  for pid,country,currency in [('de','DE','EUR'),('uk','GB','GBP')]:
   db.add(AdsProfile(id=pid,account='DemoStoreA',country=country,currency=currency,timezone='Europe/London',data={}))
  db.flush()
  for i in range(30):
   day=AT.date()-timedelta(days=i+1)
   for pid,cost in [('de','1.25'),('uk','2.50')]:db.add(AdsDay(profile_id=pid,level='ad',day=day,fetched_at=AT,rows=[{'advertisedAsin':'B0TEST0003','cost':cost},{'advertisedAsin':'UNRELATED','cost':'999'}]))
 return ids,other,ukid,w.id

def get(**params):
 r=client.get('/api/listings/summary',params=params);assert r.status_code==200,r.text;return r.json()

def test_cross_page_totals_filters_missing_and_dedup(monkeypatch):
 monkeypatch.setattr(listing_summary,'now',lambda:AT)
 ids,other,uk,w=setup_data()
 result=get(store='DemoStoreA',marketplace='DE',q='MATCH-',page=2,page_size=1)
 assert result['total']==27
 assert result['sales']['today']['value']==3 and result['sales']['yesterday']['value']==7
 assert result['sales']['7']['value']==7 and result['sales']['today']['missing']==1
 assert result['inventory']['available']=={'value':50,'missing':2}
 assert result['inventory']['local']=={'value':10,'missing':0}
 assert result['advertising'][0]['currency']=='EUR'
 assert result['advertising'][0]['values']['yesterday']=={'value':'1.25','missing':0}
 assert result['advertising'][0]['values']['30']['value']=='37.50'
 assert get(store='DemoStoreA',marketplace='DE',q='MATCH-',page=1,page_size=25)==result
 by_product=get(q='Matched product',store='DemoStoreA');assert by_product['total']==27
 assert get(store='DemoStoreA',unlinked_only=True)['total']==1
 both=get(store='DemoStoreA',marketplace='DE,UK')
 assert {x['currency']:x['values']['yesterday']['value'] for x in both['advertising']}=={'EUR':'1.25','GBP':'2.50'}
 empty=get(q='does not exist');assert empty['total']==0 and empty['inventory']['available']['value']==0 and empty['sales']['30']['value']==0
 assert client.get('/api/listings/summary?marketplace=INVALID').status_code==422
 with Session.begin() as db:db.delete(db.get(AdsDay,('de','ad',AT.date()-timedelta(days=1))))
 missing=get(store='DemoStoreA',marketplace='DE');assert missing['advertising'][0]['values']['yesterday']=={'value':None,'missing':1}


def test_summary_store_and_warehouse_permissions(monkeypatch):
 monkeypatch.setattr(listing_summary,'now',lambda:AT)
 ids,other,uk,w=setup_data()
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':1,'username':'reader','is_admin':False,'permissions':['listing.view'],'warehouse_ids':[],'stores':['DemoStoreA'],'current_store':'DemoStoreA'})
 result=get();assert result['total']==28 and result['sales']['today']['value']==3
 assert result['inventory']['local']['value'] is None
 assert client.get('/api/listings/summary?store=DemoStoreB').status_code==403
