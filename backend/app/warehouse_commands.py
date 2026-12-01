"""Guarded, note-required stock commands for both MCP and bearer REST."""
from uuid import UUID,uuid5
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select,text
from .auth import require_admin,require_warehouse,principal
from .db import Session
from .models import AccessAudit
from .products import audit
from .warehouse import MovementBody,apply_movement

router=APIRouter(prefix='/api/warehouse')

class RequiredMovement(MovementBody):
 note:str=Field(min_length=1,max_length=1000,pattern=r'\S')

class MovementItem(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 warehouse_id:int=Field(gt=0)
 product_id:int=Field(gt=0)
 lot_id:int|None=Field(default=None,gt=0)
 kind:Literal['in','out']
 quantity:int=Field(gt=0,le=10000000,strict=True)
 unit_cost:Decimal|None=Field(default=None,ge=0,le=100000000,max_digits=18,decimal_places=4)
 note:str=Field(min_length=1,max_length=1000,pattern=r'\S')

class BulkMovement(BaseModel):
 model_config=ConfigDict(extra='forbid')
 request_id:UUID
 items:list[MovementItem]=Field(min_length=1,max_length=200)

@router.post('/movements/record')
def record(body:RequiredMovement):
 require_admin();require_warehouse(body.warehouse_id)
 with Session.begin() as db:return apply_movement(db,body)

@router.post('/movements/bulk')
def bulk(body:BulkMovement):
 require_admin()
 for item in body.items:require_warehouse(item.warehouse_id)
 payload=body.model_dump(mode='json');actor=principal.get()['username']
 with Session.begin() as db:
  from .shipping import shipping_lock
  shipping_lock(db)
  db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'warehouse-movement-bulk:'+str(body.request_id)})
  prior=db.scalar(select(AccessAudit).where(AccessAudit.action=='warehouse_movement_bulk',AccessAudit.target==str(body.request_id)))
  if prior:
   if prior.actor!=actor or prior.detail['request']!=payload:raise HTTPException(409,'请求编号已使用，请使用新的 request_id')
   return prior.detail['response']|{'replayed':True}
  movements=[]
  for index,item in enumerate(body.items):
   movement=RequiredMovement(request_id=uuid5(body.request_id,'warehouse-movement:'+str(index)),**item.model_dump())
   result=apply_movement(db,movement)
   movements.append({'index':index,'id':result['id'],'kind':item.kind,'quantity':item.quantity})
  result={'created':len(movements),'movements':movements,'replayed':False}
  audit(db,'warehouse_movement_bulk',str(body.request_id),{'request':payload,'response':result})
 return result
