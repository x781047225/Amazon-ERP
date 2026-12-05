from importlib.util import module_from_spec,spec_from_file_location
from pathlib import Path
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from sqlalchemy import select,func,text
from app.db import Session,engine
from app import auth
from app.shipping import region
from app.shipping_destinations import COUNTRIES,CHANNELS
from app.settings import ORDER_MARKETS
from app.shipping_models import ShippingTask
from app.warehouse_models import Warehouse
from test_shipping import setup,body,post,get,client,listing
from test_shipping_import import body as upload_body,preview,commit


def test_catalogue_order_and_warehouse_bindings():
 w,p=setup()
 with Session.begin() as db:db.get(Warehouse,w).store='DemoStoreA'
 d=client.get('/api/shipping/options').json()
 assert list(d['countries'])[:2]==['UK','DE'] and set(d['countries'])==set(ORDER_MARKETS)
 assert list(d['countries'].values())==['英国','德国','法国','意大利','西班牙','荷兰','比利时','波兰','瑞典','爱尔兰','阿联酋','沙特阿拉伯']
 assert not {'US','CN','JP','AU','ZA','BR'}&set(d['countries'])
 assert list(d['channels'].values())==['空派','卡航','铁路','海运']
 assert next(v for v in d['warehouses'] if v['id']==w)['store']=='DemoStoreA'
 assert region('UK')=='UK' and region('DE')=='EU'
 with pytest.raises(HTTPException):region('US')


def test_required_destination_create_edit_and_import():
 w,p=setup();l=listing(p)
 for field in ['country','channel']:
  for value in ['', ' ', 'invalid', None]+(['US','CN'] if field=='country' else []):
   b=body(w,p,l,lock_inventory=False);b[field]=value
   assert post('',b).status_code==422
   b=upload_body(w);b[field]=value
   assert post('/import-plan',b).status_code==422
  b=body(w,p,l,lock_inventory=False);del b[field]
  assert post('',b).status_code==422
 with Session() as db:assert db.scalar(select(func.count()).select_from(ShippingTask))==0
 result=post('',body(w,p,l,lock_inventory=False));assert result.status_code==200,result.text
 pk=result.json()['id'];before=get(pk)
 for field in ['country','channel']:
  b=body(w,p,l,revision=before['revision'],lock_inventory=False);b[field]=''
  assert post(f'/{pk}/change',b).status_code==422
 assert get(pk)['revision']==before['revision']


def test_rail_create_edit_import_and_foreign_country():
 w,p=setup();l=listing(p)
 r=post('',body(w,p,country='AE',channel='rail',lock_inventory=False));assert r.status_code==200,r.text
 pk=r.json()['id'];assert '阿联酋-铁路' in get(pk)['title']
 r=post(f'/{pk}/change',body(w,p,revision=get(pk)['revision'],country='SA',channel='truck',lock_inventory=False));assert r.status_code==200,r.text
 assert '沙特阿拉伯-卡航' in get(pk)['title']
 b=upload_body(w,channel='rail');d=preview(b);r=commit(b,d);assert r.status_code==200,r.text
 assert get(r.json()['id'])['channel']=='rail'


def test_filter_unions_counts_pagination_and_scope(monkeypatch):
 w,p=setup()
 with Session.begin() as db:
  other=Warehouse(name='Other',manager='Test',store='DemoStoreA');db.add(other);db.flush();w2=other.id
 for country,channel,wid,store in [('UK','air',w,'DemoStoreA'),('DE','rail',w2,'DemoStoreA'),('AE','sea',w,'DemoStoreA'),('DE','truck',w2,'DemoStoreB')]:
  r=post('',body(wid,p,country=country,channel=channel,store=store,lock_inventory=False));assert r.status_code==200,r.text
 params={'store':'DemoStoreA','country':'GB,DE','channel':'air,rail,rail','warehouse_id':f'{w},{w2}','page_size':1}
 r=client.get('/api/shipping',params=params);assert r.status_code==200,r.text
 assert r.json()['total']==2 and r.json()['counts']['all']==2 and len(r.json()['rows'])==1
 params['page']=2;assert client.get('/api/shipping',params=params).json()['rows'][0]['id']!=r.json()['rows'][0]['id']
 assert client.get('/api/shipping',params={'warehouse_id':w}).json()['total']==2
 assert client.get('/api/shipping',params={'country':','.join(COUNTRIES)}).json()['total']==4
 for params in [{'channel':'sea,invalid'},{'warehouse_id':'1,bad'},{'warehouse_id':'-1'},{'warehouse_id':'2147483648'},{'country':'UK,invalid'}]:
  assert client.get('/api/shipping',params=params).status_code==422
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':1,'username':'reader','is_admin':False,'permissions':['shipping.view'],'warehouse_ids':[w],'stores':['DemoStoreA']})
 assert client.get('/api/shipping',params={'warehouse_id':f'{w},{w2}'}).status_code==403
 r=client.get('/api/shipping');assert r.status_code==200,r.text
 assert {row['warehouse_id'] for row in r.json()['rows']}=={w}
 assert {row['store'] for row in r.json()['rows']}=={'DemoStoreA'}
 assert [v['id'] for v in client.get('/api/shipping/options').json()['warehouses']]==[w]


def test_rail_migration_preserves_existing_plans():
 w,p=setup();pk=post('',body(w,p,lock_inventory=False)).json()['id']
 spec=spec_from_file_location('rail_migration',Path(__file__).resolve().parents[1]/'migrations/versions/0064_shipping_rail.py')
 migration=module_from_spec(spec);spec.loader.exec_module(migration)
 assert engine.url.database=='amazon_erp_test'
 with engine.begin() as connection:
  migration.op=Operations(MigrationContext.configure(connection));migration.downgrade();migration.upgrade()
  assert connection.scalar(text('SELECT channel FROM shipping_tasks WHERE id=:id'),{'id':pk})=='sea'
 r=post('',body(w,p,channel='rail',lock_inventory=False));assert r.status_code==200,r.text
 with engine.begin() as connection:
  migration.op=Operations(MigrationContext.configure(connection))
  with pytest.raises(RuntimeError,match='Rail shipping plans exist'):migration.downgrade()
