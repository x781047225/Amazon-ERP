"""Structured historical packing import. No inventory or Amazon operations."""
from uuid import UUID
from hashlib import sha256
from pydantic import Field,AwareDatetime
from fastapi import APIRouter,HTTPException
from sqlalchemy import select,text
from .db import Session
from .auth import require_store
from .models import AccessAudit,now
from .shipping_models import ShippingTask,ShippingPacking
from .shipping import Body,PackedBox,shipping_lock,get_task,actor,number,heading
from .history_metadata import HistoryCreate,import_history
from .document_tags import permission,latest
from .shipping_files import packing_from_boxes
from .products import audit

router=APIRouter(prefix='/api/shipping/history-packing')
class HistoricalPacking(Body):
 request_id:UUID
 store:str=Field(min_length=1,max_length=40)
 fba_shipment_id:str=Field(min_length=1,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
 plan_id:int|None=Field(default=None,gt=0,description='可选；省略时按店铺及 FBA 号查找唯一历史发货计划')
 plan_revision:int=Field(ge=1,description='先读发货计划详情取得 revision')
 created_at:AwareDatetime=Field(description='历史装箱单原创建时间，ISO8601 含时区')
 boxes:list[PackedBox]=Field(min_length=1,max_length=200,description='每箱 kg/cm 重量尺寸及 SKU 数量；SKU 必须属于该历史发货计划')
 note:str=Field(default='',max_length=1000)

@router.post('')
def create_history_packing(b:HistoricalPacking):
 permission('packing_list',True);require_store(b.store)
 payload=b.model_dump(mode='json')
 with Session.begin() as db:
  shipping_lock(db)
  db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'historical-packing:'+str(b.request_id)})
  prior=db.scalar(select(AccessAudit).where(AccessAudit.action=='historical_packing_import',AccessAudit.target==str(b.request_id)))
  if prior:
   if prior.actor!=actor() or prior.detail['request']!=payload:raise HTTPException(409,'请求编号已使用，请复用原始参数重试')
   get_task(db,prior.detail['result']['plan_id'])
   return {**prior.detail['result'],'replayed':True}
  candidates=list(db.scalars(select(ShippingTask.id).where(ShippingTask.store==b.store,ShippingTask.status!='deleted',ShippingTask.source_refs['historical_fba_id'].astext==b.fba_shipment_id)))
  if len(candidates)!=1 or (b.plan_id is not None and b.plan_id!=candidates[0]):raise HTTPException(422,'请先按店铺及 FBA 号建立唯一的历史发货计划，不能关联其他单据')
  t=get_task(db,candidates[0],True)
  marker=latest(db,'shipping_plan',str(t.id))
  if not marker or not marker.detail['historical']:raise HTTPException(422,'只能为历史发货计划录入历史装箱单')
  if t.revision!=b.plan_revision:raise HTTPException(409,'发货计划已变更，请重新读取 revision')
  if t.packing_id:raise HTTPException(409,'该计划已有装箱单，请先核对，不能重复录入')
  if t.lock_inventory or t.reservations or t.outbound_at:raise HTTPException(409,'此计划已参与当前库存业务，不能使用无库存操作的历史录入接口')
  if len({i['sku'] for i in t.items})!=len(t.items) or any(not i.get('sku') for i in t.items):raise HTTPException(422,'历史计划的 SKU 必须完整且不重复')
  try:raw,detail=packing_from_boxes(t,heading(t),[box.model_dump() for box in b.boxes])
  except ValueError as e:raise HTTPException(422,str(e))
  detail={**detail,'fba_shipment_id':b.fba_shipment_id,'historical':True,'note':b.note}
  packing=ShippingPacking(task_id=t.id,digest=sha256(raw).hexdigest(),filename=number(t)+'-历史装箱单.xlsx',content=raw,detail=detail,actor=actor(),created_at=b.created_at)
  db.add(packing);db.flush()
  import_history(db,'packing_list',packing.id,HistoryCreate(created_at=b.created_at))
  t.packing_id=packing.id;t.packer=actor();t.status='packed' if not detail['remaining'] else 'packing';t.revision+=1;t.updated_at=now()
  result={'plan_id':t.id,'packing_id':packing.id,'fba_shipment_id':b.fba_shipment_id,'historical':True,'created_at':b.created_at.isoformat(),'plan_revision':t.revision,'replayed':False}
  audit(db,'shipping_packing',t.id,{'packing_id':packing.id,'boxes':len(detail['boxes']),'packed':detail['packed'],'historical':True,'original_created_at':b.created_at.isoformat(),'message':'按 FBA 号录入历史装箱单，未锁定或扣减库存'})
  audit(db,'historical_packing_import',str(b.request_id),{'request':payload,'result':result})
  return result
