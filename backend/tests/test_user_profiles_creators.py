from io import BytesIO
from decimal import Decimal
from openpyxl import load_workbook
from sqlalchemy import select
from app.db import Session
from app.models import User
from app.procurement_models import PurchasePlan,PurchaseBatch,PurchaseDocumentPrice
from app import auth
from test_procurement import setup,plan,create,client,HEAD
from conftest import business_reader


def test_profile_roundtrip_validation_and_display_directory(monkeypatch):
 setup()
 body={'username':'alice','password':'sample-password','name':' 张三 ','email':' alice@example.com ','stores':['DemoStoreA'],'default_store':'DemoStoreA'}
 r=client.post('/api/users',json=body,headers=HEAD);assert r.status_code==200,r.text
 u=r.json();assert u['name']=='张三' and u['email']=='alice@example.com'
 body={k:v for k,v in body.items() if k not in ('username','password')};body['name']='李四'
 r=client.post(f"/api/users/{u['id']}/settings",json=body,headers=HEAD);assert r.status_code==200,r.text
 assert r.json()['username']=='alice' and r.json()['name']=='李四'
 body.pop('name');body.pop('email')
 r=client.post(f"/api/users/{u['id']}/settings",json=body,headers=HEAD);assert r.json()['name']=='李四' and r.json()['email']=='alice@example.com'
 assert client.post(f"/api/users/{u['id']}/settings",json={**body,'email':'invalid'},headers=HEAD).status_code==422
 reader={'id':u['id'],'username':'alice','is_admin':False,'stores':['DemoStoreA'],**business_reader()}
 monkeypatch.setattr(auth,'resolve_session',lambda r:reader)
 d=client.get('/api/auth/user-names');assert d.status_code==200 and d.json()=={'alice':'李四'}
 assert client.post(f"/api/users/{u['id']}/settings",json={**body,'name':'Hacked'},headers=HEAD).status_code==403


def test_creator_filters_exports_and_all_result_cost_totals():
 w,p=setup()
 with Session.begin() as db:db.add_all([User(username='alice',name='张三',email='alice@example.com',password_hash='unused',stores=['DemoStoreA'],default_store='DemoStoreA'),User(username='bob',name='李四',password_hash='unused',stores=['DemoStoreA'],default_store='DemoStoreA')])
 a=plan(w,p,10);b=plan(w,p,30)
 with Session.begin() as db:
  db.get(PurchasePlan,a['id']).created_by='alice';db.get(PurchasePlan,b['id']).created_by='bob'
 for entry in (a,b):create([entry])
 with Session.begin() as db:
  batches=list(db.scalars(select(PurchaseBatch).order_by(PurchaseBatch.created_at)))
  batches[0].actor='alice';batches[1].actor='bob'
 options=client.get('/api/procurement/options').json()
 assert list(options['filter_countries'])[:2]==['UK','DE'] and 'FR' in options['filter_countries']
 assert {u['username']:u['name'] for u in options['creators']}=={'alice':'张三','bob':'李四'}
 for view in ('plans','orders'):
  d=client.get('/api/procurement/'+view,params={'created_by':'alice','grouped':True,'page_size':1}).json()
  assert d['total']==1 and d['summary']['quantity']==10 and Decimal(d['summary']['goods_value'])==20
  assert d['rows'][0]['created_by']=='alice'
  assert client.get('/api/procurement/'+view,params={'created_by':'missing'}).json()['total']==0
  export=client.get('/api/procurement/export',params={'view':view,'created_by':'alice'});assert export.status_code==200,export.text
  sheet=load_workbook(BytesIO(export.content)).active;values=list(sheet.values);index=values[0].index('创建人')
  assert len(values)==2 and values[1][index]=='张三'
 d=client.get('/api/procurement/orders',params={'created_by':'alice','grouped':True}).json();number=d['rows'][0]['number']
 with Session.begin() as db:db.add(PurchaseDocumentPrice(document_number=number,actual_total=24,freight=3,extra_cost=2))
 s=client.get('/api/procurement/orders',params={'created_by':'alice','grouped':True}).json()['summary']
 assert Decimal(s['freight'])==3 and Decimal(s['extra_cost'])==8 and Decimal(s['actual_total'])==24


def test_profile_migration_preserves_existing_user():
 import importlib.util
 from pathlib import Path
 from sqlalchemy import text
 from alembic.migration import MigrationContext
 from alembic.operations import Operations
 from app.db import engine
 assert engine.url.database=='amazon_erp_test'
 with Session.begin() as db:db.add(User(username='legacy',password_hash='unchanged',stores=['DemoStoreA'],default_store='DemoStoreA'))
 spec=importlib.util.spec_from_file_location('user_profile_migration',Path(__file__).parents[1]/'migrations/versions/0068_user_profile.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 with engine.begin() as conn:
  conn.execute(text('ALTER TABLE users DROP COLUMN name, DROP COLUMN email'))
  with Operations.context(MigrationContext.configure(conn)):module.upgrade()
 with Session() as db:
  user=db.scalar(select(User).where(User.username=='legacy'))
  assert user.name=='' and user.email=='' and user.password_hash=='unchanged' and user.stores==['DemoStoreA']
