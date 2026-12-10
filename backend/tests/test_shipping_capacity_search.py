from datetime import datetime,timezone
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
import pytest
from openpyxl import Workbook
from pydantic import ValidationError
from app import shipping
from app.db import Session
from app.shipping_models import ShippingTask
from app.sta_models import StaTask
from app.shipping import TaskBody,PackedBox,PackingEdit
from app.history_packing import HistoricalPacking,HistoricalRepacking
from app.shipping_files import packing_from_boxes,parse_packing
from app.shipping_import import parse
from test_shipping import setup,body,post,client,get


def box(n=1):
 return {'weight_kg':1,'length_cm':20,'width_cm':20,'height_cm':20,'items':[{'sku':f'SKU-{i}','quantity':1} for i in range(n)]}


def test_400_item_api_and_mcp_limits(monkeypatch):
 w,p=setup()
 monkeypatch.setattr(shipping,'item_snapshot',lambda db,pid,qty,store,country,lid=None:{'product_id':pid,'listing_id':lid,'sku':f'SKU-{lid}','fnsku':'X000000001','quantity':qty,'code':str(pid),'name':'Test'})
 payload=body(w,p,lock_inventory=False,items=[{'product_id':p,'listing_id':i+1,'quantity':1} for i in range(400)])
 response=post('',payload);assert response.status_code==200,response.text
 assert len(get(response.json()['id'])['items'])==400
 assert post('',{**payload,'request_id':str(uuid4()),'items':payload['items']+[payload['items'][0]]}).status_code==422
 assert TaskBody.model_json_schema()['properties']['items']['maxItems']==400
 PackedBox.model_validate(box(400))
 with pytest.raises(ValidationError):PackedBox.model_validate(box(401))
 for model,base in [(PackingEdit,{'revision':1}),(HistoricalPacking,{'request_id':str(uuid4()),'store':'DemoStoreA','fba_shipment_id':'FBA-TEST','plan_revision':1,'created_at':'2026-12-10T00:00:00Z'}),(HistoricalRepacking,{'request_id':str(uuid4()),'plan_id':1,'plan_revision':1,'packing_id':1,'reason':'test'})]:
  model.model_validate({**base,'boxes':[box() for _ in range(400)]})
  with pytest.raises(ValidationError):model.model_validate({**base,'boxes':[box() for _ in range(401)]})
  assert model.model_json_schema()['properties']['boxes']['maxItems']==400


@pytest.mark.parametrize('skus,boxes',[(400,1),(1,400)])
def test_excel_packing_roundtrip_at_400(skus,boxes):
 task=SimpleNamespace(id=1,created_at=datetime(2026,12,10,tzinfo=timezone.utc),source_refs={},items=[{'sku':f'SKU-{i}','fnsku':f'X{i:09d}','name':'Test','quantity':boxes} for i in range(skus)])
 raw,detail=packing_from_boxes(task,'test',[box(skus) for _ in range(boxes)])
 parsed=parse_packing(raw,task.items,'PL261210000001')
 assert len(parsed['items'])==skus and len(parsed['boxes'])==boxes
 assert parsed['packed']==skus*boxes
 if boxes==400:
  from openpyxl import load_workbook
  wb=load_workbook(BytesIO(raw));wb.active.cell(2,406,'第401箱');out=BytesIO();wb.save(out)
  with pytest.raises(ValueError,match='最多400箱'):parse_packing(out.getvalue(),task.items,'PL261210000001')


def test_plan_excel_400_rows_and_401_rejected():
 wb=Workbook();ws=wb.active;ws.title='发货计划';ws.append(['SKU','FNSKU','计划发货量'])
 for i in range(400):ws.append([f'SKU-{i}','',1])
 out=BytesIO();wb.save(out);assert len(parse(out.getvalue()))==400
 ws.append(['SKU-400','',1]);out=BytesIO();wb.save(out)
 with pytest.raises(ValueError,match='最多上传400行'):parse(out.getvalue())


def test_search_batch_and_confirmed_fba_with_whole_document_totals():
 w,p=setup();ids=[]
 for qty in [10,20,30,40]:
  r=post('',body(w,p,lock_inventory=False,items=[{'product_id':p,'quantity':qty}]));assert r.status_code==200,r.text
  ids.append(r.json()['id'])
 original=get(ids[0])['number']
 with Session.begin() as db:
  db.get(ShippingTask,ids[1]).source_refs={'document_number':'PL-IMPORTED-400','historical_fba_id':'FBA-HISTORY-400','plan_numbers':['PP-SOURCE-400']}
  for pk,cancelled in [(ids[2],False),(ids[3],True)]:
   db.add(StaTask(id=str(uuid4()),shipping_id=pk,store='DemoStoreA',country='UK',name='Test',mode='packing',status='cancelled' if cancelled else 'ready',snapshot={},form={},actor='test',result={'placementConfirmed':'chosen','shipments':[{'placementOptionId':'chosen','shipmentConfirmationId':'FBA-SPLIT-A'},{'placementOptionId':'chosen','shipmentConfirmationId':'FBA-SPLIT-B'},{'placementOptionId':'other','shipmentConfirmationId':'FBA-UNSELECTED'}]}))
 for query,pk,qty in [(original.lower(),ids[0],10),('pl-imported',ids[1],20),(' fba-history-400 ',ids[1],20),('PP-SOURCE-400',ids[1],20),('fba-split-a',ids[2],30),('FBA-SPLIT-B',ids[2],30)]:
  r=client.get('/api/shipping',params={'q':query,'page_size':1});assert r.status_code==200,r.text
  d=r.json();assert d['total']==d['counts']['all']==1
  assert d['rows'][0]['id']==pk and len(d['rows'][0]['visible_items'])==1
  assert d['summary']['quantity']==qty and d['rows'][0]['visible_quantity']==qty
 assert client.get('/api/shipping?q=FBA-UNSELECTED').json()['total']==0
 assert client.get('/api/shipping?q=FBA-SPLIT-A&store=DemoStoreB').json()['total']==0
 assert client.get('/api/shipping?q=%25').json()['total']==0
