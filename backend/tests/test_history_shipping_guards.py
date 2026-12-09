"""History is archival: packing cannot be rewritten and shipments cannot be recreated."""
import pytest
from sqlalchemy import select,func
from app.db import Session
from app.models import now
from app.shipping_models import ShippingTask,ShippingPacking
from app.sta_models import StaTask
from app import sta_worker as worker
from test_shipping import setup,listing,body,post,get,filled,upload
from test_sta import client,HEAD,ADDRESS,request,fixture_task,action,task


def mark(pk):
 r=client.post(f'/api/document-tags/shipping_plan/{pk}',json={'historical':True,'revision':0},headers=HEAD)
 assert r.status_code==200,r.text


@pytest.mark.parametrize('reason',['historical','outbound','fba'])
def test_reject_new_shipment_from_ineligible_plan(reason):
 w,p=setup();l=listing(p);pk=post('',body(w,p,l)).json()['id'];upload(pk,filled(pk),True)
 if reason=='historical':mark(pk)
 else:
  with Session.begin() as db:
   row=db.get(ShippingTask,pk)
   if reason=='outbound':row.outbound_at=now()
   else:row.source_refs={**row.source_refs,'historical_fba_id':'FBA-EXISTING'}
 response=request(f'/from-shipping/{pk}',{'name':'Do not create','sourceAddress':ADDRESS})
 assert response.status_code==409,response.text
 with Session() as db:assert db.scalar(select(func.count()).select_from(StaTask))==0


def test_historical_packing_edit_delete_upload_rejected():
 w,p=setup();l=listing(p);pk=post('',body(w,p,l)).json()['id'];upload(pk,filled(pk),True);mark(pk)
 before=get(pk)
 with Session() as db:packing=db.get(ShippingPacking,before['packing_id']);boxes=packing.detail['boxes'];content=packing.content
 boxes=[{**{k:b[k] for k in ('weight_kg','length_cm','width_cm','height_cm')},'items':[{'sku':i['sku'],'quantity':i['quantity']} for i in b['items']]} for b in boxes]
 for path,payload in [('packing-edit',{'boxes':boxes}),('packing-delete',{}),('repack',{})]:
  r=post(f'/{pk}/{path}',{'revision':before['revision'],**payload})
  assert r.status_code==409 and '历史' in r.text,r.text
 assert upload(pk,filled(pk),True).status_code==409
 after=get(pk);assert after['revision']==before['revision'] and after['packing_id']==before['packing_id']
 with Session() as db:assert db.get(ShippingPacking,before['packing_id']).content==content


def test_existing_draft_and_queued_creation_recheck_history(monkeypatch):
 pk,tid=fixture_task();mark(pk)
 assert action(tid,'create').status_code==409
 with Session.begin() as db:
  row=db.get(StaTask,tid);row.status='queued';row.command={'action':'create','payload':{}}
 monkeypatch.setattr(worker,'call',lambda *a,**k:pytest.fail('History must not call Amazon'))
 worker.run(tid)
 result=task(tid)
 assert result['status']=='failed' and '历史' in result['error'] and not result['inbound_plan_id']
