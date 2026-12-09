"""History labels and original business times, persisted in the audit log."""
from typing import Literal
from fastapi import APIRouter,HTTPException,Query
from pydantic import BaseModel,ConfigDict,Field,StrictBool
from sqlalchemy import select,text,func
from .db import Session
from .models import AccessAudit,now
from .history_metadata import HistoryTimes,fields,apply_times
from .auth import principal,allowed_stores
from .permissions import can

KINDS={'purchase_plan':'procurement.plans','purchase_order':'procurement.orders',
       'shipping_plan':'shipping','packing_list':'shipping','settlement':'logistics.settlements'}
Kind=Literal['purchase_plan','purchase_order','shipping_plan','packing_list','settlement']
ACTION='document_history_label'
class HistoryUpdate(HistoryTimes):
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

def historical_targets(kind):
 """SQL selection of documents whose latest history label is enabled."""
 ids=select(func.max(AccessAudit.id)).where(AccessAudit.action==ACTION,AccessAudit.target.startswith(kind+':',autoescape=True)).group_by(AccessAudit.target)
 return select(AccessAudit.target).where(AccessAudit.id.in_(ids),AccessAudit.detail['historical'].as_boolean().is_(True))

def label_json(event):
 historical=bool(event and event.detail['historical'])
 return {'historical':historical,'tags':['历史'] if historical else [],'revision':event.id if event else 0,**({'business_times':event.detail.get('business_times',{}),'recorded_at':event.created_at,'imported_at':event.detail.get('imported_at'),'actor':event.actor} if event else {})}

def line_label(db,kind,key,event):
 result=label_json(event)
 if kind=='purchase_order' and event:
  from .procurement_models import PurchaseOrder
  row=db.get(PurchaseOrder,int(key))
  result['business_times']={k:getattr(row,k).isoformat() for k in ('created_at','arrived_at') if getattr(row,k) is not None}
  result['line_id']=row.id
 return result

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
  return {'rows':{key:line_label(db,kind,key,by_target.get(kind+':'+canonical)) for key,canonical in resolved.items()}}
@router.post('/{kind}/{key}')
def update_labels(kind:Kind,key:str,body:HistoryUpdate):
 permission(kind,True)
 with Session.begin() as db:
  if fields(body):
   from .shipping import shipping_lock
   shipping_lock(db)
  return write_label(db,kind,key,body)

def write_label(db,kind,key,body,whole_import=False):
 permission(kind,True)
 canonical=document_key(db,kind,key)
 target=kind+':'+canonical
 db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'document-history:'+target})
 previous=latest(db,kind,canonical);before=line_label(db,kind,key,previous)
 incoming=fields(body)
 if incoming and not body.historical:raise HTTPException(422,'原业务时间仅用于历史单据，请设置 historical=true')
 times={**before.get('business_times',{}),**incoming}
 if before['historical']==body.historical and times==before.get('business_times',{}):return before
 if before['revision']!=body.revision:raise HTTPException(409,'历史标签或时间已更新，请重新读取后再修改')
 if incoming:apply_times(db,kind,canonical,incoming,line_id=key if kind=='purchase_order' and not whole_import else None)
 line_detail={}
 if kind=='purchase_order' and incoming and not whole_import:
  from .procurement_models import PurchaseOrder
  line_detail={'line_id':int(key),'product_code':db.get(PurchaseOrder,int(key)).product_code}
 event=AccessAudit(actor=principal.get()['username'],action=ACTION,target=target,
  detail={**line_detail,'historical':body.historical,'before':{k:v for k,v in before.items() if k not in ('recorded_at',)},'business_times':times,
          'imported_at':(previous.detail.get('imported_at') if previous else None) or now().isoformat(),
          'source':'mcp' if principal.get().get('token_id') else 'api'})
 db.add(event);db.flush()
 return line_label(db,kind,key,event)

@router.get('/{kind}/{key}/logs')
def history_logs(kind:Kind,key:str,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
 permission(kind)
 with Session() as db:
  canonical=document_key(db,kind,key)
  cond=[AccessAudit.action==ACTION,AccessAudit.target==kind+':'+canonical]
  rows=list(db.scalars(select(AccessAudit).where(*cond).order_by(AccessAudit.id.desc()).offset((page-1)*page_size).limit(page_size)))
  return {'total':db.scalar(select(func.count()).select_from(AccessAudit).where(*cond)),
          'rows':[{'id':e.id,'created_at':e.created_at,'actor':e.actor,'title':'历史导入 / 时间补录' if e.detail['historical'] else '移除历史标签','detail':e.detail} for e in rows]}
