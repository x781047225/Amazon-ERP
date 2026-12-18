"""Weekly SP search-term pool, retaining daily totals for attribution corrections."""
import logging
from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select, text, or_
from sqlalchemy.orm import aliased
from sqlalchemy.dialects.postgresql import insert

from .ads_workspace import enrich, normalized_term
from .advertising import router
from .ads_profile_policy import disabled_ads_profile_ids
from .auth import allowed_stores
from .db import Session
from .models import AdsDay, AdsEntity, AdsKeywordDay, AdsProfile, now


def group_key(row):
    return str(row.get('campaignId') or ''), str(row.get('adGroupId') or '')


def daily_terms(search, ads):
    # SP search reports identify a group. A single clicked advertised product
    # on the same day can be identified without splitting group spend.
    products, clicked = defaultdict(set), defaultdict(set)
    for ad in ads:
        key = group_key(ad)
        item = (ad.get('advertisedSku') or '', ad.get('advertisedAsin') or '')
        products[key].add(item)
        if int(ad.get('clicks') or 0):
            clicked[key].add(item)
    totals = defaultdict(lambda: [Decimal(0), Decimal(0), 0])
    for row in search:
        term = normalized_term(row.get('searchTerm'))
        if not term:
            continue
        key = group_key(row)
        candidates = clicked[key] or products[key]
        sku, asin = next(iter(candidates)) if len(candidates)==1 else ('','')
        value = totals[(*key, sku, asin, term)]
        value[0] += Decimal(str(row.get('cost') or 0))
        value[1] += Decimal(str(row.get('sales7d') or 0))
        value[2] += int(row.get('purchases7d') or 0)
    return [dict(c=c,g=g,sku=sku,asin=asin,term=term,cost=str(cost),sales=str(sales),orders=orders)
            for (c,g,sku,asin,term),(cost,sales,orders) in totals.items()]


def refresh_profile(pid):
    ad, saved = aliased(AdsDay), AdsKeywordDay
    with Session.begin() as db:
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'), {'key':'keyword-pool:'+pid})
        query = (select(AdsDay.day, AdsDay.fetched_at, ad.fetched_at, AdsDay.rows, ad.rows)
            .outerjoin(ad, (ad.profile_id==AdsDay.profile_id)&(ad.day==AdsDay.day)&(ad.level=='ad'))
            .outerjoin(saved, (saved.profile_id==AdsDay.profile_id)&(saved.day==AdsDay.day))
            .where(AdsDay.profile_id==pid, AdsDay.level=='search',
                   or_(saved.search_at.is_distinct_from(AdsDay.fetched_at),
                       saved.ad_at.is_distinct_from(ad.fetched_at))))
        count = 0
        for day, search_at, ad_at, search, ads in db.execute(query.execution_options(yield_per=5)):
            values = dict(search_at=search_at, ad_at=ad_at, updated_at=now(), rows=daily_terms(search,ads or []))
            db.execute(insert(saved).values(profile_id=pid,day=day,**values)
                       .on_conflict_do_update(index_elements=['profile_id','day'],set_=values))
            count += 1
        return count


def refresh_pool():
    with Session() as db:
        ids = list(db.scalars(select(AdsProfile.id).where(AdsProfile.id.not_in(disabled_ads_profile_ids()))))
    count = failures = 0
    for pid in ids:
        try:
            count += refresh_profile(pid)
        except Exception:
            logging.exception('关键池更新失败，账户尾号 %s', pid[-4:])
            failures += 1
    if failures:
        raise RuntimeError(f'{failures} 个账户的关键池更新失败')
    return count


@router.get('/keyword-pool')
def keyword_pool(store:str='', country:str='', profile_id:str='', campaign_id:str='', adgroup_id:str=''):
    with Session() as db:
        q = select(AdsProfile).where(AdsProfile.account.in_(allowed_stores()),
                                     AdsProfile.id.not_in(disabled_ads_profile_ids()))
        if profile_id:
            q = q.where(AdsProfile.id==profile_id)
        if store:
            q = q.where(AdsProfile.account==store)
        if country:
            q = q.where(AdsProfile.country.in_(['UK','GB'] if country in ('UK','GB') else [country]))
        profiles = {p.id:p for p in db.scalars(q)}
        if not profiles:
            return {'rows':[], 'updated_at':None}
        # Include zero-order days in spend; qualify the term over the entire history.
        records = db.execute(text("""
            SELECT d.profile_id, r.sku, r.asin,
                   CASE WHEN r.sku='' AND r.asin='' THEN r.c||'/'||r.g ELSE '' END AS unresolved,
                   r.term, sum(r.cost) AS cost, sum(r.sales) AS sales,
                   array_agg(DISTINCT r.c||'/'||r.g) AS sources
            FROM ads_keyword_days d CROSS JOIN LATERAL jsonb_to_recordset(d.rows)
              AS r(c text,g text,sku text,asin text,term text,cost numeric,sales numeric,orders integer)
            WHERE d.profile_id=ANY(:ids) AND (:campaign='' OR r.c=:campaign)
              AND (:grp='' OR r.g=:grp)
            GROUP BY 1,2,3,4,5 HAVING sum(r.orders)>0 ORDER BY cost DESC, r.term
        """),dict(ids=list(profiles),campaign=campaign_id,grp=adgroup_id))
        grouped = defaultdict(dict)
        sources = defaultdict(set)
        for pid,sku,asin,unknown,term,cost,sales,pairs in records:
            sources[pid,sku,asin,unknown].update(pairs)
            terms = grouped[pid].setdefault((sku,asin,unknown),[])
            terms.append(dict(term=term,cost=float(cost),acos=float(cost*100/sales) if sales else None))
        names = {(pid,kind,eid):name for pid,kind,eid,name in db.execute(
            select(AdsEntity.profile_id, AdsEntity.kind, AdsEntity.entity_id, AdsEntity.name)
            .where(AdsEntity.profile_id.in_(list(grouped)), AdsEntity.kind.in_(['campaign','adgroup'])))}
        rows = []
        for pid, items in grouped.items():
            p = profiles[pid]
            refs = [SimpleNamespace(entity_id=k,data=dict(sku=k[0],asin=k[1])) for k in items if not k[2]]
            info = enrich(db,p,refs,resolve_asin_only=True) if refs else {}
            for key,terms in items.items():
                sku,asin,unknown = key
                item = info.get(key,{})
                name = '未归属商品' if unknown else item.get('product_name','')
                links = []
                for pair in sorted(sources[pid,sku,asin,unknown]):
                    cid,gid = pair.split('/',1)
                    links.append(dict(campaign_id=cid,adgroup_id=gid,
                                      campaign=names.get((pid,'campaign',cid)) or cid or '—',
                                      adgroup=names.get((pid,'adgroup',gid)) or gid or '—'))
                rows.append(dict(store=p.account,country='UK' if p.country=='GB' else p.country,
                                 account=pid[-4:],currency=p.currency,sku=sku or item.get('sku'),
                                 asin=asin,name=name,sources=links,terms=terms))
        stamp = db.scalar(text('SELECT max(updated_at) FROM ads_keyword_days WHERE profile_id=ANY(:ids)'),
                          dict(ids=list(profiles)))
        return {'rows':sorted(rows,key=lambda r:-len(r['terms'])), 'updated_at':stamp}
