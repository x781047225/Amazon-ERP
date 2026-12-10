"""Structured historical packing import. No inventory or Amazon operations."""
from uuid import UUID
from .shipping_limits import MAX_PACKING_BOXES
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
 boxes:list[PackedBox]=Field(min_length=1,max_length=MAX_PACKING_BOXES,description='每箱 kg/cm 重量尺寸及 SKU 数量；SKU 必须属于该历史发货计划')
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

class HistoricalRepacking(Body):
 request_id:UUID
 plan_id:int=Field(gt=0,description='历史发货计划 id；先用 shipping_plan_detail 读取当前计划')
 plan_revision:int=Field(ge=1,description='当前发货计划 revision，防止覆盖并发修改')
 packing_id:int=Field(gt=0,description='当前 packing_id，不能传 packing_history 中已被替换的旧版本')
 reason:str=Field(min_length=1,max_length=1000,pattern=r'\S',description='本次重新装箱的原因')
 boxes:list[PackedBox]=Field(min_length=1,max_length=MAX_PACKING_BOXES,description='完整替换的所有箱子；kg/cm，SKU 必须在原计划内，合计不得超过计划数量')
 created_at:AwareDatetime|None=Field(default=None,description='可选的原装箱时间，含时区；省略时保留被替换装箱单的原时间')
 note:str|None=Field(default=None,max_length=1000,description='省略时保留原装箱备注；空字符串清空')

@router.post('/replace')
def repack_history(b:HistoricalRepacking):
 """Replace the current historical snapshot atomically; never replay stock movements."""
 permission('packing_list',True)
 payload=b.model_dump(mode='json')
 with Session.begin() as db:
  shipping_lock(db)
  prior=db.scalar(select(AccessAudit).where(AccessAudit.action=='historical_packing_repack',AccessAudit.target==str(b.request_id)))
  if prior:
   if prior.actor!=actor() or prior.detail['request']!=payload:raise HTTPException(409,'请求编号已使用，请复用原始参数重试')
   get_task(db,prior.detail['result']['plan_id'])
   return {**prior.detail['result'],'replayed':True}
  t=get_task(db,b.plan_id,True)
  marker=latest(db,'shipping_plan',str(t.id))
  if not marker or not marker.detail['historical']:raise HTTPException(422,'此接口只用于历史发货计划重新装箱')
  if t.revision!=b.plan_revision or t.packing_id!=b.packing_id:raise HTTPException(409,'发货计划或当前装箱单已变更，请重新读取详情')
  if t.lock_inventory or t.reservations or t.outbound_at:raise HTTPException(409,'此计划已参与当前库存业务，不能使用历史重新装箱接口')
  old=db.get(ShippingPacking,t.packing_id)
  if not old or old.task_id!=t.id:raise HTTPException(409,'当前装箱单不存在或不属于此计划')
  if len({i['sku'] for i in t.items})!=len(t.items) or any(not i.get('sku') for i in t.items):raise HTTPException(422,'历史计划的 SKU 必须完整且不重复')
  try:raw,detail=packing_from_boxes(t,heading(t),[box.model_dump() for box in b.boxes])
  except ValueError as e:raise HTTPException(422,str(e))
  if any(i['packed']>i['quantity'] for i in detail['items']):raise HTTPException(422,'装箱数量不能超过原发货计划数量')
  created_at=b.created_at or old.created_at
  fba=(t.source_refs or {}).get('historical_fba_id')
  detail={**detail,'historical':True,'fba_shipment_id':fba,'note':old.detail.get('note','') if b.note is None else b.note}
  packing=ShippingPacking(task_id=t.id,digest=sha256(raw).hexdigest(),filename=number(t)+'-历史装箱单.xlsx',content=raw,detail=detail,actor=actor(),created_at=created_at)
  db.add(packing);db.flush()
  import_history(db,'packing_list',packing.id,HistoryCreate(created_at=created_at))
  t.packing_id=packing.id;t.packer=actor();t.status='packed' if not detail['remaining'] else 'packing';t.revision+=1;t.updated_at=now()
  result={'plan_id':t.id,'previous_packing_id':old.id,'packing_id':packing.id,'plan_revision':t.revision,'historical':True,'fba_shipment_id':fba,'created_at':created_at.isoformat(),'replayed':False}
  audit(db,'shipping_historical_repack',t.id,{'previous_packing_id':old.id,'packing_id':packing.id,'reason':b.reason.strip(),'before':old.detail,'after':detail,'message':'修正历史装箱记录，原装箱文件保留，未锁定或扣减库存'})
  audit(db,'historical_packing_repack',str(b.request_id),{'request':payload,'result':result})
  return result
