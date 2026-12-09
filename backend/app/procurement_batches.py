from .history_metadata import HistoryCreate,import_history
"""Whole-batch purchasing edits; stock and order mutations remain in procurement.py."""
from io import BytesIO
from uuid import UUID,uuid5
from typing import Literal
from .procurement_models import new_plan_batch_code
from urllib.parse import quote
from fastapi import APIRouter,HTTPException,Query
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select,func,or_
from .procurement import (Plan,Product,AccessAudit,Session,Body,PlanBody,Selection,actor,admin,
 require_admin,allowed_stores,validate_plan,validate_buyer,audit,list_plans,list_orders,COUNTRIES,CHANNELS)
from .models import now
from .shipping import shipping_lock

router=APIRouter(prefix='/api/procurement')
TITLES={'purchase_plan_line_edit':'编辑采购计划明细','purchase_plan_line_delete':'删除采购计划明细','purchase_plan_batch_create':'创建采购计划','purchase_plan_batch_edit':'编辑采购计划',
 'purchase_plan_batch_delete':'删除采购计划','purchase_plan_batch_generate':'生成采购单',
 'purchase_plan_batch_processed':'标记已处理','purchase_plan_dispatch':'生成发货计划','purchase_order_deleted':'删除采购单 / 恢复待处理','purchase_plan_batch_merge':'合并采购计划','purchase_plan_batch_export':'导出采购计划'}

def batch_rows(db,code,lock=False,allow_deleted=False):
 q=select(Plan).where(Plan.batch_code==code).order_by(Plan.id)
 rows=list(db.scalars(q.with_for_update() if lock else q))
 if not admin() and len(rows)!=db.scalar(select(func.count()).select_from(Plan.__table__).where(Plan.__table__.c.batch_code==code)):raise HTTPException(404,'采购计划不存在或无权限')
 if not rows and not (allow_deleted and admin()):raise HTTPException(404,'采购计划不存在或已删除')
 if not admin() and any(r.store not in allowed_stores() for r in rows):raise HTTPException(404,'采购计划不存在或无权限')
 return rows

def snapshot(rows):
 return [{k:getattr(p,k) for k in ['id','product_id','store','warehouse_id','country','channel','quantity','revision','buyer','created_by','note']} for p in rows]

def unchanged(rows,versions):
 expected={v.id:v.revision for v in versions}
 if len(expected)!=len(versions) or expected!={r.id:r.revision for r in rows}:raise HTTPException(409,'采购计划已变更，请重新打开整批计划后重试')
 if any(r.order_id or r.processed_at for r in rows):raise HTTPException(409,'该批次已处理，不能修改或删除')

class BatchItem(PlanBody):
 id:int|None=Field(default=None,gt=0)
class BatchEdit(Selection):
 buyer:str=Field(default='',max_length=64)
 items:list[BatchItem]=Field(min_length=1,max_length=6000)

@router.post('/plan-batches/{code}/update')
def update_batch(code:str,b:BatchEdit):
 return update_batch_rows(code,b)

@router.post('/plan-batches/{code}/products/{product_id}/update')
def update_product_rows(code:str,product_id:int,b:BatchEdit):
 return update_batch_rows(code,b,product_id)

def update_batch_rows(code,b,product_id=None):
 require_admin()
 with Session.begin() as db:
  shipping_lock(db);rows=batch_rows(db,code,True)
  if product_id is not None:
   rows=[p for p in rows if p.product_id==product_id]
   if not rows:raise HTTPException(404,'采购计划明细不存在')
  unchanged(rows,b.plans)
  from .procurement_flow import ensure_plans_unshipped
  ensure_plans_unshipped(db,[p.id for p in rows])
  if product_id is not None and any(i.product_id!=product_id for i in b.items):raise HTTPException(422,'单行编辑不能替换其他标品')
  if product_id is None:validate_buyer(db,b.buyer,[i.store for i in b.items])
  ids=[i.id for i in b.items if i.id is not None];by_id={p.id:p for p in rows}
  if len(set(ids))!=len(ids) or not set(ids).issubset(by_id):raise HTTPException(409,'计划明细不属于当前批次或存在重复')
  keys=[(i.product_id,i.store,i.warehouse_id,i.country,i.channel) for i in b.items]
  if len(set(keys))!=len(keys):raise HTTPException(422,'同一标品、店铺、仓库和渠道不能重复')
  for item in b.items:validate_plan(db,item)
  before=snapshot(rows)
  for item in b.items:
   fields=item.model_dump(exclude={'id','revision','buyer'}|({'note'} if item.id is not None and 'note' not in item.model_fields_set else set()))
   if item.id is None:
    db.add(Plan(batch_code=code,**fields,buyer=b.buyer if product_id is None else rows[0].buyer,created_by=rows[0].created_by,source='manual'))
   else:
    p=by_id[item.id]
    for k,v in fields.items():setattr(p,k,v)
    if product_id is None:p.buyer=b.buyer
    p.revision+=1
  for p in rows:
   if p.id not in ids:db.delete(p)
  db.flush();after=batch_rows(db,code)
  if product_id is not None:after=[p for p in after if p.product_id==product_id]
  audit(db,'purchase_plan_line_edit' if product_id is not None else 'purchase_plan_batch_edit',code,{'before':before,'after':snapshot(after),'buyer':b.buyer,'quantity':sum(p.quantity for p in after)})
 return {'ok':True,'batch_code':code}

@router.post('/plan-batches/{code}/delete')
def delete_batch(code:str,b:Selection):
 return delete_batch_rows(code,b)

@router.post('/plan-batches/{code}/products/{product_id}/delete')
def delete_product_rows(code:str,product_id:int,b:Selection):
 return delete_batch_rows(code,b,product_id)

def delete_batch_rows(code,b,product_id=None):
 require_admin()
 with Session.begin() as db:
  shipping_lock(db);rows=batch_rows(db,code,True)
  if product_id is not None:
   rows=[p for p in rows if p.product_id==product_id]
   if not rows:raise HTTPException(404,'采购计划明细不存在')
  unchanged(rows,b.plans)
  from .procurement_flow import ensure_plans_unshipped
  ensure_plans_unshipped(db,[p.id for p in rows])
  audit(db,'purchase_plan_line_delete' if product_id is not None else 'purchase_plan_batch_delete',code,{'before':snapshot(rows),'quantity':sum(p.quantity for p in rows)})
  for p in rows:db.delete(p)
 return {'ok':True}

@router.get('/plan-batches/{code}')
def batch_detail(code:str):
 with Session() as db:
  rows=batch_rows(db,code)
  return {'batch_code':code,'items':[s|{'order_id':p.order_id,'created_at':p.created_at,'code':db.get(Product,p.product_id).code,'name':db.get(Product,p.product_id).name} for p,s in zip(rows,snapshot(rows))]}

@router.get('/plan-batches/{code}/logs')
def logs(code:str,page:int=Query(1,ge=1),page_size:int=Query(100,ge=1,le=100)):
 with Session() as db:
  rows=batch_rows(db,code,allow_deleted=True)
  cond=[AccessAudit.target==code,AccessAudit.action.in_(list(TITLES))]
  total=db.scalar(select(func.count()).select_from(AccessAudit).where(*cond))
  result=[{'id':a.id,'actor':a.actor,'title':TITLES[a.action],'created_at':a.created_at,'detail':a.detail} for a in db.scalars(select(AccessAudit).where(*cond).order_by(AccessAudit.id.desc()).offset((page-1)*page_size).limit(page_size))]
  historical=bool(rows) and not db.scalar(select(AccessAudit.id).where(*cond,AccessAudit.action=='purchase_plan_batch_create').limit(1))
  if historical and (page-1)*page_size<=total<page*page_size:
   result.append({'id':'historical','actor':' / '.join(dict.fromkeys(p.created_by for p in rows if p.created_by)) or '历史记录未记录','title':'创建采购计划（历史记录）','created_at':min(p.created_at for p in rows),'detail':{}})
  return {'rows':result,'total':total+int(historical)}

@router.get('/export')
def export(view:str='plans',hide_history:bool=False,q:str='',created_by:str='',store:str='',country:str='',channel:str='',warehouse_id:str|None=None,status:str=''):
 from openpyxl import Workbook
 from openpyxl.styles import Font,PatternFill
 if view not in ('plans','orders'):raise HTTPException(422,'请选择采购计划或采购单')
 valid={'','pending','processed'} if view=='plans' else {'','pending_purchase','waiting','arrived','planned','partial_planned'}
 if status not in valid:raise HTTPException(422,'状态筛选无效')
 data=(list_plans if view=='plans' else list_orders)(grouped=True,hide_history=hide_history,q=q,created_by=created_by,store=store,country=country,channel=channel,warehouse_id=warehouse_id,status=status,page=1,page_size=10001)
 if data['total']>10000:raise HTTPException(422,'导出超过10000张单据，请缩小筛选范围')
 from .models import User
 with Session() as db:names=dict(db.execute(select(User.username,User.name)).all())
 def display_user(value):return names.get(value) or value
 wb=Workbook();ws=wb.active;ws.title='采购计划' if view=='plans' else '采购单'
 if view=='plans':
  from .procurement_links import listing_refs
  entries=[r for batch in data['rows'] for r in batch.get('visible_children',batch['children'])]
  with Session() as db:refs=listing_refs(db,[(r['product_id'],r['store']) for r in entries])
  groups={}
  for r in entries:groups.setdefault(r['name'],[]).append(r)
  ws.append(['品名','标品编码','计划采购量','店铺','SKU','FNSKU','收货仓库','计划批次','创建人','采购员','状态','采购单号','创建时间','备注'])
  def joined(items,key):return ' / '.join(dict.fromkeys(str(r.get(key) or '') for r in items if r.get(key)))
  for name,items in groups.items():
   links=[]
   for pair in dict.fromkeys((r['product_id'],r['store']) for r in items):links+=refs.get(pair,[])
   def link_text(key):return '\n'.join(dict.fromkeys(f"{l['store']}: {l[key]}" for l in links if l[key]))
   states={'已处理' if r['status']=='processed' else '未处理' for r in items}
   ws.append([name,joined(items,'code'),sum(r['quantity'] for r in items),joined(items,'store'),link_text('sku'),link_text('fnsku'),joined(items,'warehouse_name'),joined(items,'batch_code'),' / '.join(dict.fromkeys(display_user(r['created_by']) for r in items if r['created_by'])),' / '.join(dict.fromkeys(display_user(r['buyer']) for r in items if r['buyer'])),' / '.join(sorted(states)),joined(items,'order_number'),joined(items,'created_at'),joined(items,'note')])
 else:
  ws.append(['采购单号','计划批次','标品编码','品名','供应商','收货仓库','预计到货','计划采购量','单价','到货量','价格','其他费用','已计划数量','未计划数量','状态','创建人'])
  for r in (r for r in data['rows'] if r.get('matched',True)):ws.append([r['number'],' / '.join(r['plan_batch_codes']),r['code'],r['name'],r['supplier'],r['warehouse_name'],str(r['expected_date']),r['quantity'],r['unit_cost'],r['received'],r['goods_value'],r['extra_cost'],r['planned_quantity'],r['unplanned_quantity'],r['status'],display_user(r['created_by'])])
 for row in ws:
  for cell in row:
   if isinstance(cell.value,str):cell.data_type='s'  # Treat user-entered values as text, never Excel formulas.
 for cell in ws[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='217661')
 ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
 for col in ws.columns:ws.column_dimensions[col[0].column_letter].width=22
 buf=BytesIO();wb.save(buf);name=f'{ws.title}-{now():%Y%m%d-%H%M%S}.xlsx'
 with Session.begin() as db:
  if view=='plans':
   for batch in data['rows']:audit(db,'purchase_plan_batch_export',batch['batch_code'],{'filename':name,'quantity':batch['quantity']})
  else:audit(db,'purchase_order_export','list',{'filename':name,'documents':data['total']})
 return Response(buf.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name)})

class NewPlanRoute(Body):
 country:Literal['UK','DE']
 channel:Literal['air','truck','sea']
 quantity:int=Field(gt=0,le=10000000,strict=True)
class NewPlanInput(Body):
 history:HistoryCreate|None=None
 note:str=Field(default='',max_length=1000)
 product_id:int=Field(gt=0)
 store:str=Field(min_length=1,max_length=40)
 warehouse_id:int=Field(gt=0)
 buyer:str=Field(default='',max_length=64)
 routes:list[NewPlanRoute]=Field(min_length=1,max_length=6)

class NewPlanBatch(NewPlanInput):
 request_id:UUID
class BulkNewPlans(Body):
 request_id:UUID
 items:list[NewPlanInput]=Field(min_length=1,max_length=200)

@router.post('/plan-batches')
def create_plan_batch(b:NewPlanBatch):
 require_admin()
 with Session.begin() as db:
  shipping_lock(db)
  return create_plan_batch_in_session(db,b)

def create_plan_batch_in_session(db,b):
 request=b.model_dump(mode='json',exclude={'history'} if b.history is None else set())
 existing=db.scalar(select(AccessAudit).where(AccessAudit.action=='purchase_plan_batch_create',AccessAudit.detail['request']['request_id'].as_string()==str(b.request_id)).limit(1))
 if existing:
  if existing.actor!=actor() or existing.detail.get('request')!=request:raise HTTPException(409,'请求编号已使用，请重新打开新增采购计划')
  rows=batch_rows(db,existing.target)
  return {'batch_code':existing.target,'ids':[p.id for p in rows],'replayed':True}
 keys=[(r.country,r.channel) for r in b.routes]
 if len(set(keys))!=len(keys):raise HTTPException(422,'同一渠道不能重复填写')
 common=b.model_dump(exclude={'request_id','routes','history'})
 lines=[PlanBody(**common,**r.model_dump()) for r in b.routes]
 for line in lines:validate_plan(db,line)
 validate_buyer(db,b.buyer,[b.store])
 code=new_plan_batch_code(db.connection());rows=[]
 for line in lines:
  p=Plan(batch_code=code,**line.model_dump(exclude={'revision'}));db.add(p);rows.append(p)
 db.flush()
 import_history(db,'purchase_plan',code,b.history)
 for p,line in zip(rows,lines):audit(db,'purchase_plan_create',p.id,line.model_dump(mode='json'))
 audit(db,'purchase_plan_batch_create',code,{'request':request,'plan_ids':[p.id for p in rows],'quantity':sum(p.quantity for p in rows),'buyer':b.buyer,'source':'manual'})
 return {'batch_code':code,'ids':[p.id for p in rows],'replayed':False}

@router.post('/plan-batches/bulk')
def create_plan_batches(b:BulkNewPlans):
 require_admin();request=b.model_dump(mode='json',exclude_none=True)
 with Session.begin() as db:
  shipping_lock(db)
  existing=db.scalar(select(AccessAudit).where(AccessAudit.action=='purchase_plans_bulk_create',AccessAudit.target==str(b.request_id)))
  if existing:
   if existing.actor!=actor() or existing.detail['request']!=request:raise HTTPException(409,'请求编号已使用')
   for plan in existing.detail['response']['plans']:batch_rows(db,plan['batch_code'])
   return existing.detail['response']|{'replayed':True}
  plans=[]
  for index,item in enumerate(b.items):
   result=create_plan_batch_in_session(db,NewPlanBatch(request_id=uuid5(b.request_id,str(index)),**item.model_dump()))
   plans.append({'index':index,**result})
  response={'plans':plans,'created':len(plans),'replayed':False}
  audit(db,'purchase_plans_bulk_create',str(b.request_id),{'request':request,'response':response})
  return response

class MarkProcessed(Selection):
 request_id:UUID
@router.post('/plan-batches/mark-processed')
def mark_processed(b:MarkProcessed):
 require_admin();payload=b.model_dump(mode='json')
 with Session.begin() as db:
  shipping_lock(db)
  prior=db.scalar(select(AccessAudit).where(AccessAudit.action=='purchase_plans_processed',AccessAudit.target==str(b.request_id)))
  if prior:
   if prior.actor!=actor() or prior.detail['request']!=payload:raise HTTPException(409,'请求编号已使用')
   return prior.detail['response']|{'replayed':True}
  ids={v.id:v.revision for v in b.plans}
  chosen=list(db.scalars(select(Plan).where(Plan.id.in_(ids)).with_for_update()))
  if len(ids)!=len(b.plans) or len(chosen)!=len(ids) or any(p.revision!=ids[p.id] for p in chosen):raise HTTPException(409,'采购计划已变更，请刷新后重试')
  count=0
  for code in sorted({p.batch_code for p in chosen}):
   rows=batch_rows(db,code,True);changed=[]
   for p in rows:
    if p.processed_at is None:
     p.processed_at=now();p.processed_by=actor();p.revision+=1;changed.append(p.id)
   if changed:
    count+=1;audit(db,'purchase_plan_batch_processed',code,{'plan_ids':changed,'quantity':sum(p.quantity for p in rows)})
  result={'updated':count,'replayed':False}
  audit(db,'purchase_plans_processed',str(b.request_id),{'request':payload,'response':result})
  return result
