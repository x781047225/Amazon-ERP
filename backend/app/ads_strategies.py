"""Reusable advertising rules. Saving templates never changes Amazon advertisements."""
import uuid,copy,re
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import Depends,HTTPException,Query
from pydantic import BaseModel,ConfigDict,Field,model_validator,field_validator
from sqlalchemy import select,text,func
from sqlalchemy.orm import aliased
from .models import AdsEntity,AdsProfile,AdsChange,now
from .ads_strategy_models import AdsStrategy,AdsStrategyBinding
from .ads_profile_policy import disabled_ads_profile_ids
from .advertising import router,profile_checked
from .auth import require_admin,principal,allowed_stores
from .db import Session
from .ads_workspace import remote_one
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
    kind:Literal['state','state_budget','budget','bid','inventory']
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

def binding_data(b):return {k:getattr(b,k) for k in ('id','template_id','profile_id','kind','entity_id','campaign_id','adgroup_id','name','field','active','original','runtime','updated_at')}

@router.get('/strategies')
def strategies(profile_id:str='',campaign_id:str='',adgroup_id:str=''):
    with Session() as db:
        if profile_id:profile_checked(db,profile_id)
        allowed=list(db.scalars(select(AdsProfile.id).where(AdsProfile.account.in_(allowed_stores()))))
        q=select(AdsStrategyBinding).where(AdsStrategyBinding.profile_id.in_(allowed),AdsStrategyBinding.profile_id.not_in(disabled_ads_profile_ids()))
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
        rows=db.execute(query.add_columns(campaign.data['budget'],item.data['bid'],group.data['defaultBid'])).all()
        bindings=[row[0] for row in rows]
        templates=list(db.scalars(select(AdsStrategy).where(AdsStrategy.deleted==False).order_by(AdsStrategy.name)))
        p=principal.get()
        if p and not p['is_admin']:templates=[t for t in templates if t.owner==p['username'] or t.id in {b.template_id for b in bindings}]
        if campaign_id or adgroup_id:templates=[t for t in templates if t.id in {b.template_id for b in bindings if b.active}]
        # Keep the capability field for clients loaded before this update.
        return {'templates':[template_data(t) for t in templates],'bindings':[
            {**binding_data(b),'daily_budget':daily_budget(budget),**bid_info(b.kind,bid,default)}
            for b,budget,bid,default in rows],'execution_enabled':True}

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
        records=db.execute(select(AdsChange,AdsProfile).join(AdsProfile,AdsProfile.id==AdsChange.profile_id).where(*conditions).order_by(AdsChange.created_at.desc(),AdsChange.id.desc()).offset((page-1)*page_size).limit(page_size))
        rows=[]
        for log,profile in records:
            rows.append({'id':log.id,'created_at':log.created_at,'updated_at':log.updated_at,'store':profile.account,'country':canonical(profile.country),'timezone':profile.timezone,'profile_id':profile.id,'name':log.before.get('_name') or log.entity_id,'kind':log.kind,'entity_id':log.entity_id,'action':log.before.get('_strategy_action','apply'),'status':log.status,'error':log.error,'changes':log.changes,'before':{k:log.before.get(k) for k in log.changes}})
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
        t.country=sites[0]
        t.name=body.name.strip();t.enabled=body.enabled;t.config=body.config.model_dump(mode='json');t.revision+=1;t.updated_at=now()
        bindings=select(AdsStrategyBinding,AdsProfile).join(AdsProfile,AdsStrategyBinding.profile_id==AdsProfile.id).where(
            AdsStrategyBinding.template_id==identifier,AdsStrategyBinding.active==True)
        for b,profile in db.execute(bindings):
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
            if b.runtime.get('status') in ('failed','conflict'):
                b.runtime={**b.runtime,'rolled_back':True,'message':'已取消，保留外部当前值'}
    return {'ok':True}

@router.get('/strategy-options')
def strategy_options(profile_id:str,template_id:str,campaign_id:str='',adgroup_id:str=''):
    with Session() as db:
        p=profile_checked(db,profile_id);t=template_checked(db,template_id)
        if canonical(p.country) not in template_sites(t):raise HTTPException(422,'站点与模板不一致')
        kinds=['campaign'] if t.kind in ('state','state_budget','budget') else ['keyword','target'] if t.kind=='bid' else ['ad']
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
            rows.append({'kind':e.kind,'id':e.entity_id,'name':e.name,'campaign_id':e.campaign_id,
                         'campaign_name':campaign.name if campaign else None,
                         **bid_info(e.kind,e.data.get('bid'),defaults.get(e.adgroup_id)),
                         'daily_budget':daily_budget(campaign.data.get('budget')) if campaign else None,
                         'adgroup_id':e.adgroup_id,'asin':e.data.get('asin'),'sku':e.data.get('sku')})
        return {'rows':rows}

class Selection(Strict):
    kind:Literal['campaign','keyword','target','ad']
    id:str
class Apply(Strict):
    profile_id:str
    entities:list[Selection]=Field(default_factory=list,max_length=500)
    remove_binding_ids:list[str]=Field(default_factory=list,max_length=500)
    @model_validator(mode='after')
    def check_changes(self):
        if not self.entities and not self.remove_binding_ids:raise ValueError('请先添加或移除对象')
        if len(set(self.remove_binding_ids))!=len(self.remove_binding_ids):raise ValueError('移除对象重复')
        return self

def removal_checked(db,ids,template_id,profile_id):
    rows=[]
    for identifier in sorted(ids):
        b=db.get(AdsStrategyBinding,identifier,with_for_update=True)
        if not b or b.template_id!=template_id or b.profile_id!=profile_id:raise HTTPException(404,'待移除应用记录不存在或不属于当前策略及账户')
        rows.append(b)
    return rows

def deactivate_binding(b):
    if not b.active:return
    b.active=False;b.next_at=now();b.runtime={**b.runtime,'rolled_back':False}
    if b.runtime.get('status') in ('failed','conflict'):
        b.runtime={**b.runtime,'rolled_back':True,'message':'已取消，保留外部当前值'}

class BatchApply(Strict):
    profiles:list[Apply]=Field(min_length=1,max_length=100)
    @model_validator(mode='after')
    def check_batch(self):
        if len({p.profile_id for p in self.profiles})!=len(self.profiles):raise ValueError('广告账户重复')
        if sum(len(p.entities)+len(p.remove_binding_ids) for p in self.profiles)>500:raise ValueError('一次最多调整500个对象')
        return self

@router.post('/strategies/{identifier}/apply')
def apply_template(identifier:str,body:Apply,actor=Depends(require_admin)):
    return apply_profiles(identifier,[body])

@router.post('/strategies/{identifier}/apply-batch')
def apply_template_batch(identifier:str,body:BatchApply,actor=Depends(require_admin)):
    return apply_profiles(identifier,body.profiles)

def apply_profiles(identifier,changes):
    # Validate every account before remote reads; save the entire draft in one transaction.
    accounts={};targets=[]
    with Session() as db:
        t=template_checked(db,identifier);revision=t.revision
        for body in changes:
            p=profile_checked(db,body.profile_id);accounts[p.id]=p
            if canonical(p.country) not in template_sites(t):raise HTTPException(422,'站点与模板不一致')
            removal_checked(db,body.remove_binding_ids,identifier,p.id)
            if len({(r.kind,r.id) for r in body.entities})!=len(body.entities):raise HTTPException(422,'应用对象重复')
            applied={(b.kind,b.entity_id) for b in db.scalars(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==identifier,AdsStrategyBinding.profile_id==p.id,AdsStrategyBinding.active==True))}
            if any((r.kind,r.id) in applied for r in body.entities):raise HTTPException(409,'所选对象已应用此策略，请勿重复应用')
            allowed={(r['kind'],r['id']) for r in strategy_options(p.id,identifier)['rows']}
            if any((r.kind,r.id) not in allowed for r in body.entities):raise HTTPException(422,'所选对象不适用于此模板')
            targets.append((p,[db.get(AdsEntity,(p.id,r.kind,r.id)) for r in body.entities]))
    field={'state':'state','state_budget':'state','budget':'dailyBudget','bid':'bid','inventory':'state'}[t.kind]
    prepared=[]
    for p,entities in targets:
        c=Client(p.id) if entities else None
        try:
            for e in entities:
                remote=remote_one(c,e.kind,e.entity_id)
                if not remote or remote.get('state')=='ARCHIVED':raise HTTPException(409,'广告对象已归档或不存在')
                value=(campaign_values(remote) if e.kind=='campaign' else remote).get(field)
                if value is None:raise HTTPException(409,'未取得原始值，请先同步广告')
                prepared.append((p,e,value))
        except AdsError as ex:raise HTTPException(502,str(ex)) from None
        finally:
            if c:c.close()
    with Session.begin() as db:
        # Stable lock order also serializes old single-account requests with batch requests.
        for pid in sorted(accounts):
            profile_checked(db,pid)
            db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':'ads-strategy-apply:'+pid})
        current=template_checked(db,identifier,lock=True)
        if current.revision!=revision:raise HTTPException(409,'模板已修改，请重新应用')
        removals=[]
        for body in changes:removals.extend(removal_checked(db,body.remove_binding_ids,identifier,body.profile_id))
        for p,e,value in prepared:
            conflicts=list(db.scalars(select(AdsStrategyBinding).where(AdsStrategyBinding.profile_id==p.id,AdsStrategyBinding.kind==e.kind,AdsStrategyBinding.entity_id==e.entity_id,AdsStrategyBinding.field==field)))
            if any(b.active or not b.runtime.get('rolled_back') for b in conflicts):raise HTTPException(409,'对象已有同类策略或回调尚未完成：'+e.name)
            next_at=now()
            if t.kind=='inventory' and t.config.get('inventory_frequency')=='daily':
                from .ads_strategy_worker import next_check
                next_at=next_check(t,p,next_at)
            db.add(AdsStrategyBinding(id=str(uuid.uuid4()),template_id=t.id,profile_id=p.id,kind=e.kind,entity_id=e.entity_id,campaign_id=e.entity_id if e.kind=='campaign' else e.campaign_id,adgroup_id=e.adgroup_id,name=e.name,field=field,original={'value':value},runtime={'last_value':value,'status':'waiting'},next_at=next_at))
        for b in removals:deactivate_binding(b)
    return {'applied':len(prepared),'removed':len(removals)}

@router.delete('/strategy-bindings/{identifier}')
def remove_binding(identifier:str,actor=Depends(require_admin)):
    with Session.begin() as db:
        b=db.get(AdsStrategyBinding,identifier)
        if not b:raise HTTPException(404,'应用记录不存在')
        profile_checked(db,b.profile_id);template_checked(db,b.template_id)
        deactivate_binding(b)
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
