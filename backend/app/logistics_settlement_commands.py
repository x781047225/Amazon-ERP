from .history_metadata import HistoryCreate,import_history
"""Local settlement commands with an atomic, replayable execution receipt."""
from decimal import Decimal
from uuid import UUID
from fastapi import APIRouter,HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import select,text
from .db import Session
from .models import AccessAudit
from .auth import require_admin,require_store,principal,allowed_stores
from .operations_models import LogisticsSettlement as Settlement,LogisticsChannel as Channel
from .logistics_audit import record as business_log
from .logistics import Body,SettlementBody,settlement_in_transaction,settlement_json,shipment_context,channel_json

router=APIRouter(prefix='/api/logistics/settlements')
ACTION='logistics_settlement_command'
class SettlementCreate(SettlementBody):
 history:HistoryCreate|None=None
 request_id:UUID=Field(description='同一次新增重试复用相同 UUID 和全部参数')
 store:str=Field(min_length=1,max_length=40)
 shipment_id:str=Field(min_length=1,max_length=80)
 revision:None=None
 actual_charge_weight:None=None

class SettlementUpdate(SettlementBody):
 request_id:UUID
 revision:int=Field(ge=1)

class SettlementConfirm(Body):
 request_id:UUID
 revision:int=Field(ge=1)
 store:str=Field(min_length=1,max_length=40)
 actual_charge_weight:Decimal|None=Field(default=None,gt=0,max_digits=16,decimal_places=4,
                                         description='实际收费重量 kg；省略或 null 使用已保存的实际收费重量')

class SettlementDelete(Body):
 request_id:UUID
 revision:int=Field(ge=1)
 store:str=Field(min_length=1,max_length=40)

def receipt(event):
 d=event.detail
 return {'log_id':event.id,'request_id':event.target,'operation':d['operation'],'status':d['status'],'message':d['message'],
         'actor':event.actor,'source':d['source'],'created_at':event.created_at,
         'store':d['store'],'request':d['request'],'settlement_id':d.get('result',{}).get('id',d.get('settlement_id')),
         'before':d.get('before'),'result':d.get('result'),'http_status':d['http_status']}

def delete_in_transaction(db,pk,body):
 # Match the same shipment lock order used by page and MCP saves.
 identity=db.execute(select(Settlement.store,Settlement.shipment_id).where(Settlement.id==pk,Settlement.store==body.store)).first()
 if not identity:raise HTTPException(404,'结算不存在或无店铺权限')
 db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'settlement:'+identity.store+':'+identity.shipment_id})
 row=db.scalar(select(Settlement).where(Settlement.id==pk,Settlement.store==body.store).with_for_update())
 if not row:raise HTTPException(404,'结算不存在或无店铺权限')
 if row.revision!=body.revision:raise HTTPException(409,'记录已更新，请刷新后重试')
 before=settlement_json(row)
 log_id=business_log(db,'logistics_settlement_delete',pk,before,None)
 db.delete(row);db.flush()
 return {'id':pk,'deleted':True,'log_id':log_id}

def confirm_in_transaction(db,pk,body):
 saved=db.execute(select(Settlement.shipment_id,Settlement.detail)
                  .where(Settlement.id==pk,Settlement.store==body.store)).one_or_none()
 if not saved:raise HTTPException(404,'结算不存在或无店铺权限')
 # The shared settlement function locks the shipment and checks the revision
 # before using these saved fees. Leave boxes unset to preserve their source.
 fields=SettlementBody.model_fields.keys()-{'boxes','revision','actual_charge_weight','total_override'}
 fees={k:saved.detail[k] for k in fields if k in saved.detail}
 settlement=SettlementBody(**{**fees,'store':body.store,'shipment_id':saved.shipment_id},
                           revision=body.revision,actual_charge_weight=body.actual_charge_weight)
 return settlement_in_transaction(db,settlement,pk,settle=True)

def execute(operation,body,pk=None):
 require_admin();require_store(body.store)
 owner=principal.get();request_id=str(body.request_id)
 payload=body.model_dump(mode='json',exclude={'request_id'}|({'history'} if getattr(body,'history',None) is None else set()))
 with Session.begin() as db:
  # Receipt and business changes commit atomically; retries serialize across workers.
  db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'settlement-command:'+request_id})
  prior=db.scalar(select(AccessAudit).where(AccessAudit.action==ACTION,AccessAudit.target==request_id))
  if prior:
   prior_payload=prior.detail.get('request')
   if operation in ('create','update') and prior_payload is not None:prior_payload={'duty_fee':'0','boxes':None,**prior_payload}
   if prior.detail.get('user_id')!=owner['id'] or prior_payload!=payload or prior.detail.get('operation')!=operation or prior.detail.get('settlement_id')!=pk:
    raise HTTPException(409,'请求编号已使用；重试须使用原用户、相同操作和完全相同的参数。')
   output=receipt(prior)
  else:
   data={'store':body.store,'request':payload,'operation':operation,'settlement_id':pk,'user_id':owner['id'],'token_id':owner.get('token_id'),'source':'token' if owner.get('token_id') else 'web'}
   try:
    with db.begin_nested():
     if operation=='confirm':result=confirm_in_transaction(db,pk,body)
     elif operation=='delete':result=delete_in_transaction(db,pk,body)
     else:result=settlement_in_transaction(db,SettlementBody.model_validate({k:v for k,v in payload.items() if k!='history'}),pk)
     if operation=='create' and body.history is not None:
      import_history(db,'settlement',result['id'],body.history)
      result={**result,**settlement_json(db.get(Settlement,result['id']))}
     business_event=db.get(AccessAudit,result['log_id'])
     if operation=='create' and body.history is not None:
      business_event.detail={**business_event.detail,'after':jsonable_encoder(settlement_json(db.get(Settlement,result['id'])))}
     data.update(status='succeeded',http_status=200,message={'create':'已新增未结算记录。','update':'已修改结算记录。','confirm':'已确认物流结算。','delete':'已删除结算记录，日志保留。'}[operation],before=business_event.detail['before'],result=jsonable_encoder(result))
   except HTTPException as exc:
    data.update(status='failed',http_status=exc.status_code,message=str(exc.detail))
   event=AccessAudit(actor=owner['username'],action=ACTION,target=request_id,detail=jsonable_encoder(data))
   db.add(event);db.flush();output=receipt(event)
 if output['status']=='succeeded':
  from .dashboard_financials import invalidate_cache
  invalidate_cache()
 return JSONResponse(jsonable_encoder(output),status_code=output['http_status'])

@router.post('/actions/create')
def create(body:SettlementCreate):return execute('create',body)
@router.post('/{pk}/edit')
def update(pk:int,body:SettlementUpdate):return execute('update',body,pk)
@router.post('/{pk}/confirm')
def confirm(pk:int,body:SettlementConfirm):return execute('confirm',body,pk)

@router.post('/{pk}/delete')
def delete(pk:int,body:SettlementDelete):return execute('delete',body,pk)

@router.get('/context')
def context(store:str,shipment_id:str):
 require_store(store)
 with Session() as db:
  shipment=shipment_context(db,store,shipment_id)
  existing=db.scalar(select(Settlement).where(Settlement.store==store,Settlement.shipment_id==shipment_id))
  return {'shipment':shipment,'channels':[channel_json(c) for c in db.scalars(select(Channel).order_by(Channel.id.desc()))],
          'existing_settlement':settlement_json(existing) if existing else None}

@router.get('/logs/{pk}')
def execution_log(pk:int):
 with Session() as db:
  event=db.get(AccessAudit,pk)
  if not event or event.action!=ACTION or event.detail.get('store') not in allowed_stores():raise HTTPException(404,'执行日志不存在或无店铺权限')
  return receipt(event)

@router.get('/{pk}')
def detail(pk:int):
 with Session() as db:
  row=db.get(Settlement,pk)
  if not row or row.store not in allowed_stores():raise HTTPException(404,'结算不存在或无店铺权限')
  return settlement_json(row)
