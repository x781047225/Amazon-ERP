"""Read-only mobile projections of persisted ERP business data.

No synthetic metrics and no upstream Amazon requests. Existing write APIs retain
permission checks, optimistic concurrency and durable job handling.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select, func, and_, or_, cast, Date, distinct
from .db import Session
from .models import Order, Item, Listing, now
from .auth import allowed_stores, require_store
from .settings import ORDER_MARKETS as MARKETS
from .listing_business import ZONES
from . import exchange_rates

router = APIRouter(prefix='/api/mobile')

def scope(stores, markets):
    selected = list(dict.fromkeys(s for s in stores.split(',') if s)) if stores else allowed_stores()
    for s in selected: require_store(s)
    countries = list(dict.fromkeys(s for s in markets.split(',') if s)) if markets else list(MARKETS)
    if any(c not in MARKETS for c in countries): raise HTTPException(422, '未知国家')
    return selected, countries

def window(period, market, start=None, end=None):
    today = now().astimezone(ZoneInfo(ZONES.get(market, 'UTC'))).date()
    if period == 'month': return today.replace(day=1), today
    if period == 'last_month':
        finish=today.replace(day=1)-timedelta(days=1)
        return finish.replace(day=1),finish
    if period == 'custom':
        if not start or not end or start > end or (end-start).days > 365:
            raise HTTPException(422, '请选择有效的起止日期，最长 366 天')
        return start, end
    finish = today if period == 'today' else today-timedelta(days=1)
    return finish-timedelta(days=int(period)-1) if period in ('7','14','30') else finish, finish

def order_scope(stores, markets, period, start, end):
    parts=[]
    for market in markets:
        a,b=window(period,market,start,end); zone=ZoneInfo(ZONES.get(market,'UTC'))
        parts.append(and_(Order.marketplace==market, Order.purchased_at>=datetime.combine(a,time.min,zone), Order.purchased_at<datetime.combine(b+timedelta(days=1),time.min,zone)))
    return [Order.store.in_(stores), Order.status.not_in(['Cancelled','Canceled','CANCELLED','CANCELED']), or_(*parts)]

def amount(value, currency, missing, fx):
    if missing or value is None or not currency: return None
    return exchange_rates.convert([{'amount':str(value),'currency':currency}],fx)['amount']

@router.get('/options')
def options():
    return {'stores':allowed_stores(), 'markets':list(MARKETS)}

@router.get('/sales')
def sales(stores:str='', markets:str='', period:Literal['today','yesterday','7','14','30','month','last_month','custom']='today', start:date|None=None, end:date|None=None, currency:Literal['GBP','EUR','CNY','USD']='GBP',comparison:Literal['current','previous','year']='current',include_ranking:bool=True,ranking_limit:int|None=Query(None,ge=1,le=100),ranking_metric:Literal['units','orders','sales']='units',include_hourly:bool=False):
    from .mobile_home import sales_projection
    return sales_projection(stores,markets,period,start,end,currency,comparison,include_ranking=include_ranking,ranking_limit=ranking_limit,ranking_metric=ranking_metric,include_hourly=include_hourly)

@router.get('/statistics')
def statistics(stores:str='', markets:str='', period:Literal['today','yesterday','7','14','30','month','last_month','custom']='today', start:date|None=None, end:date|None=None, currency:Literal['GBP','EUR','CNY','USD']='GBP', q:str='', asin:str='', page:int=Query(1,ge=1), page_size:int=Query(20,ge=1,le=100)):
    shops,countries=scope(stores,markets); filters=order_scope(shops,countries,period,start,end)
    filters.append(Item.asin.is_not(None))
    if asin: filters.append(Item.asin==asin)
    if q:
        pattern='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        filters.append(or_(Item.asin.ilike(pattern),Item.title.ilike(pattern),Item.sku.ilike(pattern)))
    with Session() as db:
        fx=exchange_rates.snapshot(db,currency)
        grouped=select(Item.asin.label('asin'),Order.marketplace.label('marketplace'),func.max(Item.title).label('title'),func.sum(Item.quantity).label('units'),func.count(distinct(Order.id)).label('orders'),func.sum(Item.amount).label('sales'),func.min(Item.currency).label('currency'),(func.count(Item.id)-func.count(Item.amount)).label('missing'),func.count(distinct(Item.currency)).label('currencies'),func.array_agg(distinct(Order.store)).label('stores')).join(Order,Order.id==Item.order_pk).where(*filters).group_by(Item.asin,Order.marketplace).subquery()
        total=db.scalar(select(func.count()).select_from(grouped))
        rows=[dict(r) for r in db.execute(select(grouped).order_by(grouped.c.units.desc(),grouped.c.asin,grouped.c.marketplace).offset((page-1)*page_size).limit(page_size)).mappings()]
        for r in rows:
            r['sales']=amount(r['sales'],r['currency'],r['missing'] or r['currencies']!=1,fx);r['currency']=currency
        from .mobile_statistics import enrich_ranking
        enrich_ranking(db,rows,shops,countries)
        return {'rows':rows,'total':total,'page':page,'page_size':page_size,'currency':currency,'basis':'已同步订单商品 · 按站点当地日期'}

@router.get('/products')
def products(stores:str='',markets:str='',q:str='',asin:str='',page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
    from .listing_api import listing_filters
    from .listing_query import sort_totals
    from . import listing_business,listing_service
    shops,countries=scope(stores,markets)
    filters=listing_filters(q=q)+[Listing.store.in_(shops),Listing.marketplace.in_(countries)]
    if asin:filters.append(Listing.asin==asin)
    with Session() as db:
        total=db.scalar(select(func.count()).select_from(Listing).where(*filters))
        today_sales=sort_totals(now(),'today')
        ranked=select(Listing).outerjoin(today_sales,and_(today_sales.c.store==Listing.store,today_sales.c.marketplace==Listing.marketplace,today_sales.c.sku==Listing.sku,today_sales.c.asin==Listing.asin))
        rows=list(db.scalars(ranked.where(*filters).order_by(func.coalesce(today_sales.c.units,0).desc(),Listing.id).offset((page-1)*page_size).limit(page_size)))
        return {'rows':listing_business.enrich(db,rows,[listing_service.summary(r) for r in rows]),'total':total,'page':page,'page_size':page_size}

@router.get('/advertising-summary')
def advertising_summary(stores:str='',markets:str='',period:Literal['yesterday','7','14','30','month','last_month','custom']='7',start:date|None=None,end:date|None=None,currency:Literal['GBP','EUR','CNY','USD']='GBP',comparison:Literal['current','previous']='current'):
    from .dashboard_ads import advertising_days,combine
    shops,countries=scope(stores,markets); points={};expected=0;received=0
    with Session() as db:
        fx=exchange_rates.snapshot(db,currency)
        for shop in shops:
            for market in countries:
                a,b=window(period,market,start,end)
                if comparison=='previous':a,b=a-timedelta(days=(b-a).days+1),a-timedelta(days=1)
                # Daily reporting only: don't label today's partial report as live data.
                days,profiles=advertising_days(db,shop,market,a,b,fx)
                expected+=(b-a).days+1 if profiles else 0
                for day,row in days.items():
                    points.setdefault(day,[]).append(row);received+=int(row['complete'])
        trend=[{'date':d.isoformat(),**combine(rows)} for d,rows in sorted(points.items())]
        summary=combine([r for rows in points.values() for r in rows])
        return {'summary':summary,'trend':trend,'currency':currency,'complete':bool(expected) and received==expected,'days':received,'expected':expected,'basis':'已同步广告日报'}

@router.get('/statistics-detail')
def statistics_detail(asin:str,market:str,stores:str='',period:Literal['today','yesterday','7','14','30','month','last_month','custom']='7',start:date|None=None,end:date|None=None,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),currency:Literal['GBP','EUR','CNY','USD']='GBP'):
    from .mobile_statistics import detail_projection
    return detail_projection(asin,market,stores,period,start,end,page,page_size,currency)

@router.get('/financials')
def financials(stores:str='',markets:str='',period:Literal['today','yesterday','7','14','30','month','last_month','custom']='7',start:date|None=None,end:date|None=None,currency:Literal['GBP','EUR','CNY']='GBP',comparison:Literal['current','previous']='current'):
    from decimal import Decimal
    from .dashboard_financials import financials as cached_financials, window as financial_window
    shops,countries=scope(stores,markets);parts=[];daily={}
    for shop in shops:
        for market in ([''] if set(countries)==set(MARKETS) else countries):
            if period=='custom':window(period,market or 'DE',start,end)
            a,b=window(period,market or 'DE',start,end) if period in ('month','last_month') else financial_window(period,start,end,market,now())
            if comparison=='previous':a,b=a-timedelta(days=(b-a).days+1),a-timedelta(days=1)
            result=cached_financials(store=shop,marketplace=market,currency=currency,period='custom' if comparison=='previous' or period in ('month','last_month') else period,start=a,end=b,refresh=False)
            parts.append(result['summary'])
            for point in result.get('points',[]):daily.setdefault(point['label'],[]).append(point)
    keys=['sales','estimated_profit','settlement_profit','gross_profit','orders','units','unknown_sales','unknown_estimates','unknown_finance','unknown_refunds','unknown_freight']
    out={k:str(sum(Decimal(str(p[k])) for p in parts)) if parts and all(p.get(k) is not None for p in parts) else None for k in keys}
    for key in ['estimated','settlement','gross']:
        out[key+'_margin']=float(Decimal(out[key+'_profit'])/Decimal(out['sales'])*100) if out[key+'_profit'] is not None and out['sales'] is not None and Decimal(out['sales']) else None
    return {'summary':out,'trend':[{'date':day,**{k:str(sum(Decimal(str(p[k])) for p in rows)) if all(p.get(k) is not None for p in rows) else None for k in keys}} for day,rows in sorted(daily.items())],'currency':currency,'basis':'订单利润为估算；结算利润依据已同步结算记录'}

from .mobile_home import router as home_router
router.routes.extend(home_router.routes)


@router.get('/image')
def mobile_image(url:str,thumbnail:bool=False):
    # Only known public Amazon image hosts, no redirects or user-supplied headers.
    from urllib.parse import urlsplit
    from fastapi.responses import Response
    import httpx
    try:
        parts=urlsplit(url)
        port=parts.port
    except ValueError:
        raise HTTPException(422,'不支持的图片地址')
    if parts.scheme!='https' or parts.hostname not in {'m.media-amazon.com','images-na.ssl-images-amazon.com'} or parts.username or parts.password or port not in (None,443) or not parts.path.startswith('/images/'):
        raise HTTPException(422,'不支持的图片地址')
    try:
        with httpx.stream('GET',url,timeout=15,follow_redirects=False) as response:
            mime=response.headers.get('content-type','').split(';')[0]
            if response.status_code!=200 or mime not in {'image/jpeg','image/png','image/webp','image/gif'}:raise HTTPException(502,'图片暂时无法加载')
            chunks=[];size=0
            for chunk in response.iter_bytes():
                size+=len(chunk)
                if size>10*1024*1024:raise HTTPException(413,'图片过大')
                chunks.append(chunk)
        content=b''.join(chunks)
        if thumbnail:
            from io import BytesIO
            from PIL import Image,ImageOps
            try:
                with Image.open(BytesIO(content),formats=['JPEG','PNG','WEBP','GIF']) as image:
                    if image.width*image.height>16000000:raise HTTPException(413,'图片过大')
                    image.thumbnail((180,180))
                    buffer=BytesIO()
                    ImageOps.exif_transpose(image).convert('RGBA').save(buffer,'WEBP',quality=82)
                    content=buffer.getvalue()
                    mime='image/webp'
            except (OSError,ValueError,Image.DecompressionBombError):
                raise HTTPException(502,'图片暂时无法加载')
        return Response(content,media_type=mime,headers={'Cache-Control':'private, max-age=86400','X-Content-Type-Options':'nosniff'})
    except httpx.HTTPError:raise HTTPException(502,'图片暂时无法加载')


@router.get('/ranking')
def ranking(stores:str='',markets:str='',period:Literal['today','yesterday','7','30','month','last_month','custom']='30',start:date|None=None,end:date|None=None,currency:Literal['GBP','EUR','CNY','USD']='GBP',dimension:Literal['asin','parent','store']='asin',metric:Literal['units','sales']='units',page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
    from .mobile_ranking import ranking_projection
    return ranking_projection(stores,markets,period,start,end,currency,dimension,metric,page,page_size)
