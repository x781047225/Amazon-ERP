"""Batch, local-only ASIN metrics, scoped by seller and marketplace."""
from collections import defaultdict
from decimal import Decimal
from datetime import timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import select,text,bindparam
from .models import AdsProfile,AdsDay,FeeQuote,now
from .fee_reports import FeeReport,fee_mode,selected_fees
from .listing_business import ZONES
from . import storage_estimates

def enrich(db,rows,results):
 if not rows:return
 stores={r.store for r in rows};asins={r.asin for r in rows if r.asin};at=now()
 reports={(s.store,s.kind):s for s in db.scalars(select(FeeReport).where(FeeReport.store.in_(stores),FeeReport.kind.in_(['fees','storage','aged','ledger',*[f'planning-{m}' for m in storage_estimates.PLANNING_MARKETS]])))}
 report_index=defaultdict(list)
 for (store,kind),s in reports.items():
  for v in s.rows:
   if v['asin'] in asins:report_index[(store,kind,v['market'],v['asin'])].append(v)
 quotes={q.key:q for q in db.scalars(select(FeeQuote).where(FeeQuote.listing_id.in_([r.id for r in rows])))}
 profiles,days,costs,invalid=advertising_context(db,stores,asins,at)
 for row,out in zip(rows,results):
  month=at.astimezone(ZoneInfo(ZONES[row.marketplace])).strftime('%Y-%m')
  metric={'referral':referral_estimate(row,out.get('pricing'),quotes,at),'month':month,'fba':[],'storage':[],'aged':[],'sources':{}}
  for kind in ('fees','storage','aged'):
   s=reports.get((row.store,kind));values=report_index[(row.store,kind,row.marketplace,row.asin)]
   metric['sources'][kind]={'at':s.synced_at if s else None,'error':s.error if s else None,'stale':not s or not s.synced_at or at-s.synced_at>timedelta(hours=72)}
   if kind=='fees':
    mode=fee_mode(row.store,row.marketplace)
    groups=defaultdict(list)
    for v in values:
     amounts,basis=selected_fees(v,mode)
     groups[(v['currency'],basis)].append((v,amounts))
    for (currency,basis),entries in groups.items():
     vs=[v for v,_ in entries]
     fees=[Decimal(amount) for _,amounts in entries for amount in amounts]
     metric['fba'].append({'currency':currency,'min':str(min(fees)) if fees else None,'max':str(max(fees)) if fees else None,'measurements':list({str(v.get('measurements')):v['measurements'] for v in vs if v.get('measurements')}.values()),'size_tiers':sorted({v['size_tier'] for v in vs if v.get('size_tier')}),'basis':basis})
   else:
    groups=defaultdict(Decimal)
    for v in values:groups[(v['month'],v['currency'])]+=Decimal(v['amount'])
    metric[kind]=[{'month':m,'currency':c,'amount':str(a.quantize(Decimal('.01')))} for (m,c),a in sorted(groups.items(),reverse=True)]
  metric['storage_estimate']=storage_estimates.monthly(report_index[(row.store,'ledger',row.marketplace,row.asin)],report_index[(row.store,'storage',row.marketplace,row.asin)],at.astimezone(ZoneInfo(ZONES[row.marketplace])).date())
  metric['aged_estimate']=storage_estimates.aged(report_index[(row.store,'planning-'+row.marketplace,row.marketplace,row.asin)],row.marketplace in storage_estimates.PLANNING_MARKETS)
  for key in ('ledger','planning-'+row.marketplace):
   s=reports.get((row.store,key));metric['sources'][key]={'at':s.synced_at if s else None,'error':s.error if s else None}
  metric['advertising']=advertising_info(row,profiles,days,costs,invalid,at);out['fees']=metric


def referral_estimate(row,price_data,quotes,at):
 """Use the exact Listing/current-price cache; never fetch Amazon during list reads."""
 from .listing_business import pricing
 from .listing_income import parse_fees,quote_matches,amount
 from .order_estimates import quote_key
 from .amazon import AmazonError
 p=price_data or pricing(row,at)
 price=p.get('sale_price') if p.get('sale_status')=='active' else p.get('price')
 currency=p.get('currency')
 missing={'amount':None,'reason':'暂无当前售价的销售佣金估算，可在“计算”中获取；不使用固定佣金比例'}
 if price is None or not currency:return {**missing,'reason':'当前售价或币种缺失，无法匹配佣金估算'}
 q=quotes.get(quote_key(row.id,price,currency))
 if not q or not q.estimate or not quote_matches(row,q.estimate):return missing
 try:_,referral,_,_=parse_fees(q.estimate,currency)
 except (AmazonError,KeyError,TypeError,ValueError):return {**missing,'reason':'销售佣金缓存不完整，请重新计算'}
 return {'amount':amount(referral),'currency':currency,'price':str(price),'at':q.synced_at,
         'stale':q.status!='succeeded' or not q.synced_at or at-q.synced_at>timedelta(hours=24),
         'source':'亚马逊费用估算，按当前售价匹配；非实际扣费'}


def advertising_context(db,stores,asins,at):
 profiles=list(db.scalars(select(AdsProfile).where(AdsProfile.account.in_(stores))))
 pids=[p.id for p in profiles];days={};costs=defaultdict(Decimal);invalid=set()
 if pids and asins:
  left=at.date()-timedelta(days=32)
  days={(pid,day):fetched for pid,day,fetched in db.execute(select(AdsDay.profile_id,AdsDay.day,AdsDay.fetched_at).where(AdsDay.profile_id.in_(pids),AdsDay.level=='ad',AdsDay.day>=left))}
  stmt=text("""SELECT d.profile_id,d.day,r->>'advertisedAsin' AS asin,
     SUM(CASE WHEN r->>'cost' ~ '^[0-9]+(\\.[0-9]+)?$' THEN (r->>'cost')::numeric ELSE 0 END) AS cost,
     bool_or(r->>'cost' IS NULL OR NOT (r->>'cost' ~ '^[0-9]+(\\.[0-9]+)?$')) AS invalid
    FROM ads_days d CROSS JOIN LATERAL jsonb_array_elements(d.rows) r
    WHERE d.profile_id IN :pids AND d.level='ad' AND d.day>=:left AND r->>'advertisedAsin' IN :asins
    GROUP BY d.profile_id,d.day,r->>'advertisedAsin'""").bindparams(bindparam('pids',expanding=True),bindparam('asins',expanding=True))
  for pid,day,asin,cost,bad in db.execute(stmt,{'pids':pids,'asins':list(asins),'left':left}):
   costs[(pid,day,asin)]=cost
   if bad:invalid.add((pid,day,asin))
 return profiles,days,costs,invalid

def advertising_info(row,profiles,days,costs,invalid,at):
 ps=[p for p in profiles if p.account==row.store and ('UK' if p.country=='GB' else p.country)==row.marketplace]
 currencies={p.currency for p in ps};advertising={'currency':next(iter(currencies)) if len(currencies)==1 else None,'values':{},'synced_at':None,'scope':'SP 商品推广','note':'截至昨天的完整自然日，按广告账户时区；同 ASIN 多 SKU 合计，缺失日报不按零计算。'}
 timestamps=[]
 for label,n in [('yesterday',1),('7',7),('14',14),('30',30)]:
  total=Decimal(0);complete=bool(ps) and len(currencies)==1;covered=0
  for p in ps:
   yesterday=at.astimezone(ZoneInfo(p.timezone)).date()-timedelta(days=1)
   for offset in range(n):
    d=yesterday-timedelta(days=offset);fetched=days.get((p.id,d))
    if fetched:covered+=1;timestamps.append(fetched)
    else:complete=False
    if (p.id,d,row.asin) in invalid:complete=False
    total+=costs[(p.id,d,row.asin)]
  advertising['values'][label]={'amount':str(total.quantize(Decimal('.01'))) if complete else None,'covered':covered,'expected':n*len(ps),'complete':complete}
 advertising['synced_at']=min(timestamps) if timestamps else None
 return advertising
