"""Campaign stock cover from seller inventory and all sales, independent of ad attribution."""
from collections import defaultdict
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import func, select
from .ads_workspace import enrich
from .listing_business import sales
from .listing_query import EU, ZONES, boundaries, interval
from .models import AdsEntity, Item, Order, SyncJob


def recent_sales(db, profile, at):
    market = 'UK' if profile.country == 'GB' else profile.country
    if market not in ZONES:
        return None
    markets = EU if market in EU else (market,)
    jobs = list(db.scalars(select(SyncJob).where(
        SyncJob.store == profile.account, SyncJob.status == 'succeeded')))
    # A missing order history cannot be interpreted as unsold stock.
    for site in markets:
        if site != market and not any(site in j.markets for j in jobs):
            continue
        scope = SimpleNamespace(store=profile.account, marketplace=site)
        if not sales(db, scope, jobs, at, [0]*5)['values']['7']['complete']:
            return None
    starts, _ = boundaries(at, '7')
    rows = db.execute(select(Item.sku, Item.asin, func.sum(Item.quantity))
        .select_from(Item).join(Order).where(
            Order.store == profile.account, Order.marketplace.in_(markets),
            Order.status.notin_(['CANCELLED','CANCELED']),
            Order.purchased_at >= min(starts.values()), interval(at, '7'))
        .group_by(Item.sku, Item.asin))
    return {(sku, asin): units for sku, asin, units in rows}


def estimate(stock, units, at):
    qty = stock.get('available')
    if type(qty) is not int or qty < 0:
        return None, '缺少可售库存'
    try:
        age = at - datetime.fromisoformat(stock['inventory_synced_at'])
    except (KeyError, TypeError, ValueError):
        return None, '缺少库存同步时间'
    if age > timedelta(days=1):
        return None, '库存超过 24 小时未同步'
    if qty == 0:
        return 0, '已售罄'
    if units is None or units < 0:
        return None, '近 7 天订单数据不完整'
    if not units:
        return 0, '近 7 天无销量，不参与加权'
    return qty * 7 / units, ''


def campaign_cover(db, profile, at):
    ads = list(db.scalars(select(AdsEntity).where(
        AdsEntity.profile_id == profile.id, AdsEntity.kind == 'ad', AdsEntity.state == 'ENABLED')))
    if not ads:
        return {}
    paused = set(db.scalars(select(AdsEntity.entity_id).where(
        AdsEntity.profile_id == profile.id, AdsEntity.kind == 'adgroup', AdsEntity.state != 'ENABLED')))
    ads = [a for a in ads if a.adgroup_id not in paused]
    stocks = enrich(db, profile, ads, resolve_asin_only=True)
    totals = recent_sales(db, profile, at)
    products = defaultdict(dict)
    for ad in ads:
        stock = stocks.get(ad.entity_id) or {}
        sku, asin = stock.get('sku'), ad.data.get('asin')
        units = totals.get((sku, asin), 0) if totals is not None and sku and asin else None
        days, note = estimate(stock, units, at)
        products[ad.campaign_id][sku, asin] = dict(sku=sku, asin=asin, available=stock.get('available'),
                                                   units=units, days=days, note=note)
    return {cid: summarize(list(items.values())) for cid, items in products.items()}


def summarize(items):
    # Weight unrounded per-product cover by units, so zero-sales stock never inflates it.
    days = None
    if items and all(i['days'] is not None and i['units'] is not None for i in items):
        selling = [i for i in items if i['units'] > 0]
        if selling:
            days = sum(i['available'] for i in selling) * 7 / sum(i['units'] for i in selling)
        else:
            days = 0 if all(i['available'] == 0 for i in items) else None
    return {'days': days, 'products': items}
