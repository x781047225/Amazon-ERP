from datetime import datetime,timedelta,timezone
from decimal import Decimal
from sqlalchemy import select
from app.db import Session
from app.models import LocalProduct,Order,Item,now
from app.procurement_models import PurchasePlan,PurchaseOrder
from app.shipping_models import ShippingTask
from app import auth,dashboard_financials,dashboard_ads
from test_procurement import setup,plan,create,post,client
from test_shipping import body as shipping_body,post as shipping_post
from conftest import business_reader


def test_procurement_matching_multi_filters_totals_and_time_order():
 w,p=setup()
 with Session.begin() as db:
  other=LocalProduct(code='OTHER-PRODUCT',name='Another item',cost_cny=3,primary_supplier='纸品厂');db.add(other);db.flush();p2=other.id
 a=plan(w,p,10);b=plan(w,p2,90,store='DemoStoreB',country='DE',channel='sea')
 assert post('/plan-batches/merge',{'plans':[a,b]}).status_code==200
 d=client.get('/api/procurement/plans',params={'grouped':True,'q':'GM-Cup','store':'DemoStoreA,DemoStoreB','country':'UK,DE','channel':'air,sea','warehouse_id':str(w)}).json()
 assert d['summary']['quantity']==10 and Decimal(d['summary']['goods_value'])==20
 assert d['rows'][0]['visible_quantity']==10 and len(d['rows'][0]['visible_products'])==1
 assert len(d['rows'][0]['children'])==2 # Full versions still available for whole-document editing.
 create([{k:r[k] for k in ('id','revision')} for r in d['rows'][0]['children']])
 d=client.get('/api/procurement/orders',params={'grouped':True,'q':'GM-Cup','store':'DemoStoreA,DemoStoreB','channel':'air,sea','country':'UK,DE','page_size':1}).json()
 assert d['summary']['quantity']==10 and d['summary']['received']==0 and Decimal(d['summary']['goods_value'])==20
 assert len([r for r in d['rows'] if r['matched']])==1
 assert len(d['rows'])==2
 c=plan(w,p,4);e=plan(w,p,5)
 with Session.begin() as db:
  first=db.get(PurchasePlan,c['id']);second=db.get(PurchasePlan,e['id'])
  first.created_at=now()-timedelta(days=4);first.updated_at=now()
  second.created_at=now()-timedelta(days=1);second.updated_at=now()-timedelta(days=1)
 for field,expected in [('created_at',e['id']),('updated_at',c['id'])]:
  r=client.get('/api/procurement/plans',params={'status':'pending','sort_by':field,'page_size':1}).json()
  assert r['rows'][0]['id']==expected and r['summary']['quantity']==9
 assert client.get('/api/procurement/plans?channel=bad').status_code==422
 assert client.get('/api/procurement/orders?warehouse_id=1,invalid').status_code==422
 assert client.get('/api/procurement/plans?q=nonexistent').json()['summary']['quantity']==0


def test_shipping_product_match_index_and_all_page_summary():
 w,p=setup()
 with Session.begin() as db:
  item=LocalProduct(code='OTHER',name='Other');db.add(item);db.flush();p2=item.id
 for i in range(2):
  req=shipping_body(w,p,lock_inventory=False,store='DemoStoreA' if i==0 else 'DemoStoreB')
  req['items']=[{'product_id':p2,'quantity':99},{'product_id':p,'quantity':10+i}]
  result=shipping_post('',req);assert result.status_code==200,result.text
 d=client.get('/api/shipping',params={'q':'GM-Cup','store':'DemoStoreA,DemoStoreB','channel':'air,sea','country':'UK,DE','warehouse_id':str(w),'page_size':1}).json()
 assert d['total']==2 and len(d['rows'])==1
 assert d['summary']=={'documents':2,'quantity':21,'packed':0,'boxes':0}
 row=d['rows'][0];assert len(row['items'])==2 and len(row['visible_items'])==1
 assert row['visible_items'][0]['original_index']==1
 assert client.get('/api/shipping?q=does-not-exist').json()['summary']['quantity']==0
 assert client.get('/api/shipping?sort_by=bad').status_code==422


def test_multi_store_permissions_are_checked_individually(monkeypatch):
 setup()
 reader={'id':1,'username':'reader','is_admin':False,'stores':['DemoStoreA'],'default_store':'DemoStoreA',**business_reader()}
 monkeypatch.setattr(auth,'resolve_session',lambda r:reader)
 for path in ['/procurement/plans','/procurement/orders','/shipping','/dashboard/financials','/dashboard/trend','/dashboard/shell','/dashboard/store-best','/dashboard/today-best']:
  assert client.get('/api'+path,params={'store':'DemoStoreA,DemoStoreB'}).status_code==403,path


def test_home_multi_store_money_ratios_and_same_order_keys(monkeypatch):
 at=datetime(2026,12,8,12,tzinfo=timezone.utc)
 monkeypatch.setattr(dashboard_financials,'now',lambda:at)
 monkeypatch.setattr(dashboard_ads,'now',lambda:at)
 dashboard_financials.invalidate_cache()
 with Session.begin() as db:
  for index,store in enumerate(['DemoStoreA','DemoStoreB','DemoStoreC']):
   o=Order(store=store,order_id='SAME-ORDER',marketplace='UK',purchased_at=at-timedelta(hours=1),updated_at=at,status='SHIPPED',quantity=index+1,amount=100*(index+1),currency='EUR');db.add(o);db.flush()
   db.add(Item(order_pk=o.id,item_id='one',sku='SAME-SKU',asin='B0TEST0001',quantity=index+1,title='Example',amount=o.amount,currency='EUR'))
 monkeypatch.setattr(dashboard_financials,'estimate_orders',lambda db,orders,items,queue:{o.id:{'display_amount':str(o.amount),'display_currency':'EUR','gross_profit':'10' if o.store=='DemoStoreA' else '40'} for o in orders})
 d=client.get('/api/dashboard/financials',params={'store':'DemoStoreA,DemoStoreB,DemoStoreA','marketplace':'UK','currency':'EUR','period':'today'});assert d.status_code==200,d.text
 s=d.json()['summary'];assert s['units']==3 and Decimal(s['sales'])==300 and Decimal(s['estimated_profit'])==50 and Decimal(s['estimated_margin'])==Decimal('16.67')
 best=client.get('/api/dashboard/store-best',params={'store':'DemoStoreA,DemoStoreB','period':'today','marketplace':'UK'}).json()
 assert best['total']==2 and sum(r['units'] for r in best['rows'])==3
 assert client.get('/api/dashboard/shell',params={'store':'DemoStoreA,DemoStoreB'}).status_code==200
 assert client.get('/api/dashboard/trend',params={'store':'DemoStoreA,DemoStoreB'}).status_code==200


def test_plan_timestamp_migration_preserves_existing_rows():
 import importlib.util
 from pathlib import Path
 from alembic.migration import MigrationContext
 from alembic.operations import Operations
 from sqlalchemy import text
 from app.db import engine
 w,p=setup();created=plan(w,p,7)
 assert engine.url.database=='amazon_erp_test'
 path=Path(__file__).parents[1]/'migrations/versions/0067_plan_updated_at.py'
 spec=importlib.util.spec_from_file_location('plan_time_migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 with engine.begin() as conn:
  conn.execute(text('ALTER TABLE purchase_plans DROP COLUMN updated_at'))
  with Operations.context(MigrationContext.configure(conn)):module.upgrade()
 with Session.begin() as db:
  row=db.get(PurchasePlan,created['id'])
  assert row.quantity==7 and row.updated_at==row.created_at
  before=row.updated_at;row.note='timestamp verification';db.flush()
  assert row.updated_at>before


def test_shipping_hide_history_filters_rows_counts_and_all_page_totals():
 w,p=setup();ids=[]
 for quantity in [10,20,30]:
  result=shipping_post('',shipping_body(w,p,lock_inventory=False,items=[{'product_id':p,'quantity':quantity}]))
  assert result.status_code==200,result.text
  ids.append(result.json()['id'])
 path=f'/api/document-tags/shipping_plan/{ids[1]}'
 label=client.post(path,json={'historical':True,'revision':0},headers={'X-ERP-Client':'web'})
 assert label.status_code==200,label.text
 for hide,expected,total in [(True,{ids[0],ids[2]},40),(False,set(ids),60)]:
  d=client.get('/api/shipping',params={'hide_history':hide,'page_size':1,'q':'GM-Cup'}).json()
  assert d['total']==len(expected) and d['counts']['all']==len(expected) and d['counts']['pending']==len(expected)
  assert d['summary']=={'documents':len(expected),'quantity':total,'packed':0,'boxes':0}
  pages=[client.get('/api/shipping',params={'hide_history':hide,'page_size':1,'page':page}).json()['rows'][0]['id'] for page in range(1,len(expected)+1)]
  assert set(pages)==expected
 assert client.get('/api/shipping').json()['total']==3 # Existing API/MCP callers still include history.
 assert client.post(path,json={'historical':False,'revision':label.json()['revision']},headers={'X-ERP-Client':'web'}).status_code==200
 assert client.get('/api/shipping?hide_history=true').json()['summary']['quantity']==60


def test_procurement_hide_history_filters_whole_documents_summaries_and_exports():
 from io import BytesIO
 from openpyxl import load_workbook
 w,p=setup();batches=[];orders=[]
 with Session.begin() as db:
  other=LocalProduct(code='OTHER-HISTORY',name='Other history item',cost_cny=2,primary_supplier='纸品厂');db.add(other);db.flush();p2=other.id
 for quantity in [10,20,30]:
  entries=[plan(w,p,quantity)]
  if quantity==20:
   entries.append(plan(w,p2,5))
   assert post('/plan-batches/merge',{'plans':entries}).status_code==200
   entries=[{'id':r['id'],'revision':r['revision']} for r in client.get('/api/procurement/plans').json()['rows'] if r['id'] in {x['id'] for x in entries}]
  with Session() as db:batches.append(db.get(PurchasePlan,entries[0]['id']).batch_code)
  generated,_=create(entries);orders.append(generated)
 labels=[]
 for kind,key in [('purchase_plan',batches[1]),('purchase_order',orders[1][0]['id'])]:
  path=f'/api/document-tags/{kind}/{key}'
  r=client.post(path,json={'historical':True,'revision':0},headers={'X-ERP-Client':'web'})
  assert r.status_code==200,r.text
  labels.append((path,r.json()['revision']))
 for view in ['plans','orders']:
  path='/api/procurement/'+view
  for grouped in [True,False]:
   for hide,quantity,documents in [(True,40,2),(False,65,3)]:
    params={'grouped':grouped,'hide_history':hide,'page_size':1}
    r=client.get(path,params=params);assert r.status_code==200,r.text
    d=r.json();assert d['summary']['quantity']==quantity and d['summary']['documents']==documents
    assert Decimal(d['summary']['goods_value'])==quantity*2
    assert d['total']==(documents if grouped else (2 if hide else 4))
    seen=[]
    for page in range(1,d['total']+1):
     rows=client.get(path,params={**params,'page':page}).json()['rows']
     seen.extend(c['id'] for row in rows for c in (row['children'] if view=='plans' and grouped else [row]))
    assert len(set(seen))==(2 if hide else 4)
  assert client.get(path).json()['total']==4 # API default stays backwards compatible.
  assert client.get(path,params={'hide_history':True,'q':'OTHER-HISTORY'}).json()['total']==0
  for hide,quantity in [(True,40),(False,65)]:
   r=client.get('/api/procurement/export',params={'view':view,'hide_history':hide});assert r.status_code==200,r.text
   sheet=load_workbook(BytesIO(r.content),read_only=True).active
   assert sum(row[2 if view=='plans' else 7] for row in sheet.iter_rows(min_row=2,values_only=True))==quantity
 # Legacy orders without a document_number use the same canonical number as history tags.
 with Session.begin() as db:db.get(PurchaseOrder,orders[2][0]['id']).document_number=None
 r=client.post(f"/api/document-tags/purchase_order/{orders[2][0]['id']}",json={'historical':True,'revision':0},headers={'X-ERP-Client':'web'})
 assert r.status_code==200,r.text
 assert client.get('/api/procurement/orders?hide_history=true').json()['summary']['quantity']==10
 labels.append((f"/api/document-tags/purchase_order/{orders[2][0]['id']}",r.json()['revision']))
 for path,revision in labels:
  r=client.post(path,json={'historical':False,'revision':revision},headers={'X-ERP-Client':'web'});assert r.status_code==200,r.text
 for view in ['plans','orders']:
  assert client.get('/api/procurement/'+view,params={'hide_history':True}).json()['summary']['quantity']==65
