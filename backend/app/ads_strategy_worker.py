"""Evaluate advertising schedules and checkpoint every Amazon write."""
import copy,uuid,math
from operator import eq,ge,gt,le,lt
from datetime import datetime,timedelta,date
from decimal import Decimal,ROUND_HALF_UP
from zoneinfo import ZoneInfo
from sqlalchemy import select,text,or_
from .models import AdsEntity,AdsProfile,AdsChange,now
from .ads_strategy_models import AdsStrategy,AdsStrategyBinding
from .db import Session,engine
from .ads_client import Client,AdsError,AdsUnknown
from .ads_workspace import remote_one,equal_value,enrich
from .ads_controls import campaign_values,campaign_payload
from .advertising import IDS
from .ads_strategies import minute,valid_bid
from .ads_profile_policy import disabled_ads_profile_ids

NO_CHANGE=object()
BUDGET_OPERATORS={'lt':(lt,'小于'),'le':(le,'小于等于'),'eq':(eq,'等于'),
                  'ge':(ge,'大于等于'),'gt':(gt,'大于')}

def window_at(config,local):
    current=local.hour*60+local.minute
    for w in config.get('windows',[]):
        start=minute(w['start']);end=minute(w['end']);anchor=local.date()
        if end>start:
            if not start<=current<end:continue
        else:
            if current>=start:pass
            elif current<end:anchor-=timedelta(days=1)
            else:continue
        if config.get('start') and str(anchor)<config['start']:continue
        if config.get('end') and str(anchor)>config['end']:continue
        if config.get('mode')=='weekly' and anchor.weekday() not in w['weekdays']:continue
        if config.get('mode')=='calendar' and str(anchor) not in w['dates']:continue
        return w
    return None

def numeric(value):return float(Decimal(str(value)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
def baseline(config,original):return config['fixed'] if config.get('baseline')=='fixed' else original

def rollback(template,binding,budget_baseline=None):
    c=template.config;mode=c.get('rollback','original')
    if mode=='none':return NO_CHANGE
    if mode=='original':return binding.original['value']
    if binding.field=='state':return c.get('rollback_state','PAUSED')
    if mode=='fixed':return c['rollback_value']
    reference=binding.original['value'] if budget_baseline is None else budget_baseline
    return numeric(baseline(c,reference)*c['rollback_value'])

def budget_window(template,binding,profile,at):
    if template.kind!='state_budget' or not binding.active or not template.enabled or template.deleted:return None
    local=at.astimezone(ZoneInfo(profile.timezone));day=str(local.date());c=template.config
    return window_at(c,local)

def desired(template,binding,profile,at,stock=None,budget=None,budget_baseline=None):
    if template.kind=='acos_budget':return NO_CHANGE,False
    c=template.config;local=at.astimezone(ZoneInfo(profile.timezone));day=str(local.date())
    w=window_at(c,local) if template.kind!='inventory' else None
    ended=bool(c.get('end') and day>c['end'] and w is None)
    disabled=not binding.active or not template.enabled or template.deleted or ended
    if disabled:return rollback(template,binding,budget_baseline),True
    if c.get('start') and day<c['start']:return NO_CHANGE,False
    if template.kind=='inventory':
        if not stock or not stock.get('inventory_synced_at'):raise ValueError('库存未同步，本轮不调整')
        stamp=stock['inventory_synced_at'];stamp=datetime.fromisoformat(stamp) if isinstance(stamp,str) else stamp
        if at-stamp>timedelta(hours=2):raise ValueError('库存超过2小时未更新，本轮不调整')
        values=[stock.get(k) for k in c.get('inventory_fields',['available','receiving','inbound'])]
        if any(type(v)!=int or v<0 for v in values):raise ValueError('库存字段不完整，本轮不调整')
        total=sum(values)
        if total<c['threshold']:return 'PAUSED',False
        if total>=c['restore_threshold']:return 'ENABLED',False
        return NO_CHANGE,False
    if template.kind=='state':return w['state'] if w else 'PAUSED',False
    if template.kind=='state_budget':
        if not w:return NO_CHANGE,False
        if isinstance(budget,bool) or not isinstance(budget,(int,float,Decimal)) or not math.isfinite(budget) or budget<0:raise ValueError('未取得当前每日预算，本轮不调整')
        amount=Decimal(str(w['budget_amount']));actual=Decimal(str(budget))
        compare,_=BUDGET_OPERATORS[w['budget_operator']]
        matched=compare(actual,amount)
        return w['state'] if matched else NO_CHANGE,False
    reference=binding.original['value'] if budget_baseline is None else budget_baseline
    value=baseline(c,reference)
    if w:
        value=Decimal(str(value))*(Decimal(1)+Decimal(str(w['percent']))/100)
        if w.get('minimum') is not None:value=max(value,Decimal(str(w['minimum'])))
        if w.get('maximum') is not None:value=min(value,Decimal(str(w['maximum'])))
    value=numeric(value)
    if binding.field=='dailyBudget' and value<1:raise ValueError('计算预算小于1，请调整模板下限')
    if not 0<value<=10000:raise ValueError('计算竞价或预算超出允许范围')
    return value,False

def next_check(t,p,at):
    if t.kind=='acos_budget':
        # Wake on the next local hour or window boundary, including half-hour starts.
        local=at.astimezone(ZoneInfo(p.timezone))
        clock=local.hour*60+local.minute
        delay=60-local.minute
        for w in t.config['windows']:
            for edge in ('start','end'):
                delay=min(delay,(minute(w[edge])-clock)%1440 or 1440)
        return at.replace(second=0,microsecond=0)+timedelta(minutes=delay)
    if t.kind!='inventory':return at+timedelta(minutes=1)
    if t.config.get('inventory_frequency','hourly')=='hourly':return at+timedelta(hours=1)
    local=at.astimezone(ZoneInfo(p.timezone));h,m=map(int,t.config.get('inventory_time','08:00').split(':'))
    target=local.replace(hour=h,minute=m,second=0,microsecond=0)
    if target<=local:target+=timedelta(days=1)
    return target

def run_binding(identifier,at=None,report_cache=None):
    at=at or now()
    # A session-level lock survives the durable intent commit, preventing concurrent workers.
    with engine.connect() as lock:
        key='ads-rule:'+identifier
        if not lock.scalar(text('SELECT pg_try_advisory_lock(hashtext(:k))'),{'k':key}):return
        try:_run(identifier,at,report_cache)
        finally:lock.execute(text('SELECT pg_advisory_unlock(hashtext(:k))'),{'k':key})

def execution_event(db,b,t,status,message,action='check'):
    # Reuse the durable advertising audit history; checks that do nothing don't spam it.
    db.add(AdsChange(id=str(uuid.uuid4()),profile_id=b.profile_id,kind=b.kind,entity_id=b.entity_id,campaign_id=b.campaign_id,adgroup_id=b.adgroup_id,actor='策略:'+t.name[:60],status=status,before={'_name':b.name,'_strategy':t.id,'_binding':b.id,'_strategy_action':action},changes={},error=message))

def _run(identifier,at,report_cache=None):
    c=None;change_id=None;remote=None;condition_note=None
    with Session() as db:
        b=db.get(AdsStrategyBinding,identifier)
        if not b or b.next_at>at or b.profile_id in disabled_ads_profile_ids():return
        t=db.get(AdsStrategy,b.template_id);p=db.get(AdsProfile,b.profile_id)
        if not t or not p:return
        rt=copy.deepcopy(b.runtime)
        hourly=t.kind=='acos_budget'
        budget_strategy=t.kind=='budget' and b.field=='dailyBudget'
        budget_active=budget_strategy and b.active and t.enabled and not t.deleted
        if not hourly and (rt.get('status')=='failed' or (rt.get('status')=='conflict' and not budget_active)):return
        if not b.active and rt.get('rolled_back'):return
        e=db.get(AdsEntity,(b.profile_id,b.kind,b.entity_id))
    try:
        if not e and not hourly:raise ValueError('本地广告对象不存在，请同步核对')
        with Session() as db:stock=enrich(db,p,[e]).get(e.entity_id) if t.kind=='inventory' else None
        if rt.get('status') in ('sending','unknown'):
            c=Client(b.profile_id);remote=remote_one(c,b.kind,b.entity_id)
            actual=(campaign_values(remote) if b.kind=='campaign' else remote).get(b.field) if remote else None
            if actual is not None and equal_value(b.field,actual,rt.get('intent_value')):
                if hourly:rt.update(rt.pop('acos_intent',{}))
                with Session.begin() as db:
                    live=db.get(AdsStrategyBinding,identifier);live.runtime={**rt,'status':'succeeded','last_value':actual,'message':'已核对上次调整成功'};live.next_at=at
                    if rt.get('change_id') and (log:=db.get(AdsChange,rt['change_id'])):log.status='succeeded';log.error=None;log.updated_at=now()
                return
            if hourly:raise AdsUnknown('预算提交结果待核对，暂停自动增减')
            if not b.active:
                with Session.begin() as db:
                    live=db.get(AdsStrategyBinding,identifier);live.runtime={**rt,'status':'cancelled','rolled_back':True,'message':'已取消；上次提交仍待核对，保留当前值'};live.updated_at=at
                return
            raise AdsUnknown('上次提交结果待核对，已停止自动调整；请在亚马逊核对后取消应用')
        budget=None
        condition=budget_window(t,b,p,at)
        if condition:
            c=Client(b.profile_id);remote=remote_one(c,b.kind,b.entity_id)
            if not remote or remote.get('state')=='ARCHIVED':raise ValueError('对象已归档或不存在')
            if (remote.get('budget') or {}).get('budgetType')!='DAILY':raise ValueError('未取得每日预算类型，本轮不调整')
            budget=campaign_values(remote).get('dailyBudget')
            rt={**rt,'budget_value':budget,'budget_checked_at':at.isoformat(),'budget_operator':condition['budget_operator'],'budget_amount':condition['budget_amount']}
            _,label=BUDGET_OPERATORS[condition['budget_operator']]
            condition_note=f"每日预算 {budget} {p.currency}；条件：{label} {condition['budget_amount']}"
        confirmed={}
        if hourly:
            from .ads_acos_budget import plan,adjustment,exhausted
            delta,changes,note=plan(t,b,p,at,rt,report_cache if report_cache is not None else {})
            if delta is not None:
                c=Client(b.profile_id);remote=remote_one(c,b.kind,b.entity_id)
                if not remote or remote.get('state')=='ARCHIVED' or (remote.get('budget') or {}).get('budgetType')!='DAILY':
                    raise ValueError('无法读取广告活动每日预算')
                actual=campaign_values(remote).get(b.field)
                if isinstance(actual,bool) or not isinstance(actual,(int,float,Decimal)) or not math.isfinite(actual) or actual<=0:
                    raise ValueError('没有有效日预算')
                rt['last_value']=actual
                if delta>0 and not exhausted(remote):
                    delta=None
                    note+='，未确认活动预算耗尽，跳过本轮'
            if delta is None:
                with Session.begin() as db:
                    live=db.get(AdsStrategyBinding,identifier)
                    live.runtime={**rt,**changes,'status':'idle','message':note,'rolled_back':not b.active}
                    live.next_at=next_check(t,p,at);live.updated_at=at
                return
            rolling=delta<0
            target,confirmed=adjustment(actual,delta,rt,t.config)
            rt.update(changes)
            condition_note=f'{note}，日预算 {actual} → {target} {p.currency}'
        else:
            target,rolling=desired(t,b,p,at,stock,budget,budget_baseline=rt.get('budget_baseline'))
        if condition:rt['budget_condition_met']=target is not NO_CHANGE
        if rolling and (rt.get('rolled_back') or rt.get('status')=='conflict'):return
        if target is NO_CHANGE:
            with Session.begin() as db:
                live=db.get(AdsStrategyBinding,identifier);live.next_at=next_check(t,p,at);live.updated_at=at
                live.runtime={**rt,'status':'idle','message':('预算条件未满足，保持现状；'+condition_note) if condition_note else ('不在设置时段内，保持现状' if t.kind=='state_budget' and not rolling else '保持现状'),'rolled_back':rolling}
            return
        last_value=rt.get('last_value',b.original['value'])
        follows_current_budget=budget_active and not rolling and t.config.get('baseline')!='fixed'
        snapshot_at=e.synced_at.isoformat() if e and e.synced_at else None
        cached_budget_changed=(follows_current_budget and snapshot_at!=rt.get('budget_snapshot_at')
                               and not equal_value(b.field,campaign_values(e.data).get(b.field),last_value))
        # A changed budget snapshot or an old budget conflict needs a live check within the same window.
        if not hourly and rt.get('status') not in ('sending','unknown','pending','conflict') and not cached_budget_changed and equal_value(b.field,rt.get('last_value'),target) and (not condition or equal_value(b.field,remote.get(b.field),target)):
            with Session.begin() as db:
                live=db.get(AdsStrategyBinding,identifier);live.next_at=next_check(t,p,at);live.updated_at=at
                live.runtime={**rt,'status':'idle','message':'当前值符合策略','rolled_back':rolling}
            return
        if budget_active and not rolling:
            c=Client(b.profile_id);remote=remote_one(c,b.kind,b.entity_id)
            if not remote or remote.get('state')=='ARCHIVED':raise ValueError('对象已归档或不存在')
            actual=campaign_values(remote).get(b.field)
            rt['budget_snapshot_at']=snapshot_at
            if not equal_value(b.field,actual,last_value):
                if (remote.get('budget') or {}).get('budgetType')!='DAILY' or isinstance(actual,bool) or not isinstance(actual,(int,float,Decimal)) or not math.isfinite(actual) or actual<=0:
                    raise ValueError('未取得有效每日预算，本轮不调整')
                actual=numeric(actual)
                message=f'每日预算由 {last_value} 调整为 {actual} {p.currency}；'
                if follows_current_budget:
                    target,_=desired(t,b,p,at,budget_baseline=actual)
                    rt['budget_baseline']=actual
                    message+='已更新策略基准，继续按原时段执行'
                else:
                    message+='继续按模板固定基准执行'
                rt.update(status='idle',last_value=actual,approved=None,message=message)
                with Session.begin() as db:
                    current=db.get(AdsStrategy,b.template_id);live=db.get(AdsStrategyBinding,identifier)
                    if current.revision!=t.revision or live.active!=b.active:return
                    live.runtime=rt.copy();live.updated_at=at
                    execution_event(db,b,t,'succeeded',message)
        if t.config.get('execution')=='manual' and not rolling and rt.get('approved')!=target:
            with Session.begin() as db:
                live=db.get(AdsStrategyBinding,identifier);live.next_at=next_check(t,p,at);live.updated_at=at
                live.runtime={**rt,'status':'pending','pending_value':target,'message':'等待确认本次调整'}
            return
        if c is None:
            c=Client(b.profile_id);remote=remote_one(c,b.kind,b.entity_id)
        if not remote or remote.get('state')=='ARCHIVED':raise ValueError('对象已归档或不存在')
        actual=(campaign_values(remote) if b.kind=='campaign' else remote).get(b.field)
        if b.field=='bid' and actual is None and b.original.get('bid_inherited'):
            if str(remote.get('adGroupId') or b.adgroup_id)!=b.adgroup_id:
                raise ValueError('广告组归属已变化，请重新核对投放')
            parent=remote_one(c,'adgroup',b.adgroup_id)
            if not parent or parent.get('state')=='ARCHIVED' or not valid_bid(parent.get('defaultBid')):
                raise ValueError('未取得有效的广告组默认竞价，本轮不调整')
            actual=parent['defaultBid']
        if not equal_value(b.field,actual,target) and not equal_value(b.field,actual,rt.get('last_value',b.original['value'])):
            with Session.begin() as db:
                live=db.get(AdsStrategyBinding,identifier);live.runtime={**rt,'status':'conflict','message':'检测到人工或其他规则修改，已停止本策略；请取消后重新应用'};live.updated_at=at
                execution_event(db,b,t,'failed',live.runtime['message'])
            return
        # Re-evaluate immediately after a restore if another interval starts at this boundary.
        following=at if hourly and rolling and b.active else next_check(t,p,at)
        finished=rolling and (not hourly or not b.active)
        if equal_value(b.field,actual,target):
            with Session.begin() as db:
                live=db.get(AdsStrategyBinding,identifier);live.runtime={**rt,**confirmed,'status':'succeeded','last_value':target,'message':condition_note or '已核对当前值','rolled_back':finished};live.next_at=following;live.updated_at=at
                execution_event(db,b,t,'succeeded','当前值已符合策略，无需提交调整','rollback' if rolling else 'check')
            return
        change_id=str(uuid.uuid4());payload=campaign_payload(remote,{b.field:target}) if b.kind=='campaign' else {IDS[b.kind]:b.entity_id,b.field:target}
        with Session.begin() as db:
            current=db.get(AdsStrategy,b.template_id);live=db.get(AdsStrategyBinding,identifier)
            if current.revision!=t.revision or live.active!=b.active:return
            live.runtime={**rt,**({'acos_intent':confirmed} if hourly else {}),'status':'sending','intent_value':target,'change_id':change_id};live.updated_at=at
            db.add(AdsChange(id=change_id,profile_id=b.profile_id,kind=b.kind,entity_id=b.entity_id,campaign_id=b.campaign_id,adgroup_id=b.adgroup_id,actor='策略:'+t.name[:60],status='sending',before={b.field:actual,'_name':b.name,'_strategy':t.id,'_binding':b.id,'_strategy_action':'rollback' if rolling else 'apply',**({'_budget_condition':condition_note} if condition_note else {})},changes={b.field:target}))
        c.update_one(b.kind,payload,False)
        with Session.begin() as db:
            live=db.get(AdsStrategyBinding,identifier);live.runtime={**rt,**confirmed,'status':'succeeded','last_value':target,'rolled_back':finished,'message':('调整成功；'+condition_note) if condition_note else '调整成功','approved':None,'change_id':change_id};live.next_at=following;live.updated_at=at
            log=db.get(AdsChange,change_id);log.status='succeeded';log.updated_at=now()
            entity=db.get(AdsEntity,(b.profile_id,b.kind,b.entity_id))
            if entity:entity.data={**remote,**payload};entity.state=entity.data.get('state',entity.state);entity.synced_at=at
    except Exception as exc:
        unknown=isinstance(exc,AdsUnknown) or (change_id is not None and not isinstance(exc,(AdsError,ValueError)))
        if hourly:
            unknown=rt.get('status') in ('sending','unknown') or (change_id is not None and unknown)
        status='unknown' if unknown else 'failed' if change_id else 'waiting'
        message=str(exc) if isinstance(exc,(AdsError,ValueError)) else '处理异常，请核对操作日志'
        with Session.begin() as db:
            live=db.get(AdsStrategyBinding,identifier);live.runtime={**live.runtime,'status':status,'message':message};live.next_at=at+timedelta(minutes=1) if hourly else at+timedelta(hours=1);live.updated_at=at
            if change_id:
                log=db.get(AdsChange,change_id);log.status=status;log.error=message;log.updated_at=now()
            else:execution_event(db,b,t,'unknown' if unknown else 'failed',message,'reconcile' if rt.get('status') in ('sending','unknown') else 'check')
    finally:
        if c:c.close()

def tick():
    at=now()
    with Session() as db:ids=list(db.scalars(select(AdsStrategyBinding.id).where(AdsStrategyBinding.next_at<=at,AdsStrategyBinding.profile_id.not_in(disabled_ads_profile_ids()),or_(AdsStrategyBinding.active==True,AdsStrategyBinding.runtime['rolled_back'].as_boolean().is_not(True)))))
    cache={}
    for identifier in ids:run_binding(identifier,now(),cache)
