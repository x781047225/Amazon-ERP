from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
from unittest.mock import patch
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import select,text
from app.main import app
from app.db import Session,engine
from app.models import LocalProduct,ProductLink,Listing
from app.warehouse_models import Warehouse,StockLot
from app import auth
from app.settings import MARKETS
from test_listing import seed,payload

client=TestClient(app)
HEAD={'X-ERP-Client':'web'}
def create(name,store=None):
 r=client.post('/api/warehouse/warehouses',json={'name':name,'manager':'Manager','store':store},headers=HEAD)
 assert r.status_code==200,r.text
 return r.json()['id']
def test_warehouse_binding_optional_edit_clear_and_validation():
 unbound=create('Unbound');bound=create('Bound','DemoStoreA')
 data=client.get('/api/warehouse/options').json()['warehouses']
 assert {w['id']:w['store'] for w in data}=={unbound:None,bound:'DemoStoreA'}
 path=f'/api/settings/warehouses/{bound}'
 # Old callers that do not know the new field must preserve the binding.
 assert client.post(path,json={'name':'Renamed','manager':'Manager'},headers=HEAD).status_code==200
 with Session() as db:assert db.get(Warehouse,bound).store=='DemoStoreA'
 assert client.post(path,json={'name':'Renamed','manager':'Manager','store':'DemoStoreB'},headers=HEAD).status_code==200
 with Session() as db:assert db.get(Warehouse,bound).store=='DemoStoreB'
 assert client.post(path,json={'name':'Renamed','manager':'Manager','store':''},headers=HEAD).status_code==200
 with Session() as db:assert db.get(Warehouse,bound).store is None
 assert client.post(path,json={'name':'Renamed','manager':'Manager','store':'Unknown'},headers=HEAD).status_code==403
 assert client.post('/api/warehouse/warehouses',json={'name':'Bad','manager':'Manager','store':'Unknown'},headers=HEAD).status_code==403


def setup_stock():
 a=seed();b=seed(store='DemoStoreB');c=seed(store='DemoStoreC')
 uk_data=payload(sku='UK-SKU');uk_data['summaries'][0]['marketplaceId']=MARKETS['UK'];uk=seed(uk_data,market='UK')
 unlinked=seed(payload(sku='UNLINKED'));empty=seed(payload(sku='EMPTY'))
 w1=create('A-one','DemoStoreA');w2=create('A-two','DemoStoreA');wb=create('B','DemoStoreB');wu=create('Unbound')
 with Session.begin() as db:
  p=LocalProduct(code='PRODUCT',name='Product',cost_cny=1);p2=LocalProduct(code='EMPTY',name='Empty',cost_cny=1);db.add_all([p,p2]);db.flush()
  for lid in [a,b,c,uk]:db.add(ProductLink(listing_pk=lid,product_id=p.id,actor='test'))
  db.add(ProductLink(listing_pk=empty,product_id=p2.id,actor='test'))
  for wid,quantity,locked,pending,source in [(w1,10,3,0,'manual'),(w1,5,0,0,'manual'),(w2,4,1,0,'manual'),(wb,90,0,0,'manual'),(wu,80,0,0,'manual'),(w1,0,0,50,'purchase_pending')]:
   db.add(StockLot(warehouse_id=wid,product_id=p.id,quantity=quantity,locked=locked,pending=pending,unit_cost=1,source=source))
 return a,b,c,uk,unlinked,empty,w1,w2,wb


def test_listing_stock_store_product_and_warehouse_scope(monkeypatch):
 a,b,c,uk,unlinked,empty,w1,w2,wb=setup_stock()
 with patch('app.listing_amazon.get_json') as remote:
  response=client.get('/api/listings',params={'page_size':100});assert response.status_code==200,response.text
  rows={r['id']:r for r in response.json()['listings']}
  assert rows[a]['local_inventory']['available']==15
  assert rows[uk]['local_inventory']['available']==15 # Shared stock, not allocated again by marketplace.
  assert rows[b]['local_inventory']['available']==90
  assert rows[c]['local_inventory']['reason']=='no_accessible_warehouse'
  assert rows[unlinked]['local_inventory']['available'] is None
  assert rows[unlinked]['local_inventory']['reason']=='unlinked_product'
  assert rows[empty]['local_inventory']['available']==0
  assert [w['available'] for w in rows[a]['local_inventory']['warehouses']]==[12,3]
  assert client.get(f'/api/listings/{a}').json()['local_inventory']['available']==15
  remote.assert_not_called()
 stock=client.get('/api/warehouse/stock',params={'warehouse_id':w1}).json()['rows']
 assert stock[0]['store']=='DemoStoreA' and stock[0]['available']==12
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':1,'username':'reader','is_admin':False,'permissions':['listing.view'],'warehouse_ids':[w2],'stores':['DemoStoreA'],'current_store':'DemoStoreA'})
 response=client.get('/api/listings');assert response.status_code==200,response.text
 rows={r['id']:r for r in response.json()['listings']}
 assert b not in rows and c not in rows
 assert rows[a]['local_inventory']['available']==3
 assert [w['id'] for w in rows[a]['local_inventory']['warehouses']]==[w2]
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':1,'username':'reader','is_admin':False,'permissions':['listing.view'],'warehouse_ids':[],'stores':['DemoStoreA'],'current_store':'DemoStoreA'})
 assert client.get(f'/api/listings/{a}').json()['local_inventory']['available'] is None


def test_warehouse_binding_requires_both_operation_and_store_permission(monkeypatch):
 w=create('Assigned','DemoStoreA')
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':1,'username':'operator','is_admin':False,'permissions':['settings.view','settings.warehouses.view','settings.warehouses.operate'],'warehouse_ids':[w],'stores':['DemoStoreA'],'current_store':'DemoStoreA'})
 path=f'/api/settings/warehouses/{w}'
 assert client.post(path,json={'name':'Assigned','manager':'Manager','store':'DemoStoreB'},headers=HEAD).status_code==403
 assert client.post(path,json={'name':'Assigned','manager':'Manager','store':'DemoStoreA'},headers=HEAD).status_code==200
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':1,'username':'reader','is_admin':False,'permissions':['settings.view','settings.warehouses.view'],'warehouse_ids':[w],'stores':['DemoStoreA'],'current_store':'DemoStoreA'})
 assert client.post(path,json={'name':'Assigned','manager':'Manager','store':''},headers=HEAD).status_code==403


def test_warehouse_store_migration_preserves_existing_warehouse():
 wid=create('Legacy')
 spec=spec_from_file_location('warehouse_store_migration',Path(__file__).resolve().parents[1]/'migrations/versions/0063_warehouse_store.py')
 migration=module_from_spec(spec);spec.loader.exec_module(migration)
 assert engine.url.database=='amazon_erp_test'
 with engine.begin() as connection:
  migration.op=Operations(MigrationContext.configure(connection))
  migration.downgrade()
  assert connection.scalar(text('SELECT name FROM local_warehouses WHERE id=:id'),{'id':wid})=='Legacy'
  migration.upgrade()
  assert connection.scalar(text('SELECT store FROM local_warehouses WHERE id=:id'),{'id':wid}) is None
