"""Warehouse inventory is local and shared, like the local product catalog.
Mutations retain the catalog's admin-only rule; no Amazon requests are made.
"""
from decimal import Decimal
from typing import Literal
from uuid import UUID,uuid4
from fastapi import APIRouter,HTTPException,Query
from pydantic import BaseModel,Field,ConfigDict
from sqlalchemy import select,func,or_,text
from sqlalchemy.exc import IntegrityError
from .db import Session
from .models import LocalProduct as Product,User
from .warehouse_models import Warehouse,StockLot as Lot,StockMovement as Movement
from .auth import require_admin,require_store,require_warehouse,principal
from .products import pattern,product_images,audit
router=APIRouter(prefix='/api/warehouse')
class WarehouseBody(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 name:str=Field(min_length=1,max_length=120)
 manager:str=Field(min_length=1,max_length=120)
 address:str=Field(default='',max_length=1000)
 store:str|None=Field(default=None,max_length=120)
@router.get('/options')
def options():
 with Session() as db:return {'warehouses':[{'id':w.id,'name':w.name,'manager':w.manager,'address':w.address,'store':w.store} for w in db.scalars(select(Warehouse).order_by(Warehouse.id))]}
@router.post('/warehouses')
def create(body:WarehouseBody):
 require_admin()
 body.store=body.store or None
 if body.store:require_store(body.store)
 try:
  with Session.begin() as db:
   # Creation is authorized by settings.warehouses.operate. Grant its creator
   # access only to this new warehouse, atomically with the insert.
   p=principal.get()
   creator=db.get(User,p['id'],with_for_update=True) if p and not p.get('is_admin') else None
   if p and not p.get('is_admin') and not creator:raise HTTPException(403,'创建者账号不存在')
   w=Warehouse(**body.model_dump());db.add(w);db.flush();pk=w.id
   if creator:
    creator.warehouse_ids=list(dict.fromkeys([*(creator.warehouse_ids or []),pk]))
    audit(db,'warehouse_creator_access',pk,{'user_id':creator.id,'warehouse_id':pk,'source':'warehouse_create'})
   audit(db,'warehouse_create',pk,body.model_dump())
 except IntegrityError:raise HTTPException(409,'仓库名称已存在') from None
 return {'id':pk}
@router.get('/stock')
def stock(q:str='',warehouse_id:int|None=None,merge:bool=True,hide_zero:bool=False,sort_by:Literal['available','locked','pending']='available',sort_order:Literal['asc','desc']='desc',page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
 with Session() as db:
  dims=[Lot.warehouse_id,Lot.product_id]+([] if merge else [Lot.id])
  grouped=select(*dims,func.sum(Lot.quantity-Lot.locked).label('available'),func.sum(Lot.quantity).label('quantity'),func.sum(Lot.locked).label('locked'),func.sum(Lot.pending).label('pending'),func.sum(Lot.quantity*Lot.unit_cost).label('value'),func.count().label('batches'),func.min(Lot.created_at).label('created_at'),func.max(Lot.source).label('source'),func.max(Lot.reference).label('reference'),func.sum(Lot.pending*Lot.unit_cost).label('pending_value')).where(or_(Lot.source!='purchase_pending',Lot.pending>0)).group_by(*dims).subquery()
  conditions=[]
  if warehouse_id is not None:conditions.append(grouped.c.warehouse_id==warehouse_id)
  if q.strip():conditions.append(or_(Product.code.ilike(pattern(q),escape='\\'),Product.name.ilike(pattern(q),escape='\\')))
  # Hide only truly empty records; reserved or incoming units stay visible.
  if hide_zero:conditions.append(grouped.c.quantity+grouped.c.pending>0)
  query=select(grouped,Product,Warehouse.name.label('warehouse_name'),Warehouse.store.label('store')).join(Product,Product.id==grouped.c.product_id).join(Warehouse,Warehouse.id==grouped.c.warehouse_id).where(*conditions)
  filtered=query.subquery()
  totals=db.execute(select(func.count(),func.coalesce(func.sum(filtered.c.available),0),func.coalesce(func.sum(filtered.c.locked),0),func.coalesce(func.sum(filtered.c.pending),0),func.coalesce(func.sum(filtered.c.value),0))).one()
  records=db.execute(query.order_by((getattr(grouped.c,sort_by).asc() if sort_order=='asc' else getattr(grouped.c,sort_by).desc()),grouped.c.warehouse_id,grouped.c.product_id,*([grouped.c.id] if not merge else [])).offset((page-1)*page_size).limit(page_size)).mappings().all()
  images=product_images(db,[r['LocalProduct'] for r in records]);rows=[]
  for r in records:
   p=r['LocalProduct'];qty=r['quantity'];lot_id=r.get('id') if not merge else None
   # Empty batches retain their historical price; a merged empty row has no stock cost.
   price=r['value']/qty if qty else (r['pending_value']/r['pending'] if r['pending'] else (db.get(Lot,lot_id).unit_cost if lot_id else None))
   rows.append({k:r[k] for k in ['warehouse_id','product_id','warehouse_name','store','available','locked','pending','value','batches','created_at']}|{'lot_id':lot_id,'source':r['source'] if lot_id else None,'reference':r['reference'] if lot_id else None,'code':p.code,'name':p.name,'archived':bool(p.archived),'image_url':images.get(p.id),'unit_cost':price})
  return {'rows':rows,'total':totals[0],'summary':dict(zip(['available','locked','pending','value'],totals[1:]))}
class MovementBody(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 request_id:UUID
 warehouse_id:int=Field(gt=0)
 product_id:int=Field(gt=0)
 lot_id:int|None=Field(default=None,gt=0)
 kind:Literal['in','out']
 quantity:int=Field(gt=0,le=10000000,strict=True)
 unit_cost:Decimal|None=Field(default=None,ge=0,le=100000000,max_digits=18,decimal_places=4)
 note:str=Field(default='',max_length=1000)
@router.post('/movements')
def move(body:MovementBody):
 require_admin()
 with Session.begin() as db:return apply_movement(db,body)

def apply_movement(db,body:MovementBody):
 """Apply one movement inside the caller's transaction; batch failures roll back all."""
 payload=body.model_dump(mode='json');actor=principal.get()['username']
 from .shipping import shipping_lock,reserve_waiting
 shipping_lock(db)
 # Serialize retries and stock deductions, including concurrent first receipts.
 db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'stock-request:'+str(body.request_id)})
 prior=db.scalar(select(Movement).where(Movement.request_id==str(body.request_id)))
 if prior:
  if prior.detail['request']!=payload or prior.actor!=actor:raise HTTPException(409,'该操作编号已使用，请刷新后重试')
  return {'id':prior.id,'replayed':True}
 db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':f'stock:{body.warehouse_id}:{body.product_id}'})
 if not db.get(Warehouse,body.warehouse_id):raise HTTPException(404,'仓库不存在')
 p=db.scalar(select(Product).where(Product.id==body.product_id).with_for_update())
 if not p:raise HTTPException(404,'标品不存在')
 if body.kind=='in' and p.archived:raise HTTPException(409,'该标品已归档，不能新增入库')
 allocations=[];cost=Decimal(0)
 if body.kind=='in':
  if body.lot_id is not None or body.unit_cost is None:raise HTTPException(422,'入库请填写采购单价；每次入库创建新批次')
  lot=Lot(warehouse_id=body.warehouse_id,product_id=p.id,quantity=body.quantity,locked=0,pending=0,unit_cost=body.unit_cost)
  db.add(lot);db.flush();cost=body.quantity*body.unit_cost
  allocations=[{'lot_id':lot.id,'quantity':body.quantity,'unit_cost':str(body.unit_cost),'before':0,'after':body.quantity}]
 else:
  allocations,cost=allocate_out(db,body)
 m=Movement(request_id=str(body.request_id),warehouse_id=body.warehouse_id,product_id=p.id,kind=body.kind,quantity=body.quantity,cost=cost,actor=actor,note=body.note,detail={'request':payload,'allocations':allocations,'product_code':p.code,'product_name':p.name})
 db.add(m);db.flush();pk=m.id
 if body.kind=='in':reserve_waiting(db,body.warehouse_id,p.id)
 return {'id':pk,'replayed':False}

def allocate_out(db,body):
 allocations=[];cost=Decimal(0)
 cond=[Lot.warehouse_id==body.warehouse_id,Lot.product_id==body.product_id]
 if body.lot_id is not None:cond.append(Lot.id==body.lot_id)
 lots=list(db.scalars(select(Lot).where(*cond).order_by(Lot.id).with_for_update()))
 available=sum(l.quantity-l.locked for l in lots)
 if body.quantity>available:raise HTTPException(409,f'可用库存不足，当前可出库 {available} 件')
 remaining=body.quantity
 for lot in lots:
  n=min(remaining,lot.quantity-lot.locked)
  if not n:continue
  before=lot.quantity;lot.quantity-=n;remaining-=n;cost+=n*lot.unit_cost
  allocations.append({'lot_id':lot.id,'quantity':n,'unit_cost':str(lot.unit_cost),'before':before,'after':lot.quantity})
  if not remaining:break
 return allocations,cost

class TransferBody(BaseModel):
 model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
 request_id:UUID
 warehouse_id:int=Field(gt=0,strict=True)
 destination_id:int=Field(gt=0,strict=True)
 product_id:int=Field(gt=0,strict=True)
 lot_id:int|None=Field(default=None,gt=0,strict=True)
 quantity:int=Field(gt=0,le=10000000,strict=True)
 note:str=Field(default='',max_length=1000)

@router.post('/transfers')
def transfer(body:TransferBody):
 from .shipping import shipping_lock,reserve_waiting
 actor=require_admin()['username']
 source,target=body.warehouse_id,body.destination_id
 require_warehouse(source)
 require_warehouse(target)
 if source==target:raise HTTPException(422,'移入仓库不能与移出仓库相同')
 payload=body.model_dump(mode='json')
 ticket=str(body.request_id)
 with Session.begin() as db:
  shipping_lock(db)
  prior=db.scalar(select(Movement).where(Movement.request_id==ticket))
  if prior:
   if prior.actor!=actor or prior.detail.get('request')!=payload:
    raise HTTPException(409,'该操作编号已使用，请核对移库日志')
   return {'transfer_id':ticket,'replayed':True}
  warehouses={}
  for wid in sorted([source,target]):
   db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':f'stock:{wid}:{body.product_id}'})
   warehouses[wid]=db.get(Warehouse,wid)
   if not warehouses[wid]:raise HTTPException(404,'仓库不存在')
  product=db.get(Product,body.product_id,with_for_update=True)
  if not product:raise HTTPException(404,'标品不存在')
  if product.archived:raise HTTPException(409,'已归档标品不能移库')
  outgoing,cost=allocate_out(db,body)
  lots=[Lot(warehouse_id=target,product_id=product.id,source='transfer',reference=ticket,
            quantity=a['quantity'],unit_cost=Decimal(a['unit_cost'])) for a in outgoing]
  db.add_all(lots)
  db.flush()
  incoming=[]
  for a,lot in zip(outgoing,lots):
   a['destination_lot_id']=lot.id
   incoming.append({'lot_id':lot.id,'source_lot_id':a['lot_id'],'quantity':lot.quantity,
                    'unit_cost':a['unit_cost'],'before':0,'after':lot.quantity})
  detail={'request':payload,'transfer_id':ticket,'source_name':warehouses[source].name,
          'destination_name':warehouses[target].name,'product_code':product.code,'product_name':product.name}
  for wid,kind,allocations in [(source,'out',outgoing),(target,'in',incoming)]:
   db.add(Movement(request_id=ticket if kind=='out' else str(uuid4()),warehouse_id=wid,
                   product_id=product.id,kind=kind,quantity=body.quantity,cost=cost,actor=actor,
                   note=body.note,detail={**detail,'allocations':allocations}))
  db.flush()
  reserve_waiting(db,target,product.id)
  return {'transfer_id':ticket,'replayed':False}

def log_detail(m):
 detail=m.detail
 user=principal.get() or {}
 if not detail.get('transfer_id') or user.get('is_admin'):return detail
 other='destination_id' if m.kind=='out' else 'warehouse_id'
 if detail['request'][other] in user.get('warehouse_ids',[]):return detail
 # Keep the local audit trail visible without exposing another warehouse's batches.
 hidden='destination_name' if m.kind=='out' else 'source_name'
 return {**detail,hidden:'其他仓库','request':{k:v for k,v in detail['request'].items() if k not in (other,'lot_id')},
         'allocations':[{k:v for k,v in a.items() if k not in ('destination_lot_id','source_lot_id')} for a in detail['allocations']]}

@router.get('/logs')
def logs(warehouse_id:int=Query(...,gt=0),product_id:int=Query(...,gt=0),lot_id:int|None=None,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
 with Session() as db:
  cond=[Movement.warehouse_id==warehouse_id,Movement.product_id==product_id]
  if lot_id is not None:cond.append(Movement.detail['allocations'].contains([{'lot_id':lot_id}]))
  total=db.scalar(select(func.count()).select_from(Movement).where(*cond))
  rows=list(db.scalars(select(Movement).where(*cond).order_by(Movement.id.desc()).offset((page-1)*page_size).limit(page_size)))
  return {'total':total,'rows':[{k:getattr(m,k) for k in ['id','kind','quantity','cost','actor','note','created_at']}|{'detail':log_detail(m)} for m in rows]}
