from copy import deepcopy
from uuid import uuid4
import pytest
from sqlalchemy import select
from app.db import Session
from app.models import AccessAudit,now
from app.shipping_models import ShippingTask,ShippingPacking
from app.sta_models import StaTask
from test_history_repacking import fixture,box
from test_history_metadata import stock_snapshot
from test_mcp_products import call
from test_rbac_tokens import real_auth

def request(b):return {'id':b['plan_id'],'body':{'request_id':str(uuid4()),'revision':b['plan_revision'],'packing_id':b['packing_id'],'reason':'Wrong imported packing'}}

def test_delete_historical_packing_preserves_file_stock_and_allows_reimport():
 c,_,b=fixture();args=request(b);before=call(c,'shipping_plan_detail',{'id':b['plan_id']});stock=stock_snapshot()
 with Session() as db:
  old=db.get(ShippingPacking,b['packing_id']);raw=old.content;detail=deepcopy(old.detail)
 result=call(c,'shipping_packing_delete',args)
 after=call(c,'shipping_plan_detail',{'id':b['plan_id']})
 assert after['packing_id'] is None and after['status']=='pending' and after['revision']==before['revision']+1
 assert after['historical_fba_id']==before['historical_fba_id'] and after['quantity']==before['quantity']
 assert call(c,'shipping_packing_delete',args)=={**result,'replayed':True}
 with Session() as db:
  old=db.get(ShippingPacking,b['packing_id']);assert old.content==raw and old.detail==detail
  event=db.scalar(select(AccessAudit).where(AccessAudit.action=='shipping_repack',AccessAudit.target==str(b['plan_id'])))
  assert event.detail['reason']==args['body']['reason'] and event.detail['before']['packing_id']==old.id and event.actor=='member'
 assert stock_snapshot()==stock
 created=call(c,'historical_packing_create',{'body':{'request_id':str(uuid4()),'store':'DemoStoreA','fba_shipment_id':before['historical_fba_id'],'plan_revision':after['revision'],'created_at':before['created_at'],'boxes':[box(6),box(4)]}})
 assert created['packing_id']!=b['packing_id']
 assert call(c,'shipping_packing_delete',args)['replayed']
 assert call(c,'shipping_plan_detail',{'id':b['plan_id']})['packing_id']==created['packing_id']
 assert stock_snapshot()==stock

@pytest.mark.parametrize('guard',['lock','reserved','outbound','sta','revision','packing'])
def test_delete_guards_are_atomic(guard):
 c,_,b=fixture();args=request(b)
 if guard=='revision':args['body']['revision']+=1
 elif guard=='packing':args['body']['packing_id']+=1
 else:
  with Session.begin() as db:
   row=db.get(ShippingTask,b['plan_id'])
   if guard=='lock':row.lock_inventory=True
   if guard=='reserved':row.reservations=[{'product_id':1,'quantity':1}]
   if guard=='outbound':row.outbound_at=now()
   if guard=='sta':db.add(StaTask(id=str(uuid4()),shipping_id=row.id,store=row.store,country=row.country,name='Test',mode='standard',snapshot={},form={},actor='seed'))
 assert 'detail' in call(c,'shipping_packing_delete',args,ok=False)
 with Session() as db:assert db.get(ShippingTask,b['plan_id']).packing_id==b['packing_id']
