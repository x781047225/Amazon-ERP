"""Reusable advertising rules. Saving templates never changes Amazon advertisements."""
import uuid,copy,re,math
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import Depends,HTTPException,Query
from pydantic import BaseModel,ConfigDict,Field,model_validator,field_validator
from sqlalchemy import select,text,func,tuple_
from sqlalchemy.orm import aliased
from .models import AdsEntity,AdsProfile,AdsChange,now
from .ads_strategy_models import AdsStrategy,AdsStrategyBinding
from .ads_profile_policy import disabled_ads_profile_ids
from .advertising import router,profile_checked,IDS
from .ads_strategy_models import StrategyApplyJob as Job
from .auth import require_admin,principal,allowed_stores
from .db import Session
from .ads_workspace import AUTO,remote_one
from .ads_controls import campaign_values
from .ads_client import Client,AdsError

def normalized_time(value, allow_midnight=False):
    if isinstance(value, str):
        match = re.fullmatch(r'(\d{1,2})(?::(\d{1,2}))?', value.strip().replace('：', ':'))
        if match:
            hour, minute = int(match[1]), int(match[2] or 0)
            if 0 <= hour <= 23 and 0 <= minute <= 59 or allow_midnight and hour == 24 and minute == 0:
                return f'{hour:02d}:{minute:02d}'
    raise ValueError('请输入有效时间，例如 05:00；结束时间可用 24:00' if allow_midnight else '请输入有效时间，例如 08:00（00:00 至 23:59）')

class Strict(BaseModel):model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class Window(Strict):
    start:str=Field(pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    end:str=Field(pattern=r'^(?:(?:[01]\d|2[0-3]):[0-5]\d|24:00)$')
    weekdays:list[int]=Field(default_factory=lambda:list(range(7)),min_length=1,max_length=7)
    dates:list[date]=Field(default_factory=list,max_length=366)
    state:Literal['ENABLED','PAUSED']='ENABLED'
    budget_operator:Literal['lt','le','eq','ge','gt']|None=None
    budget_amount:float|None=Field(default=None,ge=0,le=1000000)
    percent:float=Field(default=0,ge=-99,le=900)
    minimum:float|None=Field(default=None,gt=0,le=10000)
    maximum:float|None=Field(default=None,gt=0,le=1000000)
    @field_validator('start', 'end', mode='before')
    @classmethod
    def normalize_clock(cls, value, info):
        return normalized_time(value, info.field_name == 'end')
    @model_validator(mode='after')
    def check(self):
        if self.start==self.end:raise ValueError('起止时间不能相同；全天请选择00:00至24:00')
        if any(type(v)!=int or v<0 or v>6 for v in self.weekdays):raise ValueError('星期无效')
        if self.minimum and self.maximum and self.minimum>self.maximum:raise ValueError('下限不能高于上限')
        return self
class Configuration(Strict):
    # Legacy single-site rules only have the primary country on the template.
    countries:list[str]=Field(default_factory=list,max_length=64)
    @field_validator('countries')
    @classmethod
    def sites(cls,values):
        if any(not re.fullmatch('[A-Z]{2}',v) for v in values):raise ValueError('站点代码无效')
        return list(dict.fromkeys(canonical(v) for v in values))
    start:date|None=None
    end:date|None=None
    mode:Literal['daily','weekly','calendar']='daily'
    windows:list[Window]=Field(default_factory=list,max_length=50)
    baseline:Literal['original','fixed']='original'
    fixed:float|None=Field(default=None,gt=0,le=10000)
    rollback:Literal['original','fixed','multiple','none']='original'
    rollback_value:float|None=Field(default=None,gt=0,le=10000)
    rollback_state:Literal['ENABLED','PAUSED']='PAUSED'
    min_stock_days:Literal[7,14,30]|None=None
    acos_limit:float=Field(default=20,gt=0,le=10000)
    budget_step_mode:Literal['fixed','percent']='fixed'
    budget_percent:float|None=Field(default=None,gt=0,le=10000,multiple_of=0.01)
    budget_step:float=Field(default=1,gt=0,le=10000,multiple_of=0.01)
    inventory_fields:list[Literal['available','receiving','inbound']]=Field(default_factory=lambda:['available','receiving','inbound'],min_length=1,max_length=3)
    threshold:int=Field(default=10,ge=0,le=1000000)
    restore_threshold:int=Field(default=10,ge=0,le=1000000)
    inventory_frequency:Literal['hourly','daily']='hourly'
    inventory_time:str=Field(default='08:00',pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    execution:Literal['auto','manual']='auto'
    @field_validator('inventory_time', mode='before')
    @classmethod
    def normalize_inventory_clock(cls, value):
        return normalized_time(value)
    @model_validator(mode='after')
    def check(self):
        if self.start and self.end and self.end<self.start:raise ValueError('生效结束日期不能早于开始日期')
        if self.baseline=='fixed' and self.fixed is None:raise ValueError('请填写固定基准值')
        if self.restore_threshold<self.threshold:raise ValueError('恢复库存不能低于暂停阈值')
        if self.mode=='calendar' and any(not w.dates for w in self.windows):raise ValueError('请选择日历日期')
        return self
class Template(Strict):
    name:str=Field(min_length=1,max_length=120)
    country:str=Field(min_length=2,max_length=8)
    kind:Literal['state','state_budget','budget','acos_budget','bid','inventory']
    enabled:bool=True
    config:Configuration
    @model_validator(mode='after')
    def check(self):
        if self.config.countries and self.config.countries[0]!=canonical(self.country):
            raise ValueError('首个适用站点与模板不一致')
        if not self.name.strip():raise ValueError('请填写模板名称')
        if self.kind!='inventory' and not self.config.windows:raise ValueError('请添加时间段')
        if self.kind in ('bid','budget') and self.config.rollback in ('fixed','multiple') and self.config.rollback_value is None:raise ValueError('请填写回调值')
        if self.kind=='budget' and self.config.baseline=='fixed' and self.config.fixed<1:raise ValueError('预算至少为1')
        if self.kind=='acos_budget':
            if self.config.budget_step_mode=='percent' and self.config.budget_percent is None:
                raise ValueError('请填写原预算百分比')
            if self.config.execution!='auto' or self.config.baseline!='original' or self.config.rollback!='original':
                raise ValueError('ACOS 预算按最新日预算自动调整和还原')
        if self.kind=='state_budget' and any(w.budget_operator is None or w.budget_amount is None for w in self.config.windows):raise ValueError('请为每个时间段填写预算比较条件和金额')
        # Reject overlapping intervals (including windows spilling into the following day).
        occupied=set()
        for w in self.config.windows:
            a=minute(w.start);b=minute(w.end);b=b if b>a else b+1440
            anchors=[d.toordinal() for d in w.dates] if self.config.mode=='calendar' else (w.weekdays if self.config.mode=='weekly' else range(7))
            for d in anchors:
                for m in range(a,b):
                    key=d*1440+m if self.config.mode=='calendar' else (d*1440+m)%(7*1440)
                    if key in occupied:raise ValueError('时间段重叠，请调整')
                    occupied.add(key)
        return self

def minute(v):h,m=v.split(':');return int(h)*60+int(m)
def canonical(c):return 'UK' if c=='GB' else c
def template_sites(t):
    return t.config.get('countries') or [t.country]

def template_checked(db,identifier,lock=False):
    t=db.get(AdsStrategy,identifier,with_for_update=lock);p=principal.get()
    if not t or t.deleted or (p and not p['is_admin'] and t.owner!=p['username']):raise HTTPException(404,'策略模板不存在')
    return t

def template_data(t):return {k:getattr(t,k) for k in ('id','name','country','kind','enabled','revision','config','owner','created_at','updated_at')}
def bid_info(kind,bid,default):
    if kind not in ('keyword','target'):return {}
    return {'current_bid':bid if bid is not None else default,
            'bid_inherited':bid is None and default is not None}

def daily_budget(budget):
    if not isinstance(budget,dict) or budget.get('budgetType','DAILY')!='DAILY':return None
    amount=budget.get('budget')
    return amount if type(amount) in (float,int) else None

def strategy_name(kind,entity_id,name,data):
    if kind not in ('keyword','target'):
        return name
    data=data or {}
    fallback=name if name and name!=entity_id else None
    if kind=='keyword':
        word=data.get('keywordText')
        match={'EXACT':'精准匹配','PHRASE':'词组匹配','BROAD':'广泛匹配'}.get(data.get('matchType'))
        if word and match:return f'{word} · {match}'
        return word or fallback or '关键词（待同步）'
    parts=[]
    for expr in data.get('expression') or data.get('resolvedExpression') or []:
        key=expr.get('type')
        value=expr.get('value')
        if key in AUTO:parts.append(AUTO[key])
        elif value is not None:
            parts.append(('品类 ' if key=='ASIN_CATEGORY_SAME_AS' else '')+str(value))
    return ' / '.join(parts) or fallback or ('自动投放（待同步）' if data.get('expressionType')=='AUTO' else '投放详情待同步')


def binding_data(b):return {k:getattr(b,k) for k in ('id','template_id','profile_id','kind','entity_id','campaign_id','adgroup_id','name','field','active','original','runtime','updated_at')}

def budget_preview(template,binding,profile,at):
    """Read-only target at response time, independent of the last worker result."""
    if not template or template.kind not in ('budget','bid') or not profile:return {}
    from .ads_strategy_worker import binding_base,desired,NO_CHANGE
    base=binding_base(template.config,binding)
    try:
        target,rolling=desired(template,binding,profile,at)
    except (ValueError,KeyError,TypeError,ArithmeticError):
        target,rolling=None,False
    if template.kind=='bid':
        return {'base_bid':base,'target_bid':None if target is NO_CHANGE else target}
    if target is None:return {'base_budget':base,'target_budget':None,'budget_note':'无法计算'}
    if target is NO_CHANGE:
        note='不回调' if rolling else '未生效 · '+str(template.config['start'])
        return {'base_budget':base,'target_budget':None,'budget_note':note}
    return {'base_budget':base,'target_budget':target,'budget_note':'失效回调' if rolling else ''}


@router.get('/strategies')
def strategies(profile_id:str='',campaign_id:str='',adgroup_id:str=''):
    with Session() as db:
        if profile_id:profile_checked(db,profile_id)
        profiles={p.id:p for p in db.execute(select(AdsProfile.id,AdsProfile.timezone).where(AdsProfile.account.in_(allowed_stores())))}
        q=select(AdsStrategyBinding).where(AdsStrategyBinding.profile_id.in_(list(profiles)),AdsStrategyBinding.profile_id.not_in(disabled_ads_profile_ids()))
        if profile_id:q=q.where(AdsStrategyBinding.profile_id==profile_id)
        if campaign_id:q=q.where(AdsStrategyBinding.campaign_id==campaign_id)
        if adgroup_id:
            group=db.get(AdsEntity,(profile_id,'adgroup',adgroup_id))
            q=q.where((AdsStrategyBinding.adgroup_id==adgroup_id)|((AdsStrategyBinding.kind=='campaign')&(AdsStrategyBinding.entity_id==(group.campaign_id if group else ''))))
        # Scope campaign budgets to the binding's own advertising profile.
        campaign=AdsEntity
        query=q.outerjoin(campaign,(campaign.profile_id==AdsStrategyBinding.profile_id)&
                          (campaign.kind=='campaign')&(campaign.entity_id==AdsStrategyBinding.campaign_id))
        item,group=aliased(AdsEntity),aliased(AdsEntity)
        binding=AdsStrategyBinding
        query=query.outerjoin(item,(binding.field=='bid')&(item.profile_id==binding.profile_id)&
                              (item.kind==binding.kind)&(item.entity_id==binding.entity_id))
        query=query.outerjoin(group,(group.profile_id==item.profile_id)&(group.kind=='adgroup')&
                              (group.entity_id==item.adgroup_id))
        rows=db.execute(query.add_columns(campaign.data['budget'],item.data,group.data['defaultBid'])).all()
        bindings=[row[0] for row in rows]
        templates=list(db.scalars(select(AdsStrategy).where(AdsStrategy.deleted==False).order_by(AdsStrategy.name)))
        p=principal.get()
        if p and not p['is_admin']:templates=[t for t in templates if t.owner==p['username'] or t.id in {b.template_id for b in bindings}]
        if campaign_id or adgroup_id:templates=[t for t in templates if t.id in {b.template_id for b in bindings if b.active}]
        by_id={t.id:t for t in templates}
        at=now()
        # Keep the capability field for clients loaded before this update.
        return {'templates':[template_data(t) for t in templates],'bindings':[
            {**binding_data(b),'name':strategy_name(b.kind,b.entity_id,b.name,settings),
             **budget_preview(by_id.get(b.template_id),b,profiles.get(b.profile_id),at),
             'daily_budget':daily_budget(budget),**bid_info(b.kind,(settings or {}).get('bid'),default)}
            for b,budget,settings,default in rows],'execution_enabled':True}

@router.get('/strategies/{identifier}/logs')
def strategy_logs(identifier:str,profile_id:str='',campaign_id:str='',adgroup_id:str='',status:Literal['','sending','succeeded','failed','unknown']='',page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
    with Session() as db:
        t=db.get(AdsStrategy,identifier)
        if not t:raise HTTPException(404,'策略模板不存在')
        allowed=list(db.scalars(select(AdsProfile.id).where(AdsProfile.account.in_(allowed_stores()))))
        if profile_id:profile_checked(db,profile_id)
        p=principal.get()
        visible=db.scalar(select(AdsStrategyBinding.id).where(AdsStrategyBinding.template_id==identifier,AdsStrategyBinding.profile_id.in_(allowed)).limit(1))
        historical=db.scalar(select(AdsChange.id).where(AdsChange.before['_strategy'].astext==identifier,AdsChange.profile_id.in_(allowed)).limit(1))
        if p and not p['is_admin'] and t.owner!=p['username'] and not visible and not historical:raise HTTPException(404,'策略模板不存在')
        conditions=[AdsChange.before['_strategy'].astext==identifier,AdsChange.profile_id.in_(allowed),AdsChange.status!='preview']
        if profile_id:conditions.append(AdsChange.profile_id==profile_id)
        if campaign_id:conditions.append(AdsChange.campaign_id==campaign_id)
        if adgroup_id:
            group=db.get(AdsEntity,(profile_id,'adgroup',adgroup_id))
            conditions.append((AdsChange.adgroup_id==adgroup_id)|((AdsChange.kind=='campaign')&(AdsChange.entity_id==(group.campaign_id if group else ''))))
        if status:conditions.append(AdsChange.status==status)
        total=db.scalar(select(func.count()).select_from(AdsChange).where(*conditions))
        records=db.execute(select(AdsChange,AdsProfile,AdsEntity.data).join(AdsProfile,AdsProfile.id==AdsChange.profile_id)
            .outerjoin(AdsEntity,(AdsEntity.profile_id==AdsChange.profile_id)&(AdsEntity.kind==AdsChange.kind)&
                       (AdsEntity.entity_id==AdsChange.entity_id)&AdsChange.kind.in_(['keyword','target']))
            .where(*conditions).order_by(AdsChange.created_at.desc(),AdsChange.id.desc()).offset((page-1)*page_size).limit(page_size))
        rows=[]
        for log,profile,settings in records:
            name=strategy_name(log.kind,log.entity_id,log.before.get('_name') or log.entity_id,settings)
            rows.append({'id':log.id,'created_at':log.created_at,'updated_at':log.updated_at,'store':profile.account,'country':canonical(profile.country),'timezone':profile.timezone,'profile_id':profile.id,'name':name,'kind':log.kind,'entity_id':log.entity_id,'action':log.before.get('_strategy_action','apply'),'status':log.status,'error':log.error,'changes':log.changes,'before':{k:log.before.get(k) for k in log.changes}})
        return {'rows':rows,'total':total}

@router.post('/strategies')
def create_template(body:Template,actor=Depends(require_admin)):
    with Session.begin() as db:
        t=AdsStrategy(id=str(uuid.uuid4()),owner=actor['username'],name=body.name.strip(),country=canonical(body.country),kind=body.kind,enabled=body.enabled,config=body.config.model_dump(mode='json'));db.add(t);db.flush();return template_data(t)

@router.put('/strategies/{identifier}')
def edit_template(identifier:str,body:Template,actor=Depends(require_admin)):
    with Session.begin() as db:
        t=template_checked(db,identifier,lock=True)
        if t.kind!=body.kind:raise HTTPException(422,'模板类型不能修改，请新建模板')
        sites=body.config.countries or [canonical(body.country)]
        if set(template_sites(t))-set(sites):
            used=db.scalars(select(AdsProfile.country).join(AdsStrategyBinding,AdsStrategyBinding.profile_id==AdsProfile.id)
                            .where(AdsStrategyBinding.template_id==identifier,AdsStrategyBinding.active==True))
            if any(canonical(code) not in sites for code in used):
                raise HTTPException(409,'请先移除该站点已应用的对象，再取消勾选站点')
        # Only execution changes invalidate queued work or reschedule bindings.
        # Older templates omit defaults and store their single site on the template.
        t.name=body.name.strip()
        t.updated_at=now()
        config=body.config.model_dump(mode='json')
        try:
            previous=Configuration.model_validate(t.config).model_dump(mode='json')
        except ValueError:
            previous=t.config
        if t.enabled==body.enabled and {**previous,'countries':template_sites(t)}=={**config,'countries':sites}:
            return template_data(t)
        prior_config=t.config
        t.country=sites[0]
        t.enabled=body.enabled
        t.config=config
        t.revision+=1
        bindings=select(AdsStrategyBinding,AdsProfile).join(AdsProfile,AdsStrategyBinding.profile_id==AdsProfile.id).where(
            AdsStrategyBinding.template_id==identifier,AdsStrategyBinding.active==True)
        for b,profile in db.execute(bindings):
            if t.kind in ('budget','bid') and 'baseline' not in b.original:
                from .ads_strategy_worker import binding_base
                b.original={**b.original,'baseline':binding_base(prior_config,b)}
            b.next_at=now()
            if t.enabled and t.kind=='inventory' and t.config.get('inventory_frequency')=='daily':
                from .ads_strategy_worker import next_check
                b.next_at=next_check(t,profile,b.next_at)
            b.runtime={**b.runtime,'rolled_back':False}
        return template_data(t)

@router.delete('/strategies/{identifier}')
def delete_template(identifier:str,actor=Depends(require_admin)):
    with Session.begin() as db:
        t=template_checked(db,identifier);t.deleted=True;t.enabled=False;t.revision+=1
        for b in db.scalars(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==identifier,AdsStrategyBinding.active==True)):
            b.active=False;b.next_at=now();b.runtime={**b.runtime,'rolled_back':False}
            if b.runtime.get('status') in ('failed','conflict') and not b.runtime.get('acos_added'):
                b.runtime={**b.runtime,'rolled_back':True,'message':'已取消，保留外部当前值'}
    return {'ok':True}

@router.get('/strategy-options')
def strategy_options(profile_id:str,template_id:str,campaign_id:str='',adgroup_id:str=''):
    with Session() as db:
        p=profile_checked(db,profile_id);t=template_checked(db,template_id)
        if canonical(p.country) not in template_sites(t):raise HTTPException(422,'站点与模板不一致')
        kinds=['campaign'] if t.kind in ('state','state_budget','budget','acos_budget') else ['keyword','target'] if t.kind=='bid' else ['ad']
        q=select(AdsEntity).where(AdsEntity.profile_id==profile_id,AdsEntity.kind.in_(kinds),AdsEntity.state!='ARCHIVED')
        if campaign_id:q=q.where((AdsEntity.entity_id==campaign_id) if kinds==['campaign'] else AdsEntity.campaign_id==campaign_id)
        if adgroup_id and kinds!=['campaign']:q=q.where(AdsEntity.adgroup_id==adgroup_id)
        entities=list(db.scalars(q.order_by(AdsEntity.name)))
        applied={(b.kind,b.entity_id) for b in db.scalars(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==template_id,AdsStrategyBinding.profile_id==profile_id,AdsStrategyBinding.active==True))}
        entities=[e for e in entities if (e.kind,e.entity_id) not in applied]
        campaigns={e.entity_id:e for e in (entities if kinds==['campaign'] else db.scalars(
            select(AdsEntity).where(AdsEntity.profile_id==profile_id,AdsEntity.kind=='campaign')))}
        defaults={}
        if t.kind=='bid':
            defaults=dict(db.execute(select(AdsEntity.entity_id,AdsEntity.data['defaultBid']).where(
                AdsEntity.profile_id==profile_id,AdsEntity.kind=='adgroup')).all())
        rows=[]
        for e in entities:
            campaign=campaigns.get(e.entity_id if e.kind=='campaign' else e.campaign_id)
            rows.append({'kind':e.kind,'id':e.entity_id,'name':strategy_name(e.kind,e.entity_id,e.name,e.data),'campaign_id':e.campaign_id,
                         'campaign_name':campaign.name if campaign else None,
                         **bid_info(e.kind,e.data.get('bid'),defaults.get(e.adgroup_id)),
                         'daily_budget':daily_budget(campaign.data.get('budget')) if campaign else None,
                         'adgroup_id':e.adgroup_id,'asin':e.data.get('asin'),'sku':e.data.get('sku')})
        if t.kind=='acos_budget':
            from .ads_campaign_cover import campaign_cover
            return {'rows':rows,'stock_cover':campaign_cover(db,p,now())}
        return {'rows':rows}

APPLY_LIMIT=3000

class Selection(Strict):
    kind:Literal['campaign','keyword','target','ad']
    id:str
class Apply(Strict):
    profile_id:str
    entities:list[Selection]=Field(default_factory=list,max_length=APPLY_LIMIT)
    remove_binding_ids:list[str]=Field(default_factory=list,max_length=APPLY_LIMIT)
    @model_validator(mode='after')
    def check_changes(self):
        if len(self.entities)+len(self.remove_binding_ids)>APPLY_LIMIT:raise ValueError(f'一次最多调整{APPLY_LIMIT}个对象')
        if not self.entities and not self.remove_binding_ids:raise ValueError('请先添加或移除对象')
        if len(set(self.remove_binding_ids))!=len(self.remove_binding_ids):raise ValueError('移除对象重复')
        return self

def removal_checked(db,ids,template_id,profile_id):
    if not ids:return []
    rows=list(db.scalars(select(AdsStrategyBinding).where(
        AdsStrategyBinding.id.in_(ids),AdsStrategyBinding.template_id==template_id,
        AdsStrategyBinding.profile_id==profile_id).order_by(AdsStrategyBinding.id).with_for_update()))
    if len(rows)!=len(ids):raise HTTPException(404,'待移除应用记录不存在或不属于当前策略及账户')
    return rows

def deactivate_binding(b):
    if not b.active:return
    b.active=False;b.next_at=now();b.runtime={**b.runtime,'rolled_back':False}
    if b.runtime.get('status') in ('failed','conflict') and not b.runtime.get('acos_added'):
        b.runtime={**b.runtime,'rolled_back':True,'message':'已取消，保留外部当前值'}

class BatchApply(Strict):
    profiles:list[Apply]=Field(min_length=1,max_length=100)
    @model_validator(mode='after')
    def check_batch(self):
        if len({p.profile_id for p in self.profiles})!=len(self.profiles):raise ValueError('广告账户重复')
        if sum(len(p.entities)+len(p.remove_binding_ids) for p in self.profiles)>APPLY_LIMIT:raise ValueError(f'一次最多调整{APPLY_LIMIT}个对象')
        return self

@router.post('/strategies/{identifier}/apply')
def apply_template(identifier:str,body:Apply,actor=Depends(require_admin)):
    return apply_profiles(identifier,[body])

@router.post('/strategies/{identifier}/apply-batch')
def apply_template_batch(identifier:str,body:BatchApply,actor=Depends(require_admin)):
    return apply_profiles(identifier,body.profiles)

def read_targets(client, entities, batch):
    if not batch:
        for e in entities:
            yield [(e,remote_one(client,e.kind,e.entity_id))]
        return
    for kind in dict.fromkeys(e.kind for e in entities):
        group=[e for e in entities if e.kind==kind]
        key=IDS[kind]
        for i in range(0,len(group),50):
            chunk=group[i:i+50]
            try:rows=client.list(kind,{key+'Filter':{'include':[e.entity_id for e in chunk]}})
            except AdsError:
                yield [(e,None) for e in chunk]
                continue
            by_id={str(row[key]):row for row in rows}
            yield [(e,by_id.get(e.entity_id)) for e in chunk]


def bid_locations(profile, entities):
    if not entities:return []
    keys={(kind,key) for e in entities for kind,key in [('campaign',e.campaign_id),('adgroup',e.adgroup_id)] if key}
    with Session() as db:
        names={(kind,key):name for kind,key,name in db.execute(select(
            AdsEntity.kind,AdsEntity.entity_id,AdsEntity.name).where(
                AdsEntity.profile_id==profile.id,tuple_(AdsEntity.kind,AdsEntity.entity_id).in_(keys)))}
    result=[]
    for e in entities:
        campaign=names.get(('campaign',e.campaign_id)) or e.campaign_id or '未知活动'
        group=names.get(('adgroup',e.adgroup_id)) or e.adgroup_id or '未知广告组'
        label=strategy_name(e.kind,e.entity_id,e.name,e.data)
        location=f'{profile.account} · {canonical(profile.country)} · 账户尾号 {profile.id[-6:]} ｜ 活动 {campaign} ｜ 广告组 {group} ｜ {label} （{e.kind} ID {e.entity_id}）'
        result.append(' '.join(location.split()))
    return result


def valid_bid(value):
    return type(value) in (float,int) and math.isfinite(value) and 0<value<=10000


def group_defaults(client,chunk,cache,batch):
    ids=list(dict.fromkeys(e.adgroup_id for e,r in chunk if r and r.get('bid') is None
                           and e.adgroup_id and e.adgroup_id not in cache))
    if not ids:return
    cache.update(dict.fromkeys(ids))
    try:
        rows=client.list('adgroup',{'adGroupIdFilter':{'include':ids}}) if batch else [remote_one(client,'adgroup',ids[0])]
    except AdsError:return
    for row in rows:
        if row and row.get('state')!='ARCHIVED':
            gid=str(row.get('adGroupId') or (ids[0] if not batch else ''))
            if gid in ids:cache[gid]=row


def apply_profiles(identifier,changes,job=None):
    # Per-object exceptions are isolated for queued jobs. Authorization and revision
    # checks still gate the entire transaction, including removals.
    issues=[]
    def reject(p,e,reason):
        if job is None:raise HTTPException(409,reason+'：'+e.name)
        issues.append((p,e,reason))
    accounts={};targets=[]
    with Session() as db:
        t=template_checked(db,identifier);revision=t.revision
        if job and revision!=job.revision:raise HTTPException(409,'模板已修改，请重新选择对象')
        for body in changes:
            p=profile_checked(db,body.profile_id);accounts[p.id]=p
            if canonical(p.country) not in template_sites(t):raise HTTPException(422,'站点与模板不一致')
            removal_checked(db,body.remove_binding_ids,identifier,p.id)
            if len({(r.kind,r.id) for r in body.entities})!=len(body.entities):raise HTTPException(422,'应用对象重复')
            applied={(b.kind,b.entity_id) for b in db.scalars(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==identifier,AdsStrategyBinding.profile_id==p.id,AdsStrategyBinding.active==True))}
            allowed={(r['kind'],r['id']) for r in strategy_options(p.id,identifier)['rows']}
            keys=[(r.kind,r.id) for r in body.entities]
            items={(e.kind,e.entity_id):e for e in db.scalars(select(AdsEntity).where(
                AdsEntity.profile_id==p.id,tuple_(AdsEntity.kind,AdsEntity.entity_id).in_(keys)))}
            valid=[]
            for key in keys:
                e=items.get(key)
                if not e:
                    if job is None:raise HTTPException(422,'所选对象不适用于此模板')
                    e=AdsEntity(kind=key[0],entity_id=key[1],data={},name=key[1])
                    reject(p,e,'本地未找到投放，请同步广告')
                elif key in applied:reject(p,e,'所选对象已应用此策略，请勿重复应用')
                elif key not in allowed:
                    if job is None:raise HTTPException(422,'所选对象不适用于此模板')
                    reject(p,e,'已归档或不适用于此模板')
                else:valid.append(e)
            targets.append((p,valid))
    field={'state':'state','state_budget':'state','budget':'dailyBudget','acos_budget':'dailyBudget','bid':'bid','inventory':'state'}[t.kind]
    prepared=[]
    for p,entities in targets:
        defaults={}
        c=None
        try:
            if not entities:continue
            try:c=Client(p.id)
            except AdsError:
                for e in entities:reject(p,e,'账户暂时无法读取，请核对授权后重试')
                continue
            for chunk in read_targets(c,entities,job is not None):
                if field=='bid':group_defaults(c,chunk,defaults,job is not None)
                for e,remote in chunk:
                    if not remote or remote.get('state')=='ARCHIVED':
                        reject(p,e,'广告对象已归档或不存在，或暂时无法读取')
                        continue
                    value=(campaign_values(remote) if e.kind=='campaign' else remote).get(field)
                    inherited=field=='bid' and value is None
                    if inherited:
                        parent=defaults.get(e.adgroup_id) or {}
                        if str(remote.get('adGroupId') or e.adgroup_id)!=e.adgroup_id or str(parent.get('campaignId') or e.campaign_id)!=e.campaign_id:
                            reject(p,e,'广告组归属已变化，请先同步广告')
                            continue
                        value=parent.get('defaultBid')
                    if field=='bid' and not valid_bid(value):
                        reject(p,e,'无独立竞价，且无法取得有效广告组默认竞价' if inherited else '独立竞价无效')
                        continue
                    if value is None:
                        reject(p,e,'未取得原始值，请先同步广告')
                        continue
                    original={'value':value}
                    if inherited:original['bid_inherited']=True
                    prepared.append((p,e,original))
                if job:
                    with Session.begin() as db:
                        progress=running_job(db,job.id)
                        progress.checked=len(prepared)+len(issues)
                        progress.updated_at=now()
        except AdsError as ex:raise HTTPException(502,str(ex)) from None
        finally:
            if c:c.close()
    if job:
        principal.set(job_actor(job))
    with Session.begin() as db:
        if job:
            progress=running_job(db,job.id)
        # Stable lock order also serializes old single-account requests with batch requests.
        for pid in sorted(accounts):
            profile_checked(db,pid)
            db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':'ads-strategy-apply:'+pid})
        current=template_checked(db,identifier,lock=True)
        if current.revision!=revision:raise HTTPException(409,'模板已修改，请重新应用')
        removals=[]
        for body in changes:removals.extend(removal_checked(db,body.remove_binding_ids,identifier,body.profile_id))
        binding=AdsStrategyBinding
        keys=[(p.id,e.kind,e.entity_id) for p,e,_ in prepared]
        conflicts={(b.profile_id,b.kind,b.entity_id) for b in db.scalars(select(binding).where(
            binding.field==field,tuple_(binding.profile_id,binding.kind,binding.entity_id).in_(keys)))
            if b.active or not b.runtime.get('rolled_back')}
        saved=0
        for p,e,original in prepared:
            label=strategy_name(e.kind,e.entity_id,e.name,e.data)
            if (p.id,e.kind,e.entity_id) in conflicts:
                reject(p,e,'对象已有同类策略或回调尚未完成')
                continue
            saved+=1
            if t.kind in ('budget','bid') and t.config.get('baseline')=='fixed':
                original['baseline']=t.config['fixed']
            next_at=now()
            if t.kind=='inventory' and t.config.get('inventory_frequency')=='daily':
                from .ads_strategy_worker import next_check
                next_at=next_check(t,p,next_at)
            db.add(AdsStrategyBinding(id=str(uuid.uuid4()),template_id=t.id,profile_id=p.id,kind=e.kind,entity_id=e.entity_id,campaign_id=e.entity_id if e.kind=='campaign' else e.campaign_id,adgroup_id=e.adgroup_id,name=label,field=field,original=original,runtime={'last_value':original['value'],'status':'waiting'},next_at=next_at))
        for b in removals:deactivate_binding(b)
        if job:
            progress.status='succeeded'
            if issues:
                details=[]
                for profile in accounts.values():
                    failed=[(e,reason) for p,e,reason in issues if p.id==profile.id]
                    labels=bid_locations(profile,[e for e,_ in failed])
                    for (e,reason),location in zip(failed,labels):
                        details.append(dict(profile_id=profile.id,kind=e.kind,id=e.entity_id,
                                            message=reason+' ｜ '+location))
                progress.payload={**progress.payload,'issues':details}
                success=saved+len(removals)
                progress.status='partial' if success else 'failed'
                progress.error=f'已保存 {success} 个，异常 {len(details)} 个'
            progress.checked=progress.total
            progress.updated_at=now()
    return {'applied':saved,'removed':len(removals)}

@router.delete('/strategy-bindings/{identifier}')
def remove_binding(identifier:str,actor=Depends(require_admin)):
    with Session.begin() as db:
        b=db.get(AdsStrategyBinding,identifier)
        if not b:raise HTTPException(404,'应用记录不存在')
        profile_checked(db,b.profile_id);template_checked(db,b.template_id)
        deactivate_binding(b)
    return {'ok':True}

class BaselineEdit(Strict):
    expected:float=Field(strict=True,gt=0)
    value:float=Field(strict=True,gt=0,le=10000)

@router.post('/strategy-bindings/{identifier}/baseline')
def edit_baseline(identifier:str,body:BaselineEdit,actor=Depends(require_admin)):
    from .ads_strategy_worker import binding_base,numeric,execution_event,price_target
    with Session.begin() as db:
        if not db.scalar(text('SELECT pg_try_advisory_xact_lock(hashtext(:k))'),{'k':'ads-rule:'+identifier}):
            raise HTTPException(409,'策略执行中，请稍后再修改')
        b=db.get(AdsStrategyBinding,identifier,with_for_update=True)
        if not b or not b.active:raise HTTPException(404,'应用记录不存在或已取消')
        p=profile_checked(db,b.profile_id)
        t=template_checked(db,b.template_id)
        if t.kind not in ('budget','bid'):raise HTTPException(422,'仅支持分时预算和分时竞价')
        if b.runtime.get('status') in ('sending','unknown'):raise HTTPException(409,'请等待上次提交结果核对完成')
        minimum=1 if t.kind=='budget' else 0.02
        if body.value<minimum or numeric(body.value)!=body.value:raise HTTPException(422,f'基准至少为 {minimum}，最多两位小数')
        old=binding_base(t.config,b)
        if old!=body.expected:raise HTTPException(409,'基准已变更，请刷新后重试')
        if old==body.value:return {'ok':True}
        for w in t.config.get('windows',[]):
            try:price_target(b.field,body.value,w)
            except ValueError as ex:raise HTTPException(422,f"{w['start']}–{w['end']}：{ex}") from ex
        label='基准预算' if t.kind=='budget' else '基准竞价'
        message=f"{actor['username']} 修改{label}：{old} → {body.value} {p.currency}"
        b.original={**b.original,'baseline':body.value}
        b.runtime={**b.runtime,'status':'baseline_changed','approved':None,'pending_value':None,'message':message}
        b.next_at=b.updated_at=now()
        execution_event(db,b,t,'succeeded',message)
    return {'ok':True}

@router.post('/strategy-bindings/{identifier}/approve')
def approve_binding(identifier:str,actor=Depends(require_admin)):
    with Session.begin() as db:
        b=db.get(AdsStrategyBinding,identifier)
        if not b:raise HTTPException(404,'应用记录不存在')
        profile_checked(db,b.profile_id)
        if b.runtime.get('status')!='pending':raise HTTPException(409,'没有待确认的调整')
        b.runtime={**b.runtime,'approved':b.runtime.get('pending_value')};b.next_at=now()
    return {'ok':True}


LIVE=('queued','running')


def job_data(job):
    result={k:getattr(job,k) for k in ('id','template_id','name','status','checked','total','error','created_at')}
    if job.payload.get('issues'):
        result.update(bid_details=True,failed_count=len(job.payload['issues']))
    elif job.error and '个投放没有独立竞价' in job.error:
        result.update(error=job.error.split('\n',1)[0],bid_details=True)
    elif job.error=='未取得原始值，请先同步广告' and any(
        e['kind'] in ('keyword','target') for p in job.payload['profiles'] for e in p.get('entities',[])):
        result.update(bid_details=True,bid_snapshot=True)
    return result


def enqueue_apply(db,identifier,body,actor,revision=None):
    t=template_checked(db,identifier,lock=True)
    if revision is not None and t.revision!=revision:
        raise HTTPException(409,'模板已修改，请重新选择对象')
    for change in body.profiles:
        profile=profile_checked(db,change.profile_id)
        if canonical(profile.country) not in template_sites(t):
            raise HTTPException(422,'站点与模板不一致')
    payload=body.model_dump(mode='json')
    existing=db.scalar(select(Job).where(Job.template_id==identifier,Job.status.in_(LIVE)))
    if existing:
        if existing.user_id==actor['id'] and existing.payload==payload and existing.revision==t.revision:
            return job_data(existing)
        raise HTTPException(409,'该模板已有应用任务，请待任务完成后刷新')
    job=Job(id=str(uuid.uuid4()),user_id=actor['id'],template_id=t.id,name=t.name,
            revision=t.revision,payload=payload,
            total=sum(len(c.entities)+len(c.remove_binding_ids) for c in body.profiles))
    db.add(job)
    db.flush()
    return job_data(job)


@router.post('/strategies/{identifier}/apply-job',status_code=202)
def submit_apply(identifier:str,body:BatchApply,actor=Depends(require_admin)):
    with Session.begin() as db:
        return enqueue_apply(db,identifier,body,actor)


@router.get('/strategy-apply-jobs')
def apply_jobs():
    from .permissions import require
    require('advertising','operate')
    with Session() as db:
        q=select(Job).where(Job.user_id==principal.get()['id']).order_by(Job.created_at.desc())
        return {'rows':[job_data(j) for j in db.scalars(q.where(Job.status.in_(LIVE)))]+[
            job_data(j) for j in db.scalars(q.where(Job.status.not_in(LIVE)).limit(10))]}


@router.get('/strategy-apply-jobs/{job_id}/missing-bids')
def missing_bid_details(job_id:str):
    from .permissions import require
    require('advertising','operate')
    with Session() as db:
        job=db.get(Job,job_id)
        if not job or job.user_id!=principal.get()['id'] or not job_data(job).get('bid_details'):
            raise HTTPException(404,'未找到投放明细')
        historical=job_data(job).get('bid_snapshot')
        rows=[]
        for change in job.payload['profiles']:
            profile=profile_checked(db,change['profile_id'])
            if historical:
                keys=[(e['kind'],e['id']) for e in change.get('entities',[]) if e['kind'] in ('target','keyword')]
                missing=list(db.scalars(select(AdsEntity).where(
                    AdsEntity.profile_id==profile.id, tuple_(AdsEntity.kind,AdsEntity.entity_id).in_(keys),
                    AdsEntity.data['bid'].astext.is_(None))))
                rows.extend(bid_locations(profile,missing))
        if job.payload.get('issues'):return {'rows':[x['message'] for x in job.payload['issues']]}
        return {'rows':rows if historical else job.error.splitlines()[1:]}


@router.post('/strategy-apply-jobs/{job_id}/retry',status_code=202)
def retry_apply(job_id:str,actor=Depends(require_admin)):
    with Session.begin() as db:
        j=db.get(Job,job_id)
        if not j or j.user_id!=actor['id'] or j.status not in ('failed','partial'):
            raise HTTPException(409,'仅可重试自己的失败任务')
        payload=j.payload
        if payload.get('issues'):
            retry={}
            for item in payload['issues']:
                retry.setdefault(item['profile_id'],[]).append({'id':item['id'],'kind':item['kind']})
            payload={'profiles':[{'profile_id':pid,'entities':entities} for pid,entities in retry.items()]}
        return enqueue_apply(db,j.template_id,BatchApply.model_validate(payload),actor,j.revision)


def job_actor(job):
    from .auth import public_user
    from .models import User
    from .permissions import can
    with Session() as db:
        user=db.get(User,job.user_id)
        actor=public_user(user) if user and user.active else None
        if not can(actor,'advertising','operate'):
            raise HTTPException(403,'广告操作权限已失效')
        return actor


def running_job(db,identifier):
    row=db.get(Job,identifier,with_for_update=True)
    if not row or row.status!='running':
        raise HTTPException(409,'任务已结束')
    return row


def run_next_apply():
    from sqlalchemy import update
    with Session.begin() as db:
        db.execute(update(Job).where(Job.status=='queued',Job.created_at<now()-timedelta(minutes=30))
                   .values(status='failed',error='排队超时，未保存，请重试',updated_at=now()))
        db.execute(update(Job).where(Job.status=='running',Job.updated_at<now()-timedelta(minutes=15))
                   .values(status='failed',error='处理超时，未保存，请重试',updated_at=now()))
        job=db.scalar(select(Job).where(Job.status=='queued').order_by(Job.created_at)
                      .limit(1).with_for_update(skip_locked=True))
        if not job:return
        job.status='running'
        job.updated_at=now()
    token=principal.set(None)
    try:
        principal.set(job_actor(job))
        apply_profiles(job.template_id,BatchApply.model_validate(job.payload).profiles,job)
    except Exception as ex:
        message=str(ex.detail) if isinstance(ex,HTTPException) and ex.status_code<500 else '核对或保存失败，请稍后重试'
        with Session.begin() as db:
            row=db.get(Job,job.id,with_for_update=True)
            if row and row.status=='running':
                row.status='failed'
                row.error=message
                row.updated_at=now()
    finally:
        principal.reset(token)


class ClearJobs(Strict):
    ids:list[str]=Field(max_length=10)


@router.post('/strategy-apply-jobs/clear')
def clear_apply_jobs(body:ClearJobs,actor=Depends(require_admin)):
    from sqlalchemy import delete
    with Session.begin() as db:
        db.execute(delete(Job).where(Job.user_id==actor['id'],Job.id.in_(body.ids),
                                     Job.status.in_(['failed','succeeded','partial'])))
    return {'ok':True}
