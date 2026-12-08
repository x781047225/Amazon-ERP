"""Mobile order center: local reads, scoped orders, labelled estimates and settlement evidence."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select, func, or_, exists, case
from .db import Session
from .models import Order, Item, Listing, LocalProduct, ProductLink, FinanceTransaction
from .auth import require_store, principal
from .permissions import can
from .mobile import scope, order_scope
from .order_estimates import enrich as estimates, CURRENCIES
from .order_presentation import decorate_items
from .finance_returns import canonical
from .finance_records import category_expression, enrich as settlements, ratio, amount
from .finance_labels import label, fallback_products
from . import exchange_rates

router=APIRouter(prefix='/api/mobile/orders')
FIELDS=['id','store','order_id','marketplace','purchased_at','updated_at','status','fulfilled_by','amount','currency','quantity','synced_at','amount_source']

def pack(db,orders):
    by_order=defaultdict(list)
    for i in db.scalars(select(Item).where(Item.order_pk.in_([o.id for o in orders])).order_by(Item.id)):
        by_order[i.order_pk].append({k:getattr(i,k) for k in ['id','item_id','sku','asin','title','quantity','amount','currency']})
    values=estimates(db,orders,by_order,queue=False)
    decorate_items(db,orders,by_order)
    return [{**{k:getattr(o,k) for k in FIELDS},'items':by_order[o.id],'estimate':values[o.id]} for o in orders]

def sales_summary(db,filters,currency):
    # Aggregate every matching order, not just the loaded page. Cancelled sales are excluded.
    active=[*filters,func.upper(Order.status).notin_(['CANCELLED','CANCELED'])]
    native=func.coalesce(func.nullif(Order.currency,''),case(CURRENCIES,value=Order.marketplace,else_='EUR'))
    amounts=defaultdict(lambda:Decimal(0));counts=defaultdict(int)
    for ccy,value,count in db.execute(select(native,func.sum(Order.amount),func.count()).where(*active,Order.amount.is_not(None)).group_by(native)):
        amounts[ccy]+=value;counts[ccy]+=count
    missing=list(db.scalars(select(Order).where(*active,Order.amount.is_(None))))
    items=defaultdict(list)
    if missing:
        for i in db.scalars(select(Item).where(Item.order_pk.in_([o.id for o in missing]))):
            items[i.order_pk].append({k:getattr(i,k) for k in ['sku','asin','quantity','amount','currency']})
    unknown=0;estimated=False
    for value in estimates(db,missing,items,queue=False,include_profit=False).values():
        if value['display_amount'] is None:unknown+=1;continue
        ccy=value['display_currency'];amounts[ccy]+=Decimal(value['display_amount']);counts[ccy]+=1
        estimated|=value['amount_estimated']
    fx=exchange_rates.snapshot(db,currency);value=Decimal(0);known=0
    for ccy,subtotal in amounts.items():
        converted=exchange_rates.convert([{'amount':str(subtotal),'currency':ccy}],fx)['amount']
        if converted is None:unknown+=counts[ccy]
        else:value+=Decimal(converted);known+=counts[ccy]
    return {'amount':str(value.quantize(Decimal('.01'))) if known or not unknown else None,'currency':currency,'estimated':estimated,'partial':unknown>0,'missing_orders':unknown}

@router.get('')
def orders(stores:str='',markets:str='',period:Literal['today','yesterday','7','14','30','custom']='today',start:date|None=None,end:date|None=None,status:str='',q:str='',currency:Literal['GBP','EUR','CNY','USD']='GBP',page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
    shops,countries=scope(stores,markets)
    filters=order_scope(shops,countries,period,start,end)
    # The order center includes cancellations; only sales metrics exclude them.
    del filters[1]
    if status:
        allowed={'PENDING':['PENDING','PENDING_AVAILABILITY'],'UNSHIPPED':['UNSHIPPED'],'PARTIALLY_SHIPPED':['PARTIALLY_SHIPPED','PARTIALLYSHIPPED'],'SHIPPED':['SHIPPED'],'CANCELLED':['CANCELLED','CANCELED']}
        if status not in allowed:raise HTTPException(422,'订单状态无效')
        filters.append(func.upper(Order.status).in_(allowed[status]))
    if q:
        pattern='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        matches=exists(select(Item.id).where(Item.order_pk==Order.id,or_(Item.sku.ilike(pattern,escape='\\'),Item.asin.ilike(pattern,escape='\\'),Item.title.ilike(pattern,escape='\\'))))
        filters.append(or_(Order.order_id.ilike(pattern,escape='\\'),matches))
    with Session() as db:
        total=db.scalar(select(func.count()).select_from(Order).where(*filters))
        rows=list(db.scalars(select(Order).where(*filters).order_by(Order.purchased_at.desc(),Order.id.desc()).offset((page-1)*page_size).limit(page_size)))
        units=db.scalar(select(func.coalesce(func.sum(Order.quantity),0)).where(*filters))
        return {'rows':pack(db,rows),'total':total,'units':units,'sales':sales_summary(db,filters,currency),'page':page,'page_size':page_size,'basis':'按站点当地下单日期；金额含售价预估'}

def total(values):
    values=list(values)
    return str(sum((Decimal(str(v)) for v in values),Decimal(0)).quantize(Decimal('.01'))) if values and all(v is not None for v in values) else None

def lines(data,fx):
    out=[]
    def walk(nodes,depth=0,prefix=''):
        for n in nodes or []:
            name=label(n.get('breakdownType'));path=prefix+' / '+name if prefix else name
            out.append({'label':name,'path':path,'depth':depth,'amount':amount(n.get('breakdownAmount'),fx)})
            walk(n.get('breakdowns'),depth+1,path)
    if data.get('breakdowns'):walk(data['breakdowns'])
    else:
        for i in data.get('items',[]):walk(i.get('breakdowns'),0,i.get('description') or '商品')
    return out

@router.get('/{pk}')
def detail(pk:int):
    with Session() as db:
        o=db.get(Order,pk)
        if not o:raise HTTPException(404,'订单不存在或无权限')
        require_store(o.store)
        result=pack(db,[o])[0]
        if not can(principal.get(),'finance.records'):
            return {**result,'settlement':{'available':False,'reason':'没有结算明细查看权限，当前显示订单预估'}}
        fx=exchange_rates.snapshot(db,result['estimate']['display_currency'])
        pairs=list(db.execute(select(FinanceTransaction,category_expression()).where(FinanceTransaction.store==o.store,FinanceTransaction.order_id==o.order_id,or_(FinanceTransaction.marketplace==o.marketplace,FinanceTransaction.marketplace.is_(None)))))
        categories={r.id:c for r,c in pairs}
        rows=canonical([r for r,c in pairs])
        enriched=settlements(db,rows,categories,fx)
        records=[]
        for r in sorted(rows,key=lambda r:(r.posted_at,r.id),reverse=True):
            v=enriched[r.id]
            records.append({'id':r.id,'transaction_id':r.transaction_id,'type':label(r.transaction_type),'status':r.status,'posted_at':r.posted_at,'net':amount({'currencyAmount':r.amount,'currencyCode':r.currency},fx),'lines':lines(r.data,fx),**{k:v.get(k) for k in ['category','sales_amount','product_tax','sales_commission','fulfillment_fee','purchase_cost','freight_cost','settlement_gross_profit','calculation_notes']}})
        sales=[r for r in records if r['category']=='sales' and r['status']=='RELEASED']
        released_rows=[r for r in rows if categories[r.id]=='sales' and r.status=='RELEASED']
        released_units=sum(i.get('quantity') or 0 for r in released_rows for i in fallback_products(r.data))
        complete=bool(sales) and released_units>=o.quantity and not any(categories[r.id]=='sales' and r.status=='DEFERRED' for r in rows)
        sale=total(r['sales_amount'] for r in sales);gross=total(r['settlement_gross_profit'] for r in sales)
        result['settlement']={'available':True,'records':records,'currency':fx['currency'],'complete':complete,'released_units':released_units,'sales':sale,'net':total(r['net'] for r in sales),'profit':gross,'margin':ratio(gross,sale),'notes':'已释放销售回款已含平台扣费，减采购及头程得到销售毛利；退款和其他交易分笔展示，不重复计入。'}
        return result
