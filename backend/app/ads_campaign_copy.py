"""Build an editable SP draft exclusively from the selected profile's synced entities."""
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select
from .models import AdsEntity
from .advertising import profile_metadata
from .ads_controls import campaign_values
from .ads_suggestions import AUTO


def source_campaign(db, profile, campaign_id):
    source = db.get(AdsEntity, (profile.id, 'campaign', campaign_id))
    if not source or source.state == 'ARCHIVED':
        raise HTTPException(404, '原活动不存在或已归档，请刷新广告列表')
    if source.data.get('targetingType') not in ('AUTO', 'MANUAL'):
        raise HTTPException(409, '缺少活动投放方式，请先同步广告')
    return source


def check_destination(source, origin, destination):
    def site(p):
        return 'UK' if p.country == 'GB' else p.country
    if source.data['targetingType'] == 'MANUAL' and site(origin) != site(destination):
        raise HTTPException(422, '手动广告只能复制到同一站点')


def source_groups(db, profile, source, ids):
    if len(ids) != len(set(ids)):
        raise HTTPException(422, '不能重复选择同一个广告组')
    rows = db.scalars(select(AdsEntity).where(
        AdsEntity.profile_id == profile.id, AdsEntity.kind == 'adgroup',
        AdsEntity.entity_id.in_(ids), AdsEntity.state != 'ARCHIVED'))
    groups = {g.entity_id: g for g in rows}
    if len(groups) != len(ids):
        raise HTTPException(404, '原广告组不存在、已归档或不属于该活动，请刷新广告组列表')
    if any(g.campaign_id != source.entity_id for g in groups.values()):
        raise HTTPException(422, '请选择同一个广告活动下的广告组')
    return [groups[i] for i in ids]


def copy_draft(db, profile, campaign_id, group_id=None, extra_ids=()):
    source = source_campaign(db, profile, campaign_id)
    selected = source_groups(db, profile, source, [group_id, *extra_ids]) if group_id is not None else []
    group = selected[0] if selected else None
    data = source.data
    targeting = data['targetingType']
    warnings = []
    settings = campaign_values(data)
    settings.pop('state')
    settings['site'] = 'AMAZON_BUSINESS' if 'AMAZON_BUSINESS' in (data.get('siteRestrictions') or []) else 'ALL'
    settings['offAmazonStrategy'] = settings['offAmazonStrategy'] or 'MAXIMIZE_REACH'
    if settings['portfolioId']:
        settings['portfolioId'] = str(settings['portfolioId'])
    if settings['biddingStrategy'] not in ('LEGACY_FOR_SALES', 'AUTO_FOR_SALES', 'MANUAL'):
        settings['biddingStrategy'] = 'LEGACY_FOR_SALES'
        warnings.append('原竞价策略无法沿用，已选只降低，请核对')
    today = datetime.now(ZoneInfo(profile.timezone)).date().isoformat()
    settings['startDate'] = today
    if (settings['endDate'] or '') < today:
        settings['endDate'] = None
    names = set(db.scalars(select(AdsEntity.name).where(
        AdsEntity.profile_id == profile.id, AdsEntity.kind == 'campaign')))
    for n in range(1, len(names)+2):
        suffix = '（副本）' if n == 1 else f'（副本{n}）'
        name = (group or source).name[:128-len(suffix)] + suffix
        if name not in names:
            settings['name'] = name
            break
    query = select(AdsEntity).where(
        AdsEntity.profile_id == profile.id, AdsEntity.kind != 'campaign', AdsEntity.state != 'ARCHIVED')
    if selected:
        query = query.where(AdsEntity.campaign_id == campaign_id, AdsEntity.kind != 'adgroup',
                            AdsEntity.adgroup_id.in_([g.entity_id for g in selected]))
    else:
        query = query.where(AdsEntity.campaign_id == campaign_id)
    rows = selected + list(db.scalars(query.order_by(AdsEntity.entity_id)))
    groups = {}
    for row in rows:
        if row.kind == 'adgroup':
            groups[row.entity_id] = dict(name=row.name, default_bid=row.data.get('defaultBid'),
                products=[], keywords=[], targets=[], negative_keywords=[], negative_asins=[],
                auto_targets=[dict(type=t, enabled=False, bid=None) for t in AUTO] if targeting == 'AUTO' else [],
                paused=row.state != 'ENABLED')
    if not groups:
        raise HTTPException(409, '未找到未归档的广告组，请先同步广告')
    if extra_ids:
        warnings.append(f'共 {len(groups)} 个广告组，沿用原活动「{source.name}」的设置，预算不叠加')
        seen = set()
        for entry in groups.values():
            original = entry['name'].strip()
            candidate = original
            n = 2
            while candidate.casefold() in seen:
                suffix = f'（{n}）'
                candidate = original[:255-len(suffix)] + suffix
                n += 1
            entry['name'] = candidate
            seen.add(candidate.casefold())
    vendor = profile_metadata(profile)['account_type'] == 'vendor'
    skipped = 0
    for row in rows:
        if row.kind == 'adgroup':
            continue
        g = groups.get(row.adgroup_id)
        d = row.data
        expr = d.get('expression') or []
        term = expr[0] if len(expr) == 1 else {}
        if g and targeting == 'AUTO' and row.kind == 'target' and term.get('type') in AUTO:
            item = next(t for t in g['auto_targets'] if t['type'] == term['type'])
            item.update(enabled=row.state == 'ENABLED', bid=d.get('bid'))
        elif not g or row.state != 'ENABLED':
            skipped += 1
        elif row.kind == 'ad' and vendor and d.get('asin'):
            g['products'].append(dict(sku=d.get('sku') or '', asin=d['asin']))
        elif row.kind == 'ad' and d.get('sku'):
            g['products'].append(dict(sku=d['sku'], asin=d.get('asin') or ''))
        elif row.kind in ('keyword', 'negative_keyword') and d.get('keywordText') and d.get('matchType'):
            g[row.kind+'s'].append(dict(text=d['keywordText'], match=d['matchType'], bid=d.get('bid')))
        elif term.get('type') == 'ASIN_SAME_AS' and term.get('value') and row.kind == 'negative_target':
            g['negative_asins'].append(term['value'])
        elif term.get('type') == 'ASIN_SAME_AS' and term.get('value') and row.kind == 'target' and targeting == 'MANUAL':
            g['targets'].append(dict(asin=term['value'], bid=d.get('bid')))
        else:
            skipped += 1
    if skipped:
        warnings.append(f'{skipped} 条暂停或不支持的商品、投放或否定项未复制，请核对')
    if targeting == 'AUTO' and any(not any(t['enabled'] for t in g['auto_targets']) for g in groups.values()):
        warnings.append('有广告组缺少启用的自动定向，请同步或手动选择')
    return dict(campaign=settings, targeting=targeting, groups=list(groups.values()), warnings=warnings)
