"""Hourly campaign checks. Only confirmed increments belong to the current window."""
from datetime import timedelta
from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
from zoneinfo import ZoneInfo

from sqlalchemy import select
from .ads_serving import codes
from .db import Session
from .models import AdsDay


def campaign_totals(profile,at,cache):
    """Use seven complete local dates and the same sales attribution as the ad table."""
    today=at.astimezone(ZoneInfo(profile.timezone)).date()
    key=(profile.id,today)
    if key in cache:return cache[key]
    with Session() as db:
        reports=list(db.scalars(select(AdsDay).where(AdsDay.profile_id==profile.id,
            AdsDay.level=='campaign',AdsDay.day>=today-timedelta(days=7),AdsDay.day<today)))
    totals={}
    if len(reports)==7:
        for report in reports:
            for row in report.rows:
                cid=str(row.get('campaignId',''))
                try:
                    cost,sales=Decimal(str(row['cost'])),Decimal(str(row['sales7d']))
                    if not cost.is_finite() or not sales.is_finite() or min(cost,sales)<0:
                        raise ValueError
                    prev=totals.setdefault(cid,[Decimal(0),Decimal(0),set()])
                    if prev is not None:
                        prev[0]+=cost
                        prev[1]+=sales
                        prev[2].add(report.day)
                except (KeyError,ValueError,InvalidOperation):
                    totals[cid]=None
    cache[key]={cid:v[:2] for cid,v in totals.items() if v and len(v[2])==7}
    return cache[key]


def exhausted(remote):
    status=(remote.get('extendedData') or {}).get('servingStatus') or remote.get('servingStatus')
    return remote.get('state')=='ENABLED' and bool(
        {'OUT_OF_BUDGET','CAMPAIGN_OUT_OF_BUDGET'}.intersection(codes(status)))


def plan(template,binding,profile,at,rt,cache):
    from .ads_strategy_worker import window_at,minute
    local=at.astimezone(ZoneInfo(profile.timezone))
    config=template.config
    active=binding.active and template.enabled and not template.deleted
    window=window_at(config,local) if active else None
    key=None
    if window:
        clock=local.hour*60+local.minute
        start=minute(window['start'])
        anchor=local.date()-timedelta(days=int(clock<start))
        key=f"{anchor}/{window['start']}/{window['end']}"
    added=Decimal(str(rt.get('acos_added',0)))
    if added and key!=rt.get('acos_window'):
        return -added,{},'时段结束，扣回本时段累计增加的预算'
    if not window:
        return None,{},'不在生效时段'
    # A half-hour start also gets a check. Never replay missed hours.
    slot=max(start if anchor==local.date() else 0,local.hour*60)
    token=f'{local.date()}/{slot}'
    if rt.get('acos_slot')==token:
        return None,{},rt.get('message','本轮已检查')
    due=local.replace(minute=slot%60,second=0,microsecond=0)
    if binding.next_at.replace(second=0,microsecond=0)>due:
        return None,{},'等待下一整点'
    totals=campaign_totals(profile,at,cache)
    changes={'acos_slot':token,'acos_value':None,'stock_days':None}
    values=totals.get(binding.entity_id)
    if not values or not values[1]:
        return None,changes,'近 7 个完整自然日数据不全或总销售额为零，跳过本轮'
    cost,sales=values
    ratio=cost*100/sales
    changes['acos_value']=float(ratio)
    note=f"近 7 日 ACOS {ratio:.2f}%"
    if cost*100>=sales*Decimal(str(config['acos_limit'])):
        return None,changes,note+'，未低于阈值'
    minimum=config.get('min_stock_days')
    if minimum:
        from .ads_campaign_cover import campaign_cover
        # Scope the shared lookup to this worker cycle and local check slot only.
        cache_key=('cover',profile.id,token)
        if cache_key not in cache:
            with Session() as db:cache[cache_key]=campaign_cover(db,profile,at)
        cover=cache[cache_key].get(binding.entity_id,{})
        days=cover.get('days')
        changes['stock_days']=days
        if days is None:
            reason=next((i['note'] for i in cover.get('products',[]) if i['days'] is None),
                        '无启用商品或缺少库存及订单数据')
            return None,changes,note+'，无法估算可售天数（'+reason+'），跳过本轮'
        note+=f'，预计可售 {days:.2f} 天'
        if days<minimum:
            return None,changes,note+f'，不足 {minimum} 天，跳过本轮'
    changes['acos_window']=key
    return Decimal(str(config['budget_percent'] if config.get('budget_step_mode')=='percent' else config['budget_step'])),changes,note


def adjustment(actual,delta,rt,config):
    amount=Decimal(str(actual))
    if not amount.is_finite() or amount<=0:raise ValueError('未取得有效每日预算')
    base=None
    if delta>0:
        base=Decimal(str(rt.get('acos_base') or amount)) if rt.get('acos_added') else amount
        if config.get('budget_step_mode')=='percent':
            delta=(base*delta/100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    target=amount+delta
    if delta<0:target=max(Decimal(1),target)
    if target>10000 and delta>0:raise ValueError('调整后预算超过允许范围')
    after=Decimal(str(rt.get('acos_added',0)))+delta
    return float(target),{'acos_added':float(after),'acos_base':float(base) if base else None}
