"""ASIN detail projections. Local reads only; unsupported metrics stay unknown."""
from collections import defaultdict
from datetime import datetime,time,timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select
from .db import Session
from .models import Order,Item,Listing,ListingInventory,ProductLink,LocalProduct
from .mobile import scope,window,ZONES
from . import exchange_rates


def price_rows(db,listings):
    from .listing_price_state import ACTIVE,display_pricing,latest_submissions,state
    ids=[listing.id for listing in listings]
    active=latest_submissions(db,ids,ACTIVE)
    completed=latest_submissions(db,ids,('accepted','verified'))
    return [
        {'id':listing.id,'store':listing.store,'sku':listing.sku,
         'pricing':display_pricing(listing,completed.get(listing.id)),
         'pending_price':state(listing,active.get(listing.id))}
        for listing in listings
    ]


def detail_projection(asin,market,stores,period,start,end,page,page_size,currency):
    shops,_=scope(stores,market)
    a,b=window(period,market,start,end); zone=ZoneInfo(ZONES.get(market,'UTC'))
    with Session() as db:
        fx=exchange_rates.snapshot(db,currency)
        estimates={}
        def total(rows):
            values=[estimates[i.id] for o,i in rows]
            def known(key):
                amounts=[Decimal(v[key]) for v in values if v[key] is not None]
                return str(sum(amounts,Decimal(0)).quantize(Decimal('.01'))) if amounts or not rows else None
            sales=known('sales');profit=known('profit');units=sum(i.quantity for o,i in rows)
            return {'units':units,'orders':len({o.id for o,i in rows}),'sales':sales,'currency':currency,'average':str((Decimal(sales)/units).quantize(Decimal('.01'))) if sales is not None and units else None,'profit':profit,'margin':str((Decimal(profit)/Decimal(sales)*100).quantize(Decimal('.01'))) if profit is not None and sales is not None and Decimal(sales) else None,'estimated_sales':any(v['estimated'] for v in values),'sales_partial':any(v['sales'] is None for v in values),'profit_partial':any(v['profit_partial'] for v in values)}
        def load(left,right):
            rows=list(db.execute(select(Order,Item).join(Item,Item.order_pk==Order.id).where(Order.store.in_(shops),Order.marketplace==market,Item.asin==asin,Order.status.not_in(['Cancelled','Canceled','CANCELLED','CANCELED']),Order.purchased_at>=datetime.combine(left,time.min,zone),Order.purchased_at<datetime.combine(right+timedelta(days=1),time.min,zone))))
            from .mobile_order_estimates import item_estimates
            estimates.update(item_estimates(db,rows,fx))
            days=defaultdict(list);hours=defaultdict(list)
            for o,i in rows:
                stamp=o.purchased_at.astimezone(zone);days[stamp.date()].append((o,i));hours[stamp.hour].append((o,i))
            daily=[{'date':str(left+timedelta(days=n)),**total(days[left+timedelta(days=n)])} for n in range((right-left).days+1)]
            trend=[{'date':f'{h:02}:00',**total(hours[h])} for h in range(24)] if left==right else daily
            return rows,daily,trend
        rows,daily,trend=load(a,b)
        length=(b-a).days+1
        _,_,previous=load(a-timedelta(days=length),a-timedelta(days=1))
        def last_year(d):
            try:return d.replace(year=d.year-1)
            except ValueError:return d.replace(year=d.year-1,day=28)
        _,_,year=load(last_year(a),last_year(b))
        groups=defaultdict(list)
        for o,i in rows:groups[o.id].append((o,i))
        orders=[]
        for group in groups.values():
            o=group[0][0];orders.append({'id':o.id,'order_id':o.order_id,'store':o.store,'status':o.status,'purchased_at':o.purchased_at,**total(group)})
        orders.sort(key=lambda o:(o['purchased_at'],o['id']),reverse=True)
        listings=list(db.scalars(select(Listing).where(Listing.store.in_(shops),Listing.marketplace==market,Listing.asin==asin).order_by(Listing.id)))
        from .auth import principal
        user=principal.get() or {}
        can_read_prices=user.get('is_admin') or 'listing.view' in user.get('permissions',[])
        identity_listings=price_rows(db,listings) if can_read_prices else [{'id':l.id,'store':l.store,'sku':l.sku} for l in listings]
        summary={**total(rows),'net_sales':None,'b2b_units':None,'b2b_orders':None}
        return {'summary':summary,'daily':daily,'trend':trend,'previous':previous,'year':year,'orders':orders[(page-1)*page_size:page*page_size],'total':len(orders),'currency':currency,'start':a,'end':b,'identity':{'asin':asin,'title':next((l.title for l in listings if l.title),None) or (rows[0][1].title if rows else asin),'image_url':next((l.image_url for l in listings if l.image_url),None),'skus':sorted({l.sku for l in listings if l.sku} or {i.sku for o,i in rows if i.sku}),'listings':identity_listings},'inventory':inventory(db,listings,fx),'unavailable':['净销售额','B2B销量','B2B订单量','广告/促销订单构成']}


def inventory(db,listings,fx):
    from .listing_business import inventory_info
    from .listing_arrivals import arrival_info
    from .listing_local_inventory import enrich
    definitions=[('FBA可售','available'),('FBA预留','reserved'),('待调仓','transfer'),('入库中','receiving'),('标发在途','shipped'),('本地可用','local')]
    quantities={k:[] for _,k in definitions};values={k:[] for _,k in definitions};arrivals={str(d):[] for d in (15,30,60)}
    costs={lid:(pid,cost) for lid,pid,cost in db.execute(select(ProductLink.listing_pk,LocalProduct.id,LocalProduct.cost_cny).join(LocalProduct,LocalProduct.id==ProductLink.product_id).where(ProductLink.listing_pk.in_([l.id for l in listings])))}
    local=[{} for l in listings];enrich(db,listings,local);seen=set()
    local_reasons=sorted({out['local_inventory']['reason'] for out in local if out.get('local_inventory',{}).get('reason')})
    def add(key,q,cost):
        quantities[key].append(q)
        values[key].append(None if q is None else '0' if cost is None or cost==0 else exchange_rates.convert([{'amount':str(Decimal(q)*cost),'currency':'CNY'}],fx)['amount'])
    for l,out in zip(listings,local):
        info=inventory_info(db,l)
        pid,cost=costs.get(l.id,(None,None))
        for _,key in definitions[:-1]:add(key,info.get(key),cost)
        # A linked product can have multiple SKUs; don't duplicate its local lots.
        key=(l.store,pid)
        if pid is None or key not in seen:add('local',out.get('local_inventory',{}).get('available'),cost);seen.add(key)
        arrival=arrival_info(db,l)
        for d in arrivals:arrivals[d].append(arrival.get('values',{}).get(d))
    def sum_known(v):return sum(v) if v and all(x is not None for x in v) else None
    def money_sum(v):return str(sum(Decimal(x) for x in v)) if v and all(x is not None for x in v) else None
    rows=[{'name':name,'key':key,'count':sum_known(quantities[key]),'value':money_sum(values[key])} for name,key in definitions]
    stock=[r for r in rows if r['key']!='shipped']
    return {'rows':rows,'stock':sum_known([q for key,qs in quantities.items() if key!='shipped' for q in qs if q is not None]),'stock_value':money_sum([v for key,vs in values.items() if key!='shipped' for v in vs if v is not None]),'stock_partial':any(r['count'] is None or r['value'] is None for r in stock),'local_reasons':local_reasons,'arrivals':{d:sum_known(v) for d,v in arrivals.items()}}


def enrich_ranking(db,rows,shops,countries):
    from sqlalchemy import func
    from .mobile import order_scope
    from .listing_business import inventory_values
    from sqlalchemy.orm import load_only
    asins=[r['asin'] for r in rows]
    if not asins:return
    yesterday={(asin,market):units for asin,market,units in db.execute(select(Item.asin,Order.marketplace,func.sum(Item.quantity)).join(Order,Order.id==Item.order_pk).where(*order_scope(shops,countries,'yesterday',None,None),Item.asin.in_(asins)).group_by(Item.asin,Order.marketplace))}
    grouped=defaultdict(list)
    display={}
    # One scoped query replaces per-ASIN image and per-listing inventory reads.
    selected=select(Listing,ListingInventory).outerjoin(ListingInventory,ListingInventory.listing_pk==Listing.id).options(load_only(Listing.id,Listing.asin,Listing.marketplace,Listing.image_url,Listing.listing_data,raiseload=True)).where(Listing.store.in_(shops),Listing.marketplace.in_(countries),Listing.asin.in_(asins)).order_by(Listing.id)
    for listing,inv in db.execute(selected):
        key=(listing.asin,listing.marketplace);display.setdefault(key,listing)
        grouped[key].append(inventory_values(listing,inv))
    for row in rows:
        key=(row['asin'],row['marketplace']);stock=grouped[key];listing=display.get(key)
        row['image_url']=listing.image_url if listing else None;row['listing_id']=listing.id if listing else None
        row['yesterday_units']=yesterday.get(key,0)
        for field,source in [('fba_stock','available'),('fba_inbound','shipped')]:
            values=[r.get(source) for r in stock]
            row[field]=sum(values) if values and all(v is not None for v in values) else None
