"""SKU profitability from local financial evidence, never from order profit totals.

Item amounts are attributed only to their explicit SKU. Account amounts and any
unreconciled remainder remain separate. No proportional SKU allocation or remote writes.
"""
import json
from pathlib import Path
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal,localcontext
from zoneinfo import ZoneInfo
from fastapi import APIRouter,HTTPException,Query
from sqlalchemy import select
from .db import Session
from .auth import require_store
from .models import FinanceTransaction as Transaction,Listing,LocalProduct,ProductLink
from .finance_records import category_expression
from .finance_returns import canonical
from .dashboard_financials import local_day
from .listing_business import ZONES
from . import exchange_rates

router=APIRouter(prefix='/api/finance/analysis')
COLUMNS=json.loads(Path(__file__).with_name('profit_columns.json').read_text())
ZERO=Decimal(0)
# Leaf / aggregate evidence mapped to the supplied Amazon report's field groups.
CODE_GROUP={
 'Commission':177,'ReferralFee':177,'FixedClosingFee':185,'VariableClosingFee':193,
 'DigitalServicesFeeFBA':209,'DigitalServicesFee':217,
 'FBAPerUnitFulfillmentFee':27,'FBAFulfillmentFee':27,'LowInventoryLevelFee':35,
 'FuelAndInflationSurcharge':43,'FBAInboundTransportationFee':104,'FBAInboundPlacementServiceFee':128,
 'FBAInboundDefectFee':136,'FBAPrepFee':144,'StorageFee':240,'FBAStorageFee':240,
 'FBAMonthlyStorageFee':240,'FBAStorageBilling':240,'StorageRenewalBilling':240,
 'StorageUtilizationSurcharge':248,'FBALongTermStorageFee':256,'LongTermStorageFee':256,
 'AgedInventorySurcharge':256,'FBALongTermStorageBilling':256,
 'AWDInboundProcessingFee':277,'AWDOutboundProcessingFee':285,'AWDTransportationFee':293,'AWDStorageFee':301,
 'RefundCommission':324,'FBACustomerReturnFee':340,'FBACustomerReturnPerUnitFee':340,
 'FBARemovalFee':348,'FBADisposalFee':356,'FBADisposal':356,
 'LiquidationProcessingFee':364,'LiquidationReferralFee':372,
 'AdvertisingFee':403,'ProductAdsPayment':403,'ADVERTISING':403,'LightningDealFee':411,'CouponFee':435,
 'FBAInventoryReimbursement':482,'FBAReversedReimbursement':482,'INVENTORY_REIMBURSEMENTS':482,
 'WAREHOUSE_DAMAGE':482,'WAREHOUSE_LOST':482,'REVERSAL_REIMBURSEMENT':482,'COMPENSATED_CLAWBACK':482,
 'SAFETReimbursement':498,
}
PARENTS={27:21,35:21,43:21,51:21,59:21,67:21,75:21,81:21,89:21,
 **{i:98 for i in (104,112,120,128,136,144,152,158,164)},
 **{i:171 for i in (177,185,193,201,209,217,225)},
 **{i:234 for i in (240,248,256,264)},**{i:271 for i in (277,285,293,301,309)},
 **{i:318 for i in (324,332,340,348,356,364,372,380,388)},
 **{i:397 for i in (403,411,419,427,435,443,451,457,463,469)},
 **{i:476 for i in range(482,635,8)}}
GROUP_START={c['group']:int(c['key'][1:]) for c in reversed(COLUMNS)}
INCOME={'OurPricePrincipal','Principal','ProductCharges','Shipping','ShippingPrincipal','ShippingCharge','GiftwrapPrincipal','GiftWrap','PromoRebates','OurPriceDiscount','ShippingDiscount'}
NON_OPERATING=('transfer','reserve','disbursement','loan','debt')

def amount(raw,fx):
 if not isinstance(raw,dict) or raw.get('currencyAmount') is None:return None
 try:
  v=Decimal(str(raw['currencyAmount']));c=raw.get('currencyCode');target=fx['currency']
  if not v.is_finite() or not c:return None
  if c==target or v==0:return v
  rates=fx['rates']
  if c not in rates or target not in rates:return None
  return v/Decimal(str(rates[c]))*Decimal(str(rates[target]))
 except (ArithmeticError,ValueError):return None

def dec(value):return None if value is None else Decimal(str(value))
def rounded(value):
 if value is None or not value.is_finite():return None
 with localcontext() as ctx:
  ctx.prec=max(28,value.adjusted()+4)
  return str(value.quantize(Decimal('.01')))

def change(current,previous):
 # Currency conversion can leave cancellation residue such as 6E-27.
 # Compare monetary totals at displayed currency precision, never divide by residue.
 if current is None or previous is None:return None
 current=Decimal(rounded(current));previous=Decimal(rounded(previous))
 return (current-previous)/previous*100 if previous else None
def empty():return {'values':defaultdict(lambda:ZERO),'seen':set(),'missing':set(),'units':ZERO,'refunds':ZERO,'quantity_missing':False,'count':0,'notes':set()}
def add(a,key,value):
 a['seen'].add(key)
 if value is None:a['missing'].add(key)
 else:a['values'][key]+=value

def extract(data,net,cat,fx):
 """Stop on mapped parents so summary and child Base amounts are never summed twice."""
 out=defaultdict(lambda:ZERO);missing=set();observed=set()
 def put(key,value):
  observed.add(key)
  if value is None:missing.add(key)
  else:out[key]+=value
 def walk(nodes):
  for n in nodes or []:
   code=n.get('breakdownType','');v=dec(amount(n.get('breakdownAmount'),fx))
   if code in ('ProductCharges','Shipping','GiftWrap') and n.get('breakdowns'):walk(n['breakdowns'])
   elif code in INCOME:put(13,v)
   elif code in CODE_GROUP:
    key=201 if cat=='refund' and code in ('Commission','ReferralFee') else CODE_GROUP[code]
    put(key,None if v is None else -v)
   elif n.get('breakdowns'):walk(n['breakdowns'])
   else:put(476,None if v is None else -v)
 walk(data.get('breakdowns'))
 if not observed:
  if cat in ('sales','refund'):
   put(13,None);put(476,None)
  else:
   description=data.get('description','')
   key=CODE_GROUP.get(description,{'advertising':397,'storage':234,'reimbursement':482}.get(cat,476))
   put(key,None if net is None else -net)
 # The remainder stays visible rather than disappearing from reconciliation.
 if net is not None and not missing:
  classified=out[13]-sum(v for k,v in out.items() if k!=13)
  if classified!=net:put(476,classified-net)
 for key in list(observed):
  parent=PARENTS.get(key)
  if parent:
   observed.add(parent);out[parent]+=out[key]
   if key in missing:missing.add(parent)
 return out,observed,missing

def accumulate(a,data,net,cat,qty,fx,cost=None):
 a['count']+=1;add(a,6,net)
 vals,seen,missing=extract(data,net,cat,fx)
 for key in seen:add(a,key,None if key in missing else vals[key])
 if cat in ('sales','refund'):
  if qty is None:a['quantity_missing']=True
  elif cat=='sales':a['units']+=qty
  else:a['refunds']+=qty
  if cat=='sales':add(a,14,None if 13 in missing else vals[13])
  # Purchase cost is estimated from maintained unit cost, with provenance exposed.
  # Refund inventory disposition is not provided by this report: do not guess recovery.
  if cat=='sales':
   if cost is None or qty is None:
    add(a,643,None)
    a['notes'].add('所售商品成本未维护或数量缺失；净收入仅含已知平台收支')
   else:
    add(a,643,cost*qty);add(a,6,-cost*qty);a['notes'].add('所售商品成本按当前标品采购单价估算')
  elif qty:
   a['notes'].add('退款库存成本回收未计入，净收入按已知平台收支及销售成本计算')

def merge(target,source):
 target['count']+=source['count'];target['seen']|=source['seen'];target['missing']|=source['missing'];target['notes']|=source['notes']
 target['units']+=source['units'];target['refunds']+=source['refunds'];target['quantity_missing']|=source['quantity_missing']
 for k,v in source['values'].items():target['values'][k]+=v

def value(a,k):return None if not a or k not in a['seen'] or k in a['missing'] else a['values'][k]
def ratio(n,d):return n/d*100 if n is not None and d is not None and d>0 else None

def cells(a,previous=None,all_sales=None,previous_sales=None):
 result={};qty=None if a['quantity_missing'] else a['units']-a['refunds']
 sale=value(a,13);gross=value(a,14)
 for col in COLUMNS:
  key=int(col['key'][1:]);base=GROUP_START[col['group']];label=col['label'];v=value(a,base)
  if base==13:
   v={13:sale,14:value(a,14),15:sale/qty if sale is not None and qty is not None and qty>0 else None,16:None if a['quantity_missing'] else a['units'],17:None if a['quantity_missing'] else a['refunds'],18:qty,19:ratio(a['refunds'],a['units']) if not a['quantity_missing'] else None}.get(key)
  elif label=='每件商品':
   denominator=qty if base==6 else (None if a['quantity_missing'] else a['units'])
   v=v/denominator if v is not None and denominator is not None and denominator>0 else None
  elif '数量' in label:v=(qty if base==6 else a['units']) if v is not None and not a['quantity_missing'] else None
  elif label=='与上一周期相比的变化':
   v=change(v,value(previous,base))
  elif label=='销售百分比（收入）':v=ratio(v,all_sales if base==6 else gross)
  elif label=='销售总额（收入）与上一周期相比的变化':
   current=ratio(v,all_sales if base==6 else gross);old=ratio(value(previous,base),previous_sales if base==6 else value(previous,14));v=current-old if current is not None and old is not None else None
  elif label!='总计':v=None
  # Charged-unit counts are not supplied per individual fee by Finances.
  if label=='已收费商品数量':v=None
  result[col['key']]=rounded(v)
 return result

def calculate(db,store,market,start,end,currency):
 fx=exchange_rates.snapshot(db,currency);previous_start=start-(end-start)-timedelta(days=1)
 t=Transaction;day=local_day(t.posted_at,t.marketplace)
 conditions=[t.store==store,t.status=='RELEASED',day>=previous_start,day<=end]
 if market:conditions.append(t.marketplace==market)
 records=db.execute(select(t,category_expression()).where(*conditions)).all()
 grouped=defaultdict(list);cats={r.id:c for r,c in records}
 for r,_ in records:grouped[(r.order_id,r.marketplace)].append(r)
 records=[r for group in grouped.values() for r in canonical(group)]
 listings={};costs={}
 listing_query=select(Listing.marketplace,Listing.sku,Listing.title,Listing.asin,Listing.image_url,Listing.brand,LocalProduct.cost_cny).outerjoin(ProductLink,ProductLink.listing_pk==Listing.id).outerjoin(LocalProduct,LocalProduct.id==ProductLink.product_id).where(Listing.store==store)
 if market:listing_query=listing_query.where(Listing.marketplace==market)
 for m,sku,title,asin,image,brand,cost in db.execute(listing_query):
  listings[(m,sku)]={'name':title,'asin':asin,'image':image,'brand':brand}
  costs[(m,sku)]=dec(amount({'currencyCode':'CNY','currencyAmount':cost},fx)) if cost is not None else None
 current=defaultdict(empty);previous=defaultdict(empty);points=defaultdict(empty);excluded=0
 for r in records:
  if any(x in (r.transaction_type+' '+str(r.data.get('description') or '')).lower() for x in NON_OPERATING):excluded+=1;continue
  label=str(r.posted_at.astimezone(ZoneInfo(ZONES.get(r.marketplace,'Europe/Berlin'))).date())
  buckets=current if label>=str(start) else previous;cat=cats[r.id];net=dec(amount({'currencyAmount':r.amount,'currencyCode':r.currency},fx))
  entries=[];allocated=ZERO;unknown=False;raw_items=r.data.get('items') or []
  for item in raw_items:
   contexts=[c for c in item.get('contexts',[]) if c.get('sku')]
   if len(contexts)!=1:continue
   c=contexts[0];item_net=dec(amount(item.get('totalAmount'),fx))
   if item_net is None and len(raw_items)==1:item_net=net
   if item_net is None:unknown=True
   else:allocated+=item_net
   qty=c.get('quantityShipped');qty=Decimal(str(qty)) if isinstance(qty,(int,float)) and not isinstance(qty,bool) and qty>0 else None
   data=item
   if len(raw_items)==1 and not item.get('breakdowns'):data=r.data
   entries.append(((r.marketplace or '',c['sku']),data,item_net,qty))
  if not entries:entries=[((r.marketplace or '',''),r.data,net,None)]
  elif unknown or net is None:
   # Unknown attribution cannot safely be reconciled by subtraction.
   entries=[((r.marketplace or '',''),r.data,net,None)]
  elif net!=allocated:entries.append(((r.marketplace or '',''),{'description':'未分配账户调整'},net-allocated,None))
  for key,data,n,qty in entries:
   a=empty();entry_cat='other' if data.get('description')=='未分配账户调整' else cat
   accumulate(a,data,n,entry_cat,qty,fx,costs.get(key));merge(buckets[key],a)
   if label>=str(start):merge(points[label],a)
 total=empty();old_total=empty()
 for a in current.values():merge(total,a)
 for a in previous.values():merge(old_total,a)
 rows=[]
 for (m,sku),a in current.items():
  rows.append({'id':m+'|'+sku,'store':store,'marketplace':m,'sku':sku,'name':'账户费用 / 未分配到 SKU' if not sku else sku,**listings.get((m,sku),{}),'notes':sorted(a['notes']),'values':cells(a,previous.get((m,sku)),value(total,14),value(old_total,14))})
 rows.sort(key=lambda r:(r['values']['c6'] is not None,Decimal(r['values']['c6'] or '0')),reverse=True)
 return {'rows':rows,'total':len(rows),'summary':cells(total,old_total,value(total,14),value(old_total,14)),
  'points':[{'date':str(start+timedelta(days=i)),'values':cells(points.get(str(start+timedelta(days=i)),empty()))} for i in range((end-start).days+1)],
  'source_status':'unreconciled','columns':COLUMNS,'start':str(start),'end':str(end),'currency':currency,'fx_date':fx.get('date'),'excluded':excluded,
  'notes':sorted(total['notes']),'basis':'按已释放流水的站点当地入账日期计算；费用为正数、赔偿及费用退回为负数。账户费用单列，不按销量摊分。未获取的细项显示 —，不代表没有费用。'}

@router.get('')
def analysis(store:str,start:date,end:date,marketplace:str='',currency:str='CNY'):
 require_store(store)
 if start>end or (end-start).days>365:raise HTTPException(422,'请选择1至366天的日期范围')
 if currency not in ('CNY','GBP','EUR'):raise HTTPException(422,'币种无效')
 if marketplace and marketplace not in ZONES:raise HTTPException(422,'国家无效')
 with Session() as db:return calculate(db,store,marketplace,start,end,currency)
