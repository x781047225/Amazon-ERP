from datetime import datetime,timedelta,timezone
import pytest
from app.db import Session
from app.procurement_models import PurchasePlan,PurchaseOrder
from app.shipping_models import ShippingTask
from test_procurement import setup,plan,create,client
from test_shipping import body,post

@pytest.mark.parametrize('grouped',[False,True])
def test_purchase_time_sort_both_directions_and_page_totals(grouped):
 w,p=setup();plans=[];orders=[];at=datetime(2026,12,10,tzinfo=timezone.utc)
 for n in range(3):
  record=plan(w,p,n+1);plans.append(record['id']);generated,_=create([record]);orders.append(generated[0]['id'])
 with Session.begin() as db:
  for model,ids in [(PurchasePlan,plans),(PurchaseOrder,orders)]:
   for n,pk in enumerate(ids):
    row=db.get(model,pk);row.created_at=at+timedelta(days=n);row.updated_at=at+timedelta(days=3-n)
 for view,ids in [('plans',plans),('orders',orders)]:
  for field in ['created_at','updated_at']:
   for direction in ['asc','desc']:
    expected=ids if (field=='created_at')==(direction=='asc') else list(reversed(ids))
    found=[]
    for page in range(1,4):
     r=client.get('/api/procurement/'+view,params={'grouped':grouped,'sort_by':field,'sort_order':direction,'page_size':1,'page':page})
     assert r.status_code==200,r.text
     d=r.json();row=d['rows'][0];found.append(row['children'][0]['id'] if grouped and view=='plans' else row['id'])
     assert d['total']==3 and d['summary']['quantity']==6
    assert found==expected
  assert client.get('/api/procurement/'+view+'?sort_order=invalid').status_code==422


def test_shipping_time_sort_both_directions_and_page_totals():
 w,p=setup();ids=[];at=datetime(2026,12,10,tzinfo=timezone.utc)
 for n in range(3):
  r=post('',body(w,p,lock_inventory=False,items=[{'product_id':p,'quantity':n+1}]));assert r.status_code==200,r.text;ids.append(r.json()['id'])
 with Session.begin() as db:
  for n,pk in enumerate(ids):
   row=db.get(ShippingTask,pk);row.created_at=at+timedelta(days=n);row.updated_at=at+timedelta(days=3-n)
 for field in ['created_at','updated_at']:
  for direction in ['asc','desc']:
   expected=ids if (field=='created_at')==(direction=='asc') else list(reversed(ids))
   found=[]
   for page in range(1,4):
    r=client.get('/api/shipping',params={'sort_by':field,'sort_order':direction,'page_size':1,'page':page});assert r.status_code==200,r.text
    d=r.json();found.append(d['rows'][0]['id']);assert d['total']==3 and d['summary']['quantity']==6
   assert found==expected
 assert client.get('/api/shipping?sort_order=invalid').status_code==422
