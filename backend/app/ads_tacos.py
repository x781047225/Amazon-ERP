"""Local SP TACOS: shop, campaign, ad group or advertised ASIN scope."""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select, func, case, or_, text, bindparam
from .models import AdsDay, AdsEntity, Order, Item, SyncJob
import re


def order_coverage(jobs, market, start, end):
    # Incremental scans may extend a historical import, but cannot establish it.
    relevant = [j for j in jobs if market in j.markets]
    cursors = [j.end_at for j in relevant if j.mode in ('history', 'history_report') and j.start_at <= start]
    if not cursors:
        return False
    cursor = max(cursors)
    for a, b in sorted((j.start_at, j.end_at) for j in relevant if j.mode in ('history', 'history_report', 'incremental')):
        if a > cursor:
            break
        cursor = max(cursor, b)
    return cursor >= end


def missing_revenue(db, conditions, currency, asins):
    """Reuse order-center estimates without queuing quotes or changing stored amounts."""
    from types import SimpleNamespace
    from .order_estimates import enrich
    items = defaultdict(list)
    if asins is not None:
        pairs = list(db.execute(select(Order, Item).join(Item).where(*conditions, Item.asin.in_(asins), Item.amount.is_(None), or_(Item.currency == currency, Item.currency.is_(None)))))
        orders = []
        for order, item in pairs:
            # Estimate only this order line; never assign a multi-product order total to an ASIN.
            orders.append(SimpleNamespace(id=item.id, store=order.store, marketplace=order.marketplace,
                          amount=None, currency=item.currency or currency, quantity=item.quantity,
                          status=order.status, fulfilled_by=order.fulfilled_by))
            items[item.id].append(dict(sku=item.sku, asin=item.asin, quantity=item.quantity, amount=None, currency=item.currency))
    else:
        orders = list(db.scalars(select(Order).where(*conditions, Order.amount.is_(None), or_(Order.currency == currency, Order.currency.is_(None)))))
        if orders:
            for item in db.scalars(select(Item).where(Item.order_pk.in_([o.id for o in orders]))):
                items[item.order_pk].append(dict(sku=item.sku, asin=item.asin, quantity=item.quantity, amount=item.amount, currency=item.currency))
    if not orders:
        return Decimal(0), 0, 0
    values = enrich(db, orders, items, queue=False)
    resolved = [v for v in values.values() if v['display_amount'] is not None and v['display_currency'] == currency]
    return sum((Decimal(v['display_amount']) for v in resolved), Decimal(0)), len(resolved), sum(v['amount_estimated'] for v in resolved)


def overview(db, profiles, start, end, asin='', campaign_id='', adgroup_id=''):
    scoped = bool(campaign_id or adgroup_id)
    groups = defaultdict(list)
    for p in profiles:
        groups[p.currency].append(p)
    jobs = list(db.scalars(select(SyncJob).where(SyncJob.store.in_({p.account for p in profiles}), SyncJob.status == 'succeeded')))
    result = {}
    for currency, ps in groups.items():
        # Seller orders cannot represent Vendor retail revenue. Exclude Vendor
        # profiles from both spend and coverage, without blocking sibling sellers.
        excluded = [p for p in ps if ((p.data or {}).get('accountInfo') or {}).get('type', '').lower() == 'vendor']
        ps = [p for p in ps if p not in excluded]
        scope = '当前广告组' if adgroup_id else '当前广告活动' if campaign_id else '店铺整体'
        if asin:
            scope = scope + ' · ASIN ' + asin if scoped else 'ASIN ' + asin
        if not ps:
            result[currency] = {'value': None, 'cost': None, 'total_sales': None, 'currency': currency,
                                'scope': scope, 'asin': asin or None,
                                'reason': '仅有 Vendor 广告账户，无法使用卖家订单计算 TACOS',
                                'complete': False, 'estimated': False, 'estimated_count': 0}
            continue
        if excluded:
            scope += '（仅卖家账户，不含 Vendor）'
        reasons = []
        cost, sales = Decimal(0), Decimal(0)
        estimated_count = 0
        level = 'ad' if asin or scoped else 'campaign'
        pids = [p.id for p in ps]
        covered = set(db.execute(select(AdsDay.profile_id, AdsDay.day).where(AdsDay.profile_id.in_(pids), AdsDay.level == level, AdsDay.day >= start, AdsDay.day <= end)).all())
        if len(covered) != len(ps) * ((end - start).days + 1):
            reasons.append('广告日报尚未同步完整')
        # Aggregate in PostgreSQL; do not load all product report rows into the API process.
        statement = text("""SELECT COALESCE(SUM(CASE WHEN r->>'cost' ~ '^[0-9]+(\\.[0-9]+)?$' THEN (r->>'cost')::numeric ELSE 0 END), 0),
            COALESCE(bool_or(r->>'cost' IS NULL OR NOT (r->>'cost' ~ '^[0-9]+(\\.[0-9]+)?$')), false)
            FROM ads_days d CROSS JOIN LATERAL jsonb_array_elements(d.rows) r
            WHERE d.profile_id IN :pids AND d.level=:level AND d.day>=:start AND d.day<=:end
            AND (:asin='' OR upper(r->>'advertisedAsin')=:asin)
            AND (:campaign_id='' OR r->>'campaignId'=:campaign_id)
            AND (:adgroup_id='' OR r->>'adGroupId'=:adgroup_id)""").bindparams(bindparam('pids', expanding=True))
        cost, invalid = db.execute(statement, dict(pids=pids, level=level, start=start, end=end, asin=asin, campaign_id=campaign_id, adgroup_id=adgroup_id)).one()
        if invalid:
            reasons.append('部分广告花费缺失')
        markets = defaultdict(list)
        for p in ps:
            markets[(p.account, 'UK' if p.country == 'GB' else p.country)].append(p)
        for (store, market), market_profiles in markets.items():
            revenue_asins = {asin} if asin else None
            if scoped:
                # Union historical advertised products with current entities, including
                # paused/archived ads. Never use competitor product-target ASINs.
                market_pids = [p.id for p in market_profiles]
                terms = [AdsEntity.profile_id.in_(market_pids), AdsEntity.kind == 'ad']
                if campaign_id: terms.append(AdsEntity.campaign_id == campaign_id)
                if adgroup_id: terms.append(AdsEntity.adgroup_id == adgroup_id)
                product_asins = {str((a.data or {}).get('asin') or '').upper() for a in db.scalars(select(AdsEntity).where(*terms))}
                historical = text("""SELECT DISTINCT upper(r->>'advertisedAsin')
                    FROM ads_days d CROSS JOIN LATERAL jsonb_array_elements(d.rows) r
                    WHERE d.profile_id IN :pids AND d.level='ad' AND d.day>=:start AND d.day<=:end
                    AND (:campaign_id='' OR r->>'campaignId'=:campaign_id)
                    AND (:adgroup_id='' OR r->>'adGroupId'=:adgroup_id)""").bindparams(bindparam('pids', expanding=True))
                product_asins.update(db.scalars(historical, dict(pids=market_pids, start=start, end=end, campaign_id=campaign_id, adgroup_id=adgroup_id)))
                if any(not re.fullmatch(r'[A-Z0-9]{10}', a or '') for a in product_asins):
                    reasons.append('部分推广商品 ASIN 缺失，无法确定销售额范围')
                revenue_asins = {a for a in product_asins if re.fullmatch(r'[A-Z0-9]{10}', a or '')}
                if asin: revenue_asins &= {asin}
                if not revenue_asins:
                    reasons.append('当前范围没有可匹配的推广商品')
            if len({p.timezone for p in market_profiles}) != 1:
                reasons.append('同站点广告账户时区不一致')
                continue
            zone = ZoneInfo(market_profiles[0].timezone)
            left = datetime.combine(start, time.min, zone).astimezone(timezone.utc)
            right = datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
            if not order_coverage([j for j in jobs if j.store == store], market, left, right):
                reasons.append('订单历史尚未覆盖所选日期')
            conditions = [Order.store == store, Order.marketplace == market, Order.status.notin_(['CANCELLED', 'CANCELED']), Order.purchased_at >= left, Order.purchased_at < right]
            amount, ccy = (Item.amount, Item.currency) if revenue_asins is not None else (Order.amount, Order.currency)
            missing = or_(amount.is_(None), ccy.is_(None), ccy != currency)
            query = select(func.coalesce(func.sum(amount), 0), func.sum(case((missing, 1), else_=0))).select_from(Order)
            if revenue_asins is not None:
                query = query.join(Item).where(Item.asin.in_(revenue_asins))
                # Missing order items could hide this ASIN; don't silently treat those orders as zero.
                quantity = select(func.coalesce(func.sum(Item.quantity), 0)).where(Item.order_pk == Order.id).correlate(Order).scalar_subquery()
                incomplete = db.scalar(select(func.count()).select_from(Order).where(*conditions, quantity != Order.quantity))
                if incomplete:
                    reasons.append('部分订单商品明细尚未同步完整')
            total, unknown = db.execute(query.where(*conditions)).one()
            sales += total
            if unknown:
                fallback, resolved, estimated = missing_revenue(db, conditions, currency, revenue_asins)
                sales += fallback
                unknown -= resolved
                estimated_count += estimated
            if unknown:
                reasons.append('部分订单金额缺失或币种不一致')
        if sales <= 0 and not reasons:
            reasons.append('同期总销售额为零，无法计算')
        reasons = list(dict.fromkeys(reasons))
        result[currency] = {'value': float(cost / sales * 100) if not reasons else None,
                            'cost': str(cost), 'total_sales': str(sales), 'currency': currency,
                            'scope': scope, 'asin': asin or None,
                            'reason': '；'.join(reasons), 'complete': not reasons,
                            'estimated': estimated_count > 0, 'estimated_count': estimated_count}
    return result
