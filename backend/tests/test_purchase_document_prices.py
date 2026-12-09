from uuid import uuid4
from decimal import Decimal
from sqlalchemy import select,func
from test_procurement import client,post,setup,plan,create,get_order,edit,stock
from test_procurement_enhancements import document
from app.db import Session
from app.models import LocalProduct
from app.procurement_models import PurchaseDocumentPrice,PurchaseEvent

def listing(**params):
 r=client.get('/api/procurement/orders',params={'grouped':True,**params});assert r.status_code==200,r.text;return r.json()

def save(rows,**fields):
 b=document(rows[0],**fields);b['orders']=[{k:r[k] for k in ('id','revision','status','quantity','received','unit_cost','extra_cost')} for r in rows]
 return post(f"/orders/{rows[0]['id']}/document",b),b

def test_discount_fees_and_price_after_receipt_do_not_change_stock():
 w,p=setup();o=create([plan(w,p,10)])[0][0]
 assert get_order()['actual_total'] is None
 assert post(f"/orders/{o['id']}",edit(o,status='arrived',received=10)).status_code==200
 before=stock();o=get_order()
 r,b=save([o],freight='3.50',extra_cost='1.25',actual_total='22.00');assert r.status_code==200,r.text
 assert post(f"/orders/{o['id']}/document",b).json()['replayed']
 data=listing();row=data['rows'][0]
 assert Decimal(row['unit_cost'])==2 and row['received']==10 and Decimal(row['extra_cost'])==0
 assert Decimal(row['document_extra_cost'])==Decimal('1.25') and Decimal(row['freight'])==Decimal('3.50')
 assert Decimal(row['actual_total'])==22 and Decimal(data['summary']['calculated_total'])==Decimal('24.75')
 assert stock()==before
 b['request_id']=str(uuid4());b['actual_total']='1';assert post(f"/orders/{o['id']}/document",b).status_code==409
 assert save([get_order()])[0].status_code==200
 assert Decimal(get_order()['actual_total'])==22
 assert save([get_order()],actual_total=0)[0].status_code==200
 assert listing()['summary']['priced_documents']==1 and Decimal(get_order()['actual_total'])==0
 assert save([get_order()],actual_total=None)[0].status_code==200
 assert listing()['summary']['unpriced_documents']==1 and get_order()['actual_total'] is None
 with Session() as db:assert db.scalar(select(func.count()).select_from(PurchaseEvent).where(PurchaseEvent.kind=='price_updated'))==3

def test_summary_all_pages_complete_documents_filters_and_deleted():
 w,p=setup()
 with Session.begin() as db:
  product=LocalProduct(code='SECOND-ITEM',name='Second product',cost_cny=3,primary_supplier='纸品厂');db.add(product);db.flush();pid=product.id
 create([plan(w,p,10),plan(w,pid,5)])
 first=listing()['rows'];assert len(first)==2
 assert save(first,actual_total='25',freight='5',extra_cost='2')[0].status_code==200
 create([plan(w,p,7,store='DemoStoreB')])
 a=listing(page=1,page_size=1);b=listing(page=2,page_size=1)
 assert a['summary']==b['summary']
 assert a['summary']['documents']==2 and a['summary']['priced_documents']==1
 assert Decimal(a['summary']['calculated_total'])==57 and Decimal(a['summary']['actual_total'])==25
 filtered=listing(q='SECOND-ITEM',page_size=1)
 assert len(filtered['rows'])==2 and Decimal(filtered['summary']['calculated_total'])==37
 assert listing(store='DemoStoreB')['summary']['documents']==1
 assert listing(q='no-matching-document')['summary']['documents']==0
 rows=a['rows'];r=post(f"/flow/orders/{rows[0]['id']}/delete",{'items':[{'id':x['id'],'revision':x['revision']} for x in rows]});assert r.status_code==200,r.text
 assert listing()['summary']['documents']==1
 rows=listing()['rows'];deleted=rows.pop();assert post(f"/flow/orders/{deleted['id']}/line-delete",{'id':deleted['id'],'revision':deleted['revision']}).status_code==200
 assert save(rows,actual_total='19')[0].status_code==200
 assert Decimal(listing()['summary']['actual_total'])==19

def test_invalid_amounts_and_legacy_fee_transfer():
 w,p=setup();create([plan(w,p)])
 for field,value in [('actual_total','-1'),('actual_total','1.234'),('actual_total','NaN'),('freight',-1),('extra_cost',-1)]:
  r,_=save([get_order()],**{field:value});assert r.status_code==422,r.text
 assert Decimal(listing()['summary']['calculated_total'])==26
 r,_=save([get_order()],extra_cost=6,freight=2);assert r.status_code==200,r.text
 assert Decimal(get_order()['extra_cost'])==0 and Decimal(get_order()['document_extra_cost'])==6
 assert Decimal(listing()['summary']['calculated_total'])==28

def test_summary_respects_store_permissions(monkeypatch):
 from app import auth
 from conftest import business_reader
 w,p=setup();create([plan(w,p,2,store='DemoStoreA')]);create([plan(w,p,4,store='DemoStoreB')])
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'username':'reader','is_admin':False,'stores':['DemoStoreA'],'default_store':'DemoStoreA','current_store':'DemoStoreA',**business_reader()})
 data=listing();assert data['total']==1 and data['summary']['documents']==1 and Decimal(data['summary']['calculated_total'])==10
 assert client.get('/api/procurement/orders',params={'grouped':True,'store':'DemoStoreB'}).status_code==403
 r,_=save(data['rows'],actual_total=1);assert r.status_code==403

def test_migration_preserves_totals_and_defaults_without_filling_actual_price():
 import importlib.util
 from pathlib import Path
 from alembic.migration import MigrationContext
 from alembic.operations import Operations
 from app.db import engine
 w,p=setup();create([plan(w,p,10)])
 assert engine.url.database=='amazon_erp_test'
 path=Path(__file__).parents[1]/'migrations/versions/0066_purchase_document_price.py'
 spec=importlib.util.spec_from_file_location('purchase_price_migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 with engine.begin() as conn:
  PurchaseDocumentPrice.__table__.drop(conn)
  with Operations.context(MigrationContext.configure(conn)):module.upgrade()
 assert Decimal(listing()['summary']['calculated_total'])==26
 o=get_order();assert Decimal(o['extra_cost'])==0 and Decimal(o['document_extra_cost'])==6 and o['actual_total'] is None
 with engine.begin() as conn:
  with Operations.context(MigrationContext.configure(conn)):module.downgrade()
  PurchaseDocumentPrice.__table__.create(conn)
 assert Decimal(get_order()['extra_cost'])==6
