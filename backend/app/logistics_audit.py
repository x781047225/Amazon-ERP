"""Business logs for channels and settlements, retained after deletion."""
from fastapi import APIRouter,Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select,func
from .db import Session
from .models import AccessAudit
from .auth import principal,allowed_stores
router=APIRouter(prefix='/api/logistics')
LABELS={'boxes':'箱数','name':'货代名称','country':'国家','channel':'渠道','price':'单价 /kg','currency':'币种','transit':'预计时效','tax_mode':'是否包税','last_mile':'尾端派送方式','clearance_fee':'清关费','declaration_fee':'报关费','store':'店铺','shipment_id':'FBA号','date':'日期','charge_weight':'装箱单重量 kg','actual_charge_weight':'实际收费重量 kg','unit_price':'单价 /kg','surcharge':'附加费','duty_fee':'Duty 关税','extra_product_name_fee':'超品名费','miscellaneous':'其他费用','total_override':'手动总价','total':'总价','status':'状态','note':'备注'}
ACTIONS={'logistics_channel_save':'保存渠道','logistics_channel_delete':'删除渠道','logistics_settlement_save':'保存结算','logistics_settlement_complete':'确认结算','logistics_settlement_delete':'删除结算'}

def record(db,action,target,before,after):
 p=principal.get() or {}
 detail=jsonable_encoder({**(after or before or {}),'before':before,'after':after,'source':'token' if p.get('token_id') else 'web','user_id':p.get('id'),'token_id':p.get('token_id')})
 event=AccessAudit(actor=p.get('username','系统'),action=action,target=str(target),detail=detail)
 db.add(event);db.flush();return event.id

def format_event(e):
 d=e.detail;known='before' in d and 'after' in d
 before=d.get('before');after=d.get('after') if known else d
 action=ACTIONS[e.action]
 if known and e.action.endswith('_save'):action=('新增' if before is None else '修改')+('渠道' if 'channel' in e.action else '结算')
 changes=[{'field':label,'before':(before or {}).get(key),'after':(after or {}).get(key)} for key,label in LABELS.items() if (before or {}).get(key)!=(after or {}).get(key)]
 return {'log_id':e.id,'entity_id':e.target,'entity_name':d.get('name') or d.get('shipment_id') or e.target,'action':action,'actor':e.actor,'source':d.get('source','history'),'created_at':e.created_at,'status':'succeeded','before_known':known,'before':before,'after':after,'changes':changes}

def page(kind,entity_id,number,size,log_id=None):
 actions=[a for a in ACTIONS if a.startswith('logistics_'+kind+'_')]
 cond=[AccessAudit.action.in_(actions)]
 if kind=='settlement':cond.append(AccessAudit.detail['store'].astext.in_(allowed_stores()))
 if log_id is not None:cond.append(AccessAudit.id==log_id)
 if entity_id is not None:cond.append(AccessAudit.target==str(entity_id))
 with Session() as db:
  count=db.scalar(select(func.count()).select_from(AccessAudit).where(*cond))
  events=db.scalars(select(AccessAudit).where(*cond).order_by(AccessAudit.id.desc()).offset((number-1)*size).limit(size))
  return {'rows':[format_event(e) for e in events],'total':count,'page':number,'page_size':size}

@router.get('/channels/audit/logs')
def channel_logs(entity_id:int|None=Query(None,ge=1),page_number:int=Query(1,alias='page',ge=1),page_size:int=Query(30,ge=1,le=100),log_id:int|None=Query(None,ge=1)):
 return page('channel',entity_id,page_number,page_size,log_id)

@router.get('/settlements/audit/logs')
def settlement_logs(entity_id:int|None=Query(None,ge=1),page_number:int=Query(1,alias='page',ge=1),page_size:int=Query(30,ge=1,le=100),log_id:int|None=Query(None,ge=1)):
 return page('settlement',entity_id,page_number,page_size,log_id)
