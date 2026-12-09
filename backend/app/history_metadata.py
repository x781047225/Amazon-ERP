"""Business timestamps for explicitly imported historical documents.
Audit timestamps always describe the real ERP operation, never the imported date.
"""
from datetime import date,timezone
from pydantic import BaseModel,ConfigDict,Field,AwareDatetime
from fastapi import HTTPException
from sqlalchemy import select
from .models import now

class HistoryTimes(BaseModel):
 model_config=ConfigDict(extra='forbid')
 created_at:AwareDatetime|None=Field(default=None,description='原单据创建时间，ISO8601 含时区，例如 2025-11-01T09:00:00+08:00；不限制为当前日期')
 arrived_at:AwareDatetime|None=Field(default=None,description='采购商品明细原实际到货时间（分批到货时为最近一次）；不等于 expected_date 预计到货日，不增加到货数量')
 planned_ship_date:date|None=Field(default=None,description='发货计划原计划发货日期')
 shipped_at:AwareDatetime|None=Field(default=None,description='发货计划原实际发货时间；仅历史事实，不触发库存出库')
 fba_shipment_id:str|None=Field(default=None,min_length=1,max_length=80,pattern=r'^[A-Za-z0-9_-]+$',description='历史发货计划关联的 FBA 货件号，按店铺隔离')

class HistoryCreate(HistoryTimes):
 created_at:AwareDatetime=Field(description='历史原单据创建时间，ISO8601 含时区；提供 history 即自动添加历史标签')

def fields(body):
 return {k:(v.astimezone(timezone.utc).isoformat() if hasattr(v,'astimezone') else v.isoformat() if isinstance(v,date) else v) for k,v in body.model_dump().items() if k in HistoryTimes.model_fields and v is not None}

def apply_times(db,kind,key,values,line_id=None):
 """Called only after document ownership and operation permission are checked."""
 from .procurement_models import PurchasePlan,PurchaseOrder
 from .shipping_models import ShippingTask,ShippingPacking
 from .operations_models import LogisticsSettlement
 from .procurement import order_number
 from datetime import datetime
 if kind!='purchase_order' and 'arrived_at' in values:raise HTTPException(422,'实际到货时间只适用于采购单')
 if kind!='shipping_plan' and any(k in values for k in ('planned_ship_date','shipped_at','fba_shipment_id')):raise HTTPException(422,'发货日期和 FBA 号只适用于发货计划')
 if kind=='purchase_plan':rows=list(db.scalars(select(PurchasePlan).where(PurchasePlan.batch_code==key).with_for_update()))
 elif kind=='purchase_order':
  rows=list(db.scalars(select(PurchaseOrder).where(PurchaseOrder.deleted_at.is_(None),PurchaseOrder.document_number==key).with_for_update()))
  if not rows and key.rsplit('-',1)[-1].isdigit():
   row=db.get(PurchaseOrder,int(key.rsplit('-',1)[-1]),with_for_update=True)
   if row and row.deleted_at is None and order_number(row)==key:rows=[row]
  if not rows:raise HTTPException(404,'采购单不存在')
  if line_id is not None:rows=[r for r in rows if r.id==int(line_id)]
  if not rows:raise HTTPException(404,'采购明细不存在')
  if 'arrived_at' in values and not all(r.received for r in rows):raise HTTPException(422,'请先登记历史到货数量，再补录实际到货时间')
 elif kind=='shipping_plan':rows=[db.get(ShippingTask,int(key),with_for_update=True)]
 elif kind=='packing_list':rows=[db.get(ShippingPacking,int(key),with_for_update=True)]
 else:rows=[db.get(LogisticsSettlement,int(key),with_for_update=True)]
 if kind=='shipping_plan':
  t=rows[0]
  if 'fba_shipment_id' in values:
   shipment=values['fba_shipment_id']
   duplicate=db.scalar(select(ShippingTask.id).where(ShippingTask.store==t.store,ShippingTask.id!=t.id,ShippingTask.status!='deleted',ShippingTask.source_refs['historical_fba_id'].astext==shipment))
   if duplicate:raise HTTPException(409,'此店铺的 FBA 号已关联其他历史发货计划')
   t.source_refs={**t.source_refs,'historical_fba_id':shipment}
  if 'planned_ship_date' in values:t.ship_date=date.fromisoformat(values['planned_ship_date'])
 for row in rows:
  if kind=='purchase_order' and 'arrived_at' in values:row.arrived_at=datetime.fromisoformat(values['arrived_at'])
  if 'created_at' in values:
   if kind=='purchase_order' and not row.document_number:row.document_number=order_number(row)
   if kind=='shipping_plan':
    from .shipping import number
    row.source_refs={**row.source_refs,'document_number':number(row)}
   row.created_at=datetime.fromisoformat(values['created_at'])
  # Metadata-only receipt/shipping times have their own label revision. Do not
  # invalidate sibling purchase lines during a multi-line batch receipt.
  if any(k in values for k in ('created_at','planned_ship_date','fba_shipment_id')):
   if hasattr(row,'revision'):row.revision+=1
   if hasattr(row,'updated_at'):row.updated_at=now()
 db.flush()

def import_history(db,kind,key,history):
 if history is None:return None
 from .document_tags import write_label,HistoryUpdate
 return write_label(db,kind,str(key),HistoryUpdate(revision=0,historical=True,**history.model_dump(exclude_none=True)),whole_import=True)
