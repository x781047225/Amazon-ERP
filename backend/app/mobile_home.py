"""Mobile home projections, using the same cached estimates as the desktop."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter
from sqlalchemy import select, and_, or_
from .db import Session
from .models import Order,Item,Listing,ProductLink,LocalProduct
from . import exchange_rates
from .mobile import scope,window,ZONES,MARKETS
from .order_estimates import enrich
router=APIRouter(prefix='/api/mobile')

def sales_projection(stores,markets,period,start,end,currency,comparison='current',include_ranking=True,ranking_limit=None,ranking_metric='units',include_hourly=False):
 shops,countries=scope(stores,markets);parts=[];bounds={}
 for market in countries:
  a,b=window(period,market,start,end)
  if comparison=='previous':a,b=a-timedelta(days=(b-a).days+1),a-timedelta(days=1)
  elif comparison=='year':
   a=a.replace(year=a.year-1,day=min(a.day,28) if a.month==2 else a.day)
   b=b.replace(year=b.year-1,day=min(b.day,28) if b.month==2 else b.day)
  bounds[market]=(a,b);zone=ZoneInfo(ZONES.get(market,'UTC'))
  parts.append(and_(Order.marketplace==market,Order.purchased_at>=datetime.combine(a,time.min,zone),Order.purchased_at<datetime.combine(b+timedelta(days=1),time.min,zone)))
 with Session() as db:
  fx=exchange_rates.snapshot(db,currency)
  selected_orders=select(Order).where(Order.store.in_(shops),Order.status.not_in(['Cancelled','Canceled','CANCELLED','CANCELED']),or_(*parts))
  orders=list(db.scalars(selected_orders))
  items=defaultdict(list)
  # Summary requests only need items for orders whose amount needs estimation.
  item_orders=selected_orders if include_ranking else selected_orders.where(Order.amount.is_(None))
  for i in db.scalars(select(Item).where(Item.order_pk.in_(item_orders.with_only_columns(Order.id)))):
   items[i.order_pk].append({'sku':i.sku,'asin':i.asin,'title':i.title,'quantity':i.quantity,'amount':i.amount,'currency':i.currency})
  # Existing order totals need no price/fee estimation. Only enrich missing totals.
  missing_orders=[o for o in orders if o.amount is None]
  from .order_estimates import CURRENCIES
  values={o.id:{'display_amount':str(o.amount),'display_currency':o.currency or CURRENCIES.get(o.marketplace,'EUR'),'amount_estimated':False} for o in orders if o.amount is not None}
  values.update(enrich(db,missing_orders,{o.id:items[o.id] for o in missing_orders},queue=False,include_profit=False))
  def summary(rows):
   vals=[values[o.id] for o in rows];known=[{'amount':v['display_amount'],'currency':v['display_currency']} for v in vals if v['display_amount'] is not None]
   converted=exchange_rates.convert(known,fx);missing=sum(v['display_amount'] is None for v in vals)
   return {'sales':None if rows and missing==len(rows) else converted['amount'],'orders':len(rows),'units':sum(o.quantity or 0 for o in rows),'missing_amounts':missing,'estimated_orders':sum(bool(v['amount_estimated']) for v in vals),'partial':bool(missing or converted['missing_currencies']),'missing_currencies':converted['missing_currencies']}
  days=defaultdict(list)
  # Rolling windows have the same number of local days in every market, even
  # while their calendar dates differ. Align by day within each local window.
  rolling=period in ('7','14','30')
  anchor=max((a for a,b in bounds.values()),default=None) if rolling else None
  for a,b in bounds.values():
   for n in range((b-a).days+1):days[str((anchor or a)+timedelta(days=n))]
  for o in orders:
   local_day=o.purchased_at.astimezone(ZoneInfo(ZONES.get(o.marketplace,'UTC'))).date()
   day=anchor+(local_day-bounds[o.marketplace][0]) if rolling else local_day
   days[str(day)].append(o)
  result=summary(orders)
  aligned=rolling and len(set(bounds.values()))>1
  result.update(trend=[{'date':day,**summary(rows)} for day,rows in sorted(days.items())],trend_local_aligned=aligned,currency=currency,as_of=max((o.synced_at for o in orders if o.synced_at),default=None),fx_date=fx['date'],basis='站点当地日期 · 与网页端相同的订单金额及售价估算口径')
  if include_hourly and period=='today':
   from .mobile import now
   at=now()
   zones={market:ZoneInfo(ZONES.get(market,'UTC')) for market in countries}
   hours=defaultdict(list)
   for order in orders:
    if order.purchased_at<=at:
     hours[order.purchased_at.astimezone(zones[order.marketplace]).hour].append(order)
   last_hour=max((at.astimezone(zone).hour for zone in zones.values()),default=-1) if comparison=='current' else 23
   result['hourly']=[{'hour':hour,**(summary(hours[hour]) if hour<=last_hour else {'units':None,'sales':None})} for hour in range(24)]
  if not include_ranking:return result
  ranked={}
  for o in orders:
   for i in items[o.id]:
    if not i['asin']:continue
    key=i['asin'];r=ranked.setdefault(key,{'asin':key,'title':i['title'],'units':0,'order_ids':set(),'amounts':[],'missing':False,'stores':set(),'markets':set(),'country_units':defaultdict(int)})
    r['country_units'][o.marketplace]+=i['quantity'];r['units']+=i['quantity'];r['order_ids'].add(o.id);r['stores'].add(o.store);r['markets'].add(o.marketplace)
    if i['amount'] is not None:r['amounts'].append({'amount':str(i['amount']),'currency':i['currency']})
    elif len(items[o.id])==1 and values[o.id]['display_amount'] is not None:r['amounts'].append({'amount':values[o.id]['display_amount'],'currency':values[o.id]['display_currency']})
    else:r['missing']=True
  listings=list(db.execute(select(Listing.id,Listing.asin,Listing.image_url).where(Listing.store.in_(shops),Listing.marketplace.in_(countries),Listing.asin.in_(ranked)).order_by(Listing.id))) if ranked else []
  byasin={}
  for l in listings:byasin.setdefault(l.asin,l)
  result['ranking']=[]
  for r in ranked.values():
   l=byasin.get(r['asin']);r['sales']=None if r.pop('missing') else exchange_rates.convert(r.pop('amounts'),fx)['amount'];r.pop('amounts',None)
   r['orders']=len(r.pop('order_ids'));r['stores']=sorted(r['stores']);r['markets']=sorted(r['markets']);r['image_url']=l.image_url if l else None;r['listing_id']=l.id if l else None
   result['ranking'].append(r)
  if ranking_limit is not None:
   result['ranking'].sort(key=lambda r:(-(Decimal(str(r[ranking_metric])) if r[ranking_metric] is not None else Decimal('-Infinity')),r['asin']))
   result['ranking']=result['ranking'][:ranking_limit]
  return result

@router.get('/inventory')
def inventory(stores:str='',markets:str='',currency:Literal['GBP','EUR','CNY']='GBP'):
 from .dashboard import inventory_snapshot
 from .warehouse_models import Warehouse,StockLot
 shops,countries=scope(stores,markets);groups={'FBA':{'name':'FBA','stock':0,'transit':0,'stock_value':Decimal(0),'transit_value':Decimal(0)},'本地仓':{'name':'本地仓','stock':0,'transit':0,'stock_value':Decimal(0),'transit_value':Decimal(0)}};stamps=[];fba_known=True
 def add(name,stock,transit,cost,fx):
  g=groups.setdefault(name,{'name':name,'stock':0,'transit':0,'stock_value':Decimal(0),'transit_value':Decimal(0)})
  for key,value in [('stock',stock),('transit',transit)]:
   if value is None:g[key]=None;g[key+'_value']=None
   else:
    if g[key] is not None:g[key]+=value
    amount=exchange_rates.convert([{'amount':str(Decimal(value)*cost),'currency':'CNY'}],fx)['amount'] if cost is not None else '0'
    if amount is None:g[key+'_value']=None
    elif g[key+'_value'] is not None:g[key+'_value']+=Decimal(amount)
 with Session() as db:
  fx=exchange_rates.snapshot(db,currency)
  for shop in shops:
   chosen={}
   for market in ([''] if set(countries)==set(MARKETS) else countries):
    snap,rows=inventory_snapshot(db,shop,market)
    if snap['as_of']:stamps.append(snap['as_of'])
    if snap['totals']['in_stock'] is None:fba_known=False
    for r in rows:
     key=(r['region'],r['sku'],r['data'].get('fnSku'))
     if key not in chosen or (r['marketplace']=='DE',r['synced_at'])>(chosen[key]['marketplace']=='DE',chosen[key]['synced_at']):chosen[key]=r
   costs=defaultdict(set)
   for sku,cost in db.execute(select(Listing.sku,LocalProduct.cost_cny).join(ProductLink,ProductLink.listing_pk==Listing.id).join(LocalProduct,LocalProduct.id==ProductLink.product_id).where(Listing.store==shop,Listing.marketplace.in_(countries))):costs[sku].add(cost)
   for r in chosen.values():
    d=r['data'].get('inventoryDetails') or {};reserved=d.get('reservedQuantity') or {};vals=[d.get('fulfillableQuantity'),d.get('inboundReceivingQuantity'),reserved.get('pendingTransshipmentQuantity'),reserved.get('fcProcessingQuantity')]
    stock=sum(vals) if all(type(v)==int for v in vals) else None
    cost=next(iter(costs[r['sku']])) if len(costs[r['sku']])==1 else None
    add('FBA',stock,d.get('inboundShippedQuantity'),cost,fx)
  # Warehouse ACLs remain enforced by auth's ORM criteria; shared warehouses are
  # excluded from a store-specific total because ownership cannot be attributed.
  local_available=bool(db.scalar(select(Warehouse.id).where(Warehouse.store.in_(shops)).limit(1)))
  for lot,w in db.execute(select(StockLot,Warehouse).join(Warehouse,Warehouse.id==StockLot.warehouse_id).where(Warehouse.store.in_(shops))):add('本地仓',lot.quantity,lot.pending,lot.unit_cost,fx)
 if not local_available:
  for key in ['stock','transit','stock_value','transit_value']:groups['本地仓'][key]=None
 if not fba_known:
  for key in ['stock','transit','stock_value','transit_value']:groups['FBA'][key]=None
 rows=list(groups.values())
 for g in rows:
  for suffix in ('','_value'):g['total'+suffix]=g['stock'+suffix]+g['transit'+suffix] if g['stock'+suffix] is not None and g['transit'+suffix] is not None else None
 included=rows if local_available else [groups['FBA']]
 totals={k:sum(g[k] for g in included) if included and all(g[k] is not None for g in included) else None for k in ['stock','transit','total','stock_value','transit_value','total_value']}
 return {'local_available':local_available,'warehouses':rows,'totals':totals,'as_of':min(stamps,default=None),'currency':currency,'basis':'FBA共享库存去重；本地仓按授权店铺归属。货值按已关联商品采购成本估算，未关联成本按0计入。'}
