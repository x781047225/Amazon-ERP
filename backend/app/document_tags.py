"""MCP-only history labels for five document types, persisted in existing audit log."""
from typing import Literal
from fastapi import APIRouter,HTTPException,Query
from pydantic import BaseModel,ConfigDict,Field,StrictBool
from sqlalchemy import select,text,func
from .db import Session
from .models import AccessAudit
from .auth import principal,allowed_stores
from .permissions import can

KINDS={'purchase_plan':'procurement.plans','purchase_order':'procurement.orders',
       'shipping_plan':'shipping','packing_list':'shipping','settlement':'logistics.settlements'}
Kind=Literal['purchase_plan','purchase_order','shipping_plan','packing_list','settlement']
ACTION='document_history_label'
class HistoryUpdate(BaseModel):
 model_config=ConfigDict(extra='forbid')
 revision:int=Field(ge=0,description='先读取历史标签获取 revision；尚未设置时为0')
 historical:StrictBool=Field(description='true 添加历史标签，false 移除；普通新增无需调用本工具')

def permission(kind,operate=False):
 if kind not in KINDS:raise HTTPException(422,'单据类型无效')
 if not can(principal.get(),KINDS[kind],'operate' if operate else 'view'):raise HTTPException(403,'没有此类单据的标签权限')

def document_key(db,kind,key):
 """Resolve complete document ownership, never just the visible first line."""
 if kind=='purchase_plan':
  from .procurement_batches import batch_rows
  rows=batch_rows(db,key)
  return rows[0].batch_code
 try:pk=int(key)
 except (TypeError,ValueError):raise HTTPException(422,'单据编号无效')
 if kind=='purchase_order':
  from .procurement import document_lines,order_number
  rows=document_lines(db,pk)
  return order_number(rows[0])
 if kind in ('shipping_plan','packing_list'):
  from .shipping import get_task
  if kind=='packing_list':
   from .shipping_models import ShippingPacking
   packing=db.get(ShippingPacking,pk)
   if not packing:raise HTTPException(404,'装箱单不存在')
   get_task(db,packing.task_id)
   return str(packing.id)
  return str(get_task(db,pk).id)
 from .operations_models import LogisticsSettlement
 row=db.get(LogisticsSettlement,pk)
 if not row or row.store not in allowed_stores():raise HTTPException(404,'结算不存在或无店铺权限')
 return str(row.id)


def latest(db,kind,key):
 return db.scalar(select(AccessAudit).where(AccessAudit.action==ACTION,AccessAudit.target==kind+':'+key).order_by(AccessAudit.id.desc()).limit(1))

def label_json(event):
 historical=bool(event and event.detail['historical'])
 return {'historical':historical,'tags':['历史'] if historical else [],'revision':event.id if event else 0}

router=APIRouter(prefix='/api/document-tags')
@router.get('/{kind}')
def read_labels(kind:Kind,keys:str=Query(min_length=1,max_length=12000)):
 permission(kind)
 requested=list(dict.fromkeys(keys.split(',')))
 if len(requested)>100:raise HTTPException(422,'每次最多查询100张单据')
 with Session() as db:
  resolved={key:document_key(db,kind,key) for key in requested}
  targets=[kind+':'+key for key in resolved.values()]
  ids=select(func.max(AccessAudit.id)).where(AccessAudit.action==ACTION,AccessAudit.target.in_(targets)).group_by(AccessAudit.target)
  events=db.scalars(select(AccessAudit).where(AccessAudit.id.in_(ids)))
  by_target={event.target:event for event in events}
  return {'rows':{key:label_json(by_target.get(kind+':'+canonical)) for key,canonical in resolved.items()}}
@router.post('/{kind}/{key}')
def update_labels(kind:Kind,key:str,body:HistoryUpdate):
 permission(kind,True)
 with Session.begin() as db:
  canonical=document_key(db,kind,key)
  target=kind+':'+canonical
  db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'document-history:'+target})
  previous=latest(db,kind,canonical);before=label_json(previous)
  # Retrying an already-applied value has no side effects or extra audit entry.
  if before['historical']==body.historical:return before
  if before['revision']!=body.revision:raise HTTPException(409,'历史标签已更新，请重新读取后再修改')
  event=AccessAudit(actor=principal.get()['username'],action=ACTION,target=target,
                    detail={'historical':body.historical,'before':before,'source':'mcp' if principal.get().get('token_id') else 'api'})
  db.add(event);db.flush()
  return label_json(event)
