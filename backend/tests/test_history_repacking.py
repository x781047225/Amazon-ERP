"""Historical correction is versioned and scoped; no inventory/STA writes."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from uuid import uuid4
import pytest
from sqlalchemy import select,func
from app.db import Session
from app.models import AccessAudit,User,now
from app.access_models import Role
from app.permissions import normalize,token_route
from app.shipping_models import ShippingTask,ShippingPacking
from app.sta_models import StaTask
from app.shipping_files import parse_packing
from test_mcp_history_labels import seed,read,mark
from test_history_metadata import create_shipping,stock_snapshot
from test_mcp_products import call,rpc
from test_rbac_tokens import real_auth


def box(q,weight=2):return {'weight_kg':weight,'length_cm':20,'width_cm':30,'height_cm':40,'items':[{'sku':'HIST-SKU','quantity':q}]}
def fixture():
 c,ids,_,pid,_=seed();pk,_=create_shipping(c,ids[3][0],pid)
 with Session.begin() as db:
  t=db.get(ShippingTask,pk);t.items=[{**i,'sku':'HIST-SKU','fnsku':'X000HIST01'} for i in t.items]
 d=call(c,'shipping_plan_detail',{'id':pk})
 created=call(c,'historical_packing_create',{'body':{'request_id':str(uuid4()),'store':'DemoStoreA','fba_shipment_id':'FBA-HIST-001','plan_revision':d['revision'],'created_at':'2023-11-10T08:00:00+08:00','note':'original note','boxes':[box(10)]}})
 body={'request_id':str(uuid4()),'plan_id':pk,'plan_revision':created['plan_revision'],'packing_id':created['packing_id'],'reason':'Correct imported carton distribution','boxes':[box(6),box(4,3)]}
 return c,ids,body

def repack(c,b,ok=True):return call(c,'historical_packing_repack',{'body':b},ok=ok)
def count(pk):
 with Session() as db:return db.scalar(select(func.count()).select_from(ShippingPacking).where(ShippingPacking.task_id==pk))


def test_replace_snapshot_and_retry_preserve_original_and_inventory():
 c,_,b=fixture();pk=b['plan_id'];stock=stock_snapshot();before=call(c,'shipping_plan_detail',{'id':pk})
 with Session() as db:original=db.get(ShippingPacking,b['packing_id']);raw=original.content;original_detail=deepcopy(original.detail);created_at=original.created_at
 assert token_route('POST','/api/shipping/history-packing/replace')
 tools={t['name']:t for t in rpc(c,'tools/list')['result']['tools']};assert 'historical_packing_repack' in tools
 schema=tools['historical_packing_repack']['inputSchema']['properties']['body']
 assert {'request_id','plan_id','plan_revision','packing_id','reason','boxes'}<=set(schema['required'])
 result=repack(c,b);after=call(c,'shipping_plan_detail',{'id':pk})
 assert result['previous_packing_id']==b['packing_id'] and result['packing_id']!=b['packing_id']
 assert after['boxes']==2 and after['packed']==10 and after['revision']==before['revision']+1
 assert after['items']==before['items'] and after['historical_fba_id']==before['historical_fba_id']
 for key in ['created_at','ship_date','source','lock_inventory','outbound_at','number']:assert before[key]==after[key]
 assert len(after['packing_history'])==2 and read(c,'packing_list',result['packing_id'])['historical']
 assert repack(c,b)=={**result,'replayed':True} and count(pk)==2
 assert 'detail' in repack(c,{**b,'reason':'Different payload'},False)
 with Session() as db:
  old=db.get(ShippingPacking,b['packing_id']);new=db.get(ShippingPacking,result['packing_id']);t=db.get(ShippingTask,pk)
  assert old.content==raw and old.detail==original_detail and old.created_at==created_at==new.created_at
  assert new.detail['note']=='original note' and parse_packing(new.content,t.items,after['number'])['packed']==10
  audit=db.scalar(select(AccessAudit).where(AccessAudit.action=='shipping_historical_repack',AccessAudit.target==str(pk)))
  assert audit.actor=='member' and audit.detail['reason']==b['reason'] and audit.detail['before']==original_detail
  assert audit.created_at>new.created_at and audit.detail['after']==new.detail
  assert db.scalar(select(func.count()).select_from(StaTask))==0
 assert stock_snapshot()==stock


def test_partial_repacking_and_explicit_time_note_concurrent_retry():
 c,_,b=fixture();b.update(boxes=[box(7)],created_at='2023-11-11T00:00:00Z',note='corrected')
 with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(lambda _:repack(c,b),range(3)))
 assert len({r['packing_id'] for r in results})==1 and sum(not r['replayed'] for r in results)==1
 assert count(b['plan_id'])==2
 d=call(c,'shipping_plan_detail',{'id':b['plan_id']});assert d['status']=='packing' and d['packing']['remaining']==3
 with Session() as db:
  p=db.get(ShippingPacking,d['packing_id']);assert p.created_at==datetime.fromisoformat(b['created_at']) and p.detail['note']=='corrected'
 # A second correction is allowed; replay of the first cannot restore its obsolete pointer.
 newer={**b,'request_id':str(uuid4()),'packing_id':d['packing_id'],'plan_revision':d['revision'],'boxes':[box(10)]}
 second=repack(c,newer);assert repack(c,b)['replayed']
 assert call(c,'shipping_plan_detail',{'id':b['plan_id']})['packing_id']==second['packing_id']
 assert 'detail' in repack(c,{**b,'request_id':str(uuid4())},False)


@pytest.mark.parametrize('change',[{'plan_revision':999},{'packing_id':999},{'boxes':[box(11)]},{'boxes':[box(0)]},{'boxes':[{**box(1),'items':[{'sku':'OTHER','quantity':1}]}]},{'boxes':[{**box(1),'items':[{'sku':'HIST-SKU','quantity':1}]*2}]}])
def test_invalid_replacement_is_atomic(change):
 c,_,b=fixture();stock=stock_snapshot();before=call(c,'shipping_plan_detail',{'id':b['plan_id']})
 assert 'detail' in repack(c,{**b,**change},False)
 after=call(c,'shipping_plan_detail',{'id':b['plan_id']})
 assert before==after and count(b['plan_id'])==1 and stock_snapshot()==stock


@pytest.mark.parametrize('guard',['normal','lock','reserved','outbound','sta','missing'])
def test_business_guards(guard):
 c,_,b=fixture();pk=b['plan_id']
 if guard=='normal':
  label=read(c,'shipping_plan',pk);mark(c,'shipping_plan',pk,False,label['revision'])
 else:
  with Session.begin() as db:
   t=db.get(ShippingTask,pk)
   if guard=='lock':t.lock_inventory=True
   if guard=='reserved':t.reservations=[{'product_id':1,'quantity':1}]
   if guard=='outbound':t.outbound_at=now()
   if guard=='missing':t.packing_id=None
   if guard=='sta':db.add(StaTask(id=str(uuid4()),shipping_id=pk,store=t.store,country=t.country,name='Test',mode='standard',snapshot={},form={},actor='seed'))
 assert 'detail' in repack(c,b,False) and count(pk)==1


def test_permissions_schema_validation_and_replay_access():
 c,ids,b=fixture()
 for patch in [{'reason':'   '},{'boxes':[]},{'created_at':'2023-11-10'},{'unknown':1}]:
  response=c.post('/api/shipping/history-packing/replace',json={**b,**patch});assert response.status_code==422
 with Session.begin() as db:db.get(Role,ids[1]).permissions=normalize(['shipping.view'])
 assert 'historical_packing_repack' not in {t['name'] for t in rpc(c,'tools/list')['result']['tools']}
 assert c.post('/api/shipping/history-packing/replace',json=b).status_code==403
 with Session.begin() as db:db.get(Role,ids[1]).permissions=normalize(['shipping.operate'])
 repack(c,b)
 with Session.begin() as db:db.get(User,ids[0]).stores=['DemoStoreB']
 assert 'detail' in repack(c,b,False)
 assert 'detail' in repack(c,{**b,'request_id':str(uuid4())},False)
 assert count(b['plan_id'])==2
