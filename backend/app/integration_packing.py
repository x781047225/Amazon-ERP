"""Remove the active packing association, preserving the imported file and history."""
from uuid import UUID
from fastapi import APIRouter,HTTPException
from pydantic import Field
from sqlalchemy import select
from .db import Session
from .models import AccessAudit,now
from .shipping import Body,shipping_lock,get_task,actor,is_historical_plan
from .shipping_models import ShippingPacking
from .document_tags import permission
from .products import audit
from .integration_products import args,body_schema
router=APIRouter(prefix='/api/shipping')

class RemovePacking(Body):
 request_id:UUID
 revision:int=Field(ge=1)
 packing_id:int=Field(gt=0,description='当前装箱单 id，不是历史版本 id')
 reason:str=Field(min_length=1,max_length=1000,pattern=r'\S')

@router.post('/{pk}/packing-remove')
def remove(pk:int,b:RemovePacking):
 permission('packing_list',True)
 payload={'plan_id':pk,**b.model_dump(mode='json')}
 with Session.begin() as db:
  shipping_lock(db)
  previous=db.scalar(select(AccessAudit).where(AccessAudit.action=='mcp_packing_remove',AccessAudit.target==str(b.request_id)))
  if previous:
   if previous.actor!=actor() or previous.detail['request']!=payload:raise HTTPException(409,'请求编号已使用，请使用原参数重试')
   get_task(db,pk)
   return {**previous.detail['result'],'replayed':True}
  t=get_task(db,pk,True)
  if t.revision!=b.revision or t.packing_id!=b.packing_id:raise HTTPException(409,'计划或装箱单已变更，请重新读取详情')
  if is_historical_plan(db,t) and (t.lock_inventory or t.reservations or t.outbound_at):raise HTTPException(409,'此历史计划已参与库存业务，不能删除装箱单')
  old=db.get(ShippingPacking,t.packing_id)
  if not old or old.task_id!=t.id:raise HTTPException(409,'当前装箱单不存在')
  before={'packing_id':t.packing_id,'status':t.status,'revision':t.revision,'packing':old.detail}
  t.packing_id=None;t.packer='';t.status='pending';t.revision+=1;t.updated_at=now()
  result={'plan_id':pk,'removed_packing_id':old.id,'packing_id':None,'plan_revision':t.revision,'status':t.status,'replayed':False}
  audit(db,'shipping_repack',pk,{'removed_packing_id':old.id,'reason':b.reason,'before':before,'after':result,'message':'清除当前装箱单，原文件和日志保留，未改变库存'})
  audit(db,'mcp_packing_remove',str(b.request_id),{'request':payload,'result':result})
  return result

TOOLS=[('shipping_packing_delete','删除装箱单（发货计划当前版本）。普通及历史计划均可。先读 shipping_plan_detail，传 id=计划id、当前 revision、packing_id、唯一 request_id 和 reason。清除当前装箱关联并恢复待装箱，原文件与日志保留，可重新导入；不删除计划、不改库存或亚马逊。真实出库、有效 STA 或参与库存业务的历史计划拒绝。受设置中的 MCP 功能开关控制。','shipping','operate','POST','/api/shipping/{id}/packing-remove',args(body_schema(RemovePacking),True))]
TOKEN_ROUTES={('POST',r'/api/shipping/[1-9][0-9]*/packing-remove')}
