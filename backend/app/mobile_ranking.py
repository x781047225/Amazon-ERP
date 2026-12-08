"""Local mobile leaderboard; each sale belongs to exactly one dimension bucket."""
from collections import Counter,defaultdict
from decimal import Decimal
from sqlalchemy import select
from .db import Session
from .models import Order,Item,Listing
from .mobile import scope,order_scope
from .listing_business import pricing
from .settings import MARKETS
from .order_estimates import CURRENCIES
from . import exchange_rates


def parent_asin(listing,by_sku):
    """Use only the matching shop/market's persisted variation relationship."""
    if not listing:return None
    parents=set()
    for data in (listing.catalog_data or {},listing.listing_data or {}):
        for group in data.get('relationships') or []:
            if group.get('marketplaceId') not in (None,MARKETS.get(listing.marketplace)):continue
            for relation in group.get('relationships') or [group]:
                if relation.get('type')!='VARIATION':continue
                parents.update(relation.get('parentAsins') or [])
                for sku in relation.get('parentSkus') or []:
                    p=by_sku.get((listing.store,listing.marketplace,sku))
                    if p and p.asin:parents.add(p.asin)
    return next(iter(parents)) if len(parents)==1 else None


def ranking_projection(stores,markets,period,start,end,currency,dimension,metric,page,page_size):
    shops,countries=scope(stores,markets)
    with Session() as db:
        pairs=list(db.execute(select(Order,Item).join(Item,Item.order_pk==Order.id).where(*order_scope(shops,countries,period,start,end))))
        listings=list(db.scalars(select(Listing).where(Listing.store.in_(shops),Listing.marketplace.in_(countries)).order_by(Listing.id)))
        by_sku={(l.store,l.marketplace,l.sku):l for l in listings}
        by_asin=defaultdict(list)
        for l in listings:by_asin[(l.store,l.marketplace,l.asin)].append(l)
        # The join above includes every item of each scoped order. Count those
        # rows directly; expanding all order IDs exceeds PostgreSQL's bind limit.
        counts=Counter(o.id for o,i in pairs)
        fx=exchange_rates.snapshot(db,currency);prices={};parents={};buckets={}
        for o,i in pairs:
            l=by_sku.get((o.store,o.marketplace,i.sku))
            if l and l.asin!=i.asin:l=None
            candidates=by_asin.get((o.store,o.marketplace,i.asin),[])
            display=l or (candidates[0] if candidates else None)
            parent=None
            if dimension=='parent':
                if display and display.id not in parents:parents[display.id]=parent_asin(display,by_sku)
                parent=parents.get(display.id) if display else None
            identity=o.store if dimension=='store' else parent or i.asin or ('SKU:'+str(i.sku or i.id))
            key=(identity,o.marketplace)
            r=buckets.setdefault(key,{'key':dimension+'|'+identity+'|'+o.marketplace,'name':identity,'asin':identity if dimension!='store' else None,'marketplace':o.marketplace,'title':display.title if display else i.title,'image_url':display.image_url if display and dimension!='store' else None,'units':0,'sales':Decimal(0),'known':0,'missing':0,'estimated':False,'parent_missing':dimension=='parent' and not parent,'stores':set(),'asins':set(),'order_ids':set()})
            r['units']+=i.quantity or 0;r['stores'].add(o.store);r['asins'].add(i.asin);r['order_ids'].add(o.id)
            value=i.amount;ccy=i.currency or o.currency or CURRENCIES.get(o.marketplace,'EUR')
            if value is None and counts.get(o.id)==1:value=o.amount;ccy=o.currency or CURRENCIES.get(o.marketplace,'EUR')
            if value is None and l:
                if l.id not in prices:prices[l.id]=pricing(l)
                p=prices[l.id];unit=p.get('sale_price') if p.get('sale_status')=='active' else p.get('price')
                if unit is not None and Decimal(str(unit))>0:value=Decimal(str(unit))*(i.quantity or 0);ccy=p.get('currency');r['estimated']=True
            conversion=exchange_rates.convert([{'amount':str(value),'currency':ccy}],fx) if value is not None and ccy else {}
            converted=conversion.get('amount') if not conversion.get('missing_currencies') else None
            if converted is None:r['missing']+=1
            else:r['sales']+=Decimal(converted);r['known']+=1
        rows=[]
        for r in buckets.values():
            r['orders']=len(r.pop('order_ids'));r['child_count']=len(r.pop('asins')-{None});r['stores']=sorted(r['stores']);r['sales_partial']=bool(r['missing']);r['sales']=str(r['sales']) if r.pop('known') else None;r.pop('missing');rows.append(r)
        rows.sort(key=lambda r:(-(Decimal(str(r[metric])) if r[metric] is not None else Decimal('-Infinity')),r['name'],r['marketplace']))
        return {'rows':rows[(page-1)*page_size:page*page_size],'total':len(rows),'page':page,'page_size':page_size,'currency':currency,'dimension':dimension,'metric':metric,'basis':'按站点当地日期及国家分组；销售额含售价预估；父级关系缺失时单列子ASIN'}
