"""Confirmed SP creation workflows. Writes are checkpointed and never replayed automatically."""
import copy, hashlib, json, re, uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Literal
from types import SimpleNamespace
from fastapi import BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from .advertising import router, profile_checked, IDS, profile_metadata
from .ads_client import Client, AdsError, AdsUnknown
from .ads_campaign_copy import copy_draft, source_campaign, source_groups, check_destination
from .ads_controls import PLACEMENTS, campaign_payload, validate_campaign, save_note
from .ads_keyword_validation import validate_keyword
from .ads_workspace import remote_one, enrich, bulk_permission
from .ads_suggestions import AUTO, expression_key, parse_recommendations
from .auth import require_admin
from .db import Session
from .models import AdsEntity, AdsChange, Listing, now

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
class Product(Strict):
    sku: str = Field(max_length=200)
    asin: str = ''
class AutoTarget(Strict):
    type: Literal['QUERY_HIGH_REL_MATCHES','QUERY_BROAD_REL_MATCHES','ASIN_SUBSTITUTE_RELATED','ASIN_ACCESSORY_RELATED']
    enabled: bool = True
    bid: float | None = Field(default=None, gt=0, le=10000)
class Keyword(Strict):
    text: str = Field(min_length=1, max_length=250)
    match: Literal['EXACT','PHRASE','BROAD','NEGATIVE_EXACT','NEGATIVE_PHRASE']
    bid: float | None = Field(default=None, gt=0, le=10000)
class ProductTarget(Strict):
    asin: str = Field(pattern=r'^[A-Z0-9]{10}$')
    bid: float | None = Field(default=None, gt=0, le=10000)
class CopySource(Strict):
    profile_id: str
    campaign_id: str
    adgroup_id: str | None = Field(default=None, min_length=1)
    extra_adgroup_ids: list[str] = Field(default_factory=list)

class GroupDraft(Strict):
    name: str = Field(default='广告商品',min_length=1, max_length=255)
    default_bid: float = Field(default=1,gt=0, le=10000)
    paused: bool = False
    products: list[Product] = Field(min_length=1, max_length=100)
    auto_targets: list[AutoTarget] = Field(default_factory=list, max_length=4)
    keywords: list[Keyword] = Field(default_factory=list, max_length=1000)
    targets: list[ProductTarget] = Field(default_factory=list, max_length=1000)
    negative_keywords: list[Keyword] = Field(default_factory=list, max_length=1000)
    negative_asins: list[str] = Field(default_factory=list, max_length=1000)

class Creation(GroupDraft):
    state: Literal['ENABLED','PAUSED'] = 'ENABLED'
    profile_id: str
    mode: Literal['campaign','adgroup','ad']
    adgroup_id: str = ''
    campaign_id: str = ''
    campaign: dict = Field(default_factory=dict)
    targeting: Literal['AUTO','MANUAL'] = 'AUTO'
    copy_source: CopySource | None = None
    extra_groups: list[GroupDraft] = Field(default_factory=list)

@router.get('/create/copy')
def campaign_copy(profile_id:str,campaign_id:str,adgroup_id:str|None=None,actor=Depends(require_admin)):
    bulk_permission(actor,'campaign','operate')
    with Session() as db:
        return copy_draft(db,profile_checked(db,profile_id),campaign_id,adgroup_id)

@router.post('/create/copy-groups')
def campaign_group_copy(body:CopySource,actor=Depends(require_admin)):
    bulk_permission(actor,'campaign','operate')
    if not body.adgroup_id:
        raise HTTPException(422,'请选择广告组')
    with Session() as db:
        return copy_draft(db,profile_checked(db,body.profile_id),body.campaign_id,
                          body.adgroup_id,body.extra_adgroup_ids)


def option_created_at(entity, local_dates):
    value=(entity.data.get('extendedData') or {}).get('creationDateTime')
    try:
        stamp=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp
    except (ValueError,TypeError):
        return local_dates.get((entity.kind,entity.entity_id))

@router.get('/create/options')
def options(profile_id: str, refresh: bool=False):
    with Session() as db:profile_checked(db,profile_id)
    warnings=[]
    if refresh:
        from .ads_live import save_current
        c=None
        try:
            c=Client(profile_id)
            for kind,label in [('campaign','广告活动'),('adgroup','广告组')]:
                try:
                    started=now()
                    save_current(profile_id,kind,c.list(kind),started)
                except AdsError:
                    warnings.append(label+'列表暂未刷新，正在显示已保存结果，请稍后刷新列表。')
        except AdsError:
            warnings.append('暂时无法读取亚马逊活动列表，正在显示已保存结果。')
        finally:
            if c:c.close()
    with Session() as db:
        p=profile_checked(db,profile_id)
        local_dates={}
        # Creation plans can contain every SKU/keyword. Project only step identities and dates.
        for kind,identifier,created in db.execute(text("SELECT step->>'kind',step->>'id',min(created_at) FROM ads_changes, LATERAL jsonb_array_elements(COALESCE(\"before\"->'steps','[]'::jsonb)) step WHERE profile_id=:profile AND kind IN ('create_campaign','create_adgroup') AND step->>'kind' IN ('campaign','adgroup') AND COALESCE(step->>'id','')<>'' GROUP BY step->>'kind',step->>'id'"),{'profile':profile_id}):
            local_dates[(kind,identifier)]=created
        def records(kind):
            result=[]
            fields=select(AdsEntity.entity_id,AdsEntity.name,AdsEntity.state,AdsEntity.campaign_id,
                AdsEntity.data['extendedData']['creationDateTime'].as_string(),
                AdsEntity.data['targetingType'].as_string(),AdsEntity.data['dynamicBidding']['strategy'].as_string(),AdsEntity.data['defaultBid'])
            for identifier,name,state,campaign_id,created_at,targeting,strategy,default_bid in db.execute(fields.where(AdsEntity.profile_id==profile_id,AdsEntity.kind==kind,AdsEntity.state!='ARCHIVED')):
                created=option_created_at(SimpleNamespace(kind=kind,entity_id=identifier,data={'extendedData':{'creationDateTime':created_at}}),local_dates)
                row={'id':identifier,'name':name,'created_at':created.isoformat() if created else None}
                if kind=='campaign':row.update(targeting=targeting,strategy=strategy or 'LEGACY_FOR_SALES',state=state)
                else:row.update(campaign_id=campaign_id,default_bid=default_bid)
                result.append(row)
            result.sort(key=lambda r:(-datetime.fromisoformat(r['created_at']).timestamp() if r['created_at'] else float('inf'),r['name'],r['id']))
            return result
        return {'groups':records('adgroup'),'campaigns':records('campaign'),'warnings':warnings,'today':datetime.now(ZoneInfo(p.timezone)).date().isoformat(),'currency':p.currency,'timezone':p.timezone}

@router.get('/create/advanced-options')
def advanced_options(profile_id: str):
    with Session() as db:profile_checked(db,profile_id)
    c=Client(profile_id);result={'portfolios':[],'audiences':[],'warnings':[]}
    try:
        for key in ['portfolios','audiences']:
            try:result[key]=c.options(key)
            except AdsError as e:result['warnings'].append(str(e))
        return result
    finally:c.close()

def product_rows(db,p):
    ads=list(db.scalars(select(AdsEntity).where(AdsEntity.profile_id==p.id,AdsEntity.kind=='ad')))
    rows={}
    for e in ads:
        sku=e.data.get('sku')
        if sku:rows[sku]={'sku':sku,'asin':e.data.get('asin',''),'title':''}
    market='UK' if p.country=='GB' else p.country
    markets=['UK','GB'] if market=='UK' else [market]
    # Merge the current listing identity before inventory lookup, including unadvertised SKUs.
    for l in db.scalars(select(Listing).where(Listing.store==p.account,Listing.marketplace.in_(markets)).order_by(Listing.marketplace==market,Listing.id)):
        old=rows.get(l.sku,{})
        rows[l.sku]={**old,'sku':l.sku,'asin':l.asin or old.get('asin',''),'title':l.title,'image':l.image_url or old.get('image')}
    extra=enrich(db,p,[SimpleNamespace(entity_id=sku,data={'sku':sku,'asin':r['asin']}) for sku,r in rows.items()])
    return [{**row,**extra.get(sku,{}),'image':row.get('image') or extra.get(sku,{}).get('image')} for sku,row in rows.items()]

@router.get('/create/products')
def products(profile_id:str,q:str='',page:int=Query(1,ge=1),page_size:int=Query(10,ge=1,le=100),compact:bool=False,adgroup_id:str=''):
    with Session() as db:
        profile=profile_checked(db,profile_id)
        if compact:
            from .ads_product_picker import products_page
            result=products_page(db,profile,q,page,page_size)
            if adgroup_id:
                group=db.get(AdsEntity,(profile_id,'adgroup',adgroup_id))
                if not group or group.state=='ARCHIVED':raise HTTPException(404,'广告组不存在或已归档')
                existing={e.data.get('sku') for e in db.scalars(select(AdsEntity).where(AdsEntity.profile_id==profile_id,AdsEntity.kind=='ad',AdsEntity.adgroup_id==adgroup_id,AdsEntity.state!='ARCHIVED'))}
                result['existing_skus']=sorted(s for s in existing if s)
                for row in result['rows']:row['existing_in_group']=row['sku'] in existing
            return result
        from .ads_product_picker import products_page
        return products_page(db,profile,q,page,page_size,full=True)

class ResolveProducts(Strict):
    profile_id:str
    values:list[str]=Field(min_length=1,max_length=100)
    kind:Literal['sku','asin']='sku'
@router.post('/create/products/resolve')
def resolve_products(body:ResolveProducts):
    with Session() as db:rows=product_rows(db,profile_checked(db,body.profile_id))
    result=[];unresolved=[]
    for value in dict.fromkeys(v.strip() for v in body.values if v.strip()):
        found=[r for r in rows if str(r.get(body.kind,''))==(value.upper() if body.kind=='asin' else value)]
        if len(found)==1:result.append(found[0])
        elif body.kind=='sku' and not found:result.append({'sku':value,'asin':'','unverified':True})
        else:unresolved.append({'value':value,'reason':'对应多个SKU，请搜索并选择具体SKU' if found else '未找到此店铺SKU，请输入SKU'})
    return {'rows':result,'unresolved':unresolved}

def normalized(body,p,c):
    plan=body.model_dump();plan['name']=body.name.strip()
    # Keep the existing preview fingerprint for non-copy creation requests.
    if not body.copy_source:
        for key in ('copy_source','extra_groups','paused'):
            plan.pop(key)
    if not plan['name']:raise HTTPException(422,'请填写广告组名称')
    for row in plan['products']:
        row['sku']=row['sku'].strip();row['asin']=row['asin'].strip().upper()
        if not row['sku'] and body.copy_source and row['asin'] and profile_metadata(p)['account_type']=='vendor':continue
        if not row['sku'] or (row['asin'] and not re.fullmatch('[A-Z0-9]{10}',row['asin'])):raise HTTPException(422,'商品SKU或ASIN无效')
    if len({r['sku'] or r['asin'] for r in plan['products']})!=len(plan['products']):raise HTTPException(422,'不能重复添加同一个SKU')
    if body.mode=='ad':
        parent=remote_one(c,'adgroup',body.adgroup_id)
        campaign=remote_one(c,'campaign',body.campaign_id)
        if not parent or parent.get('state')=='ARCHIVED' or str(parent.get('campaignId'))!=body.campaign_id or not campaign or campaign.get('state')=='ARCHIVED':raise HTTPException(409,'请选择此账户下有效的广告活动和广告组')
        with Session() as db:
            valid={r['sku']:r for r in product_rows(db,p)}
            existing={e.data.get('sku') for e in db.scalars(select(AdsEntity).where(AdsEntity.profile_id==p.id,AdsEntity.kind=='ad',AdsEntity.adgroup_id==body.adgroup_id,AdsEntity.state!='ARCHIVED'))}
        for r in plan['products']:
            if r['sku'] not in valid or (r['asin'] and r['asin']!=valid[r['sku']].get('asin')):raise HTTPException(422,'请选择当前店铺站点的商品')
            if r['sku'] in existing:raise HTTPException(409,'该广告组已包含商品 '+r['sku'])
        return plan,parent
    today=datetime.now(ZoneInfo(p.timezone)).date().isoformat();parent=None
    if body.mode=='campaign':
        data=copy.deepcopy(body.campaign)
        allowed={'name','dailyBudget','portfolioId','startDate','endDate','biddingStrategy','offAmazonStrategy','site','audiences','note',*PLACEMENTS}
        if set(data)-allowed:raise HTTPException(422,'包含不支持的活动设置')
        if not isinstance(data.get('name'),str) or not 1<=len(data['name'].strip())<=128:raise HTTPException(422,'活动名称须为1至128个字符')
        data['name']=data['name'].strip()
        validate_campaign(data)
        if not isinstance(data.get('dailyBudget'),(float,int)) or isinstance(data['dailyBudget'],bool) or data['dailyBudget']<1:raise HTTPException(422,'每日预算至少1个账户货币单位')
        try:date.fromisoformat(data['startDate'])
        except (KeyError,ValueError,TypeError):raise HTTPException(422,'请选择开始日期')
        if data['startDate']<today or (data.get('endDate') and data['endDate']<data['startDate']):raise HTTPException(422,'开始日期不能早于站点今天，结束日期不能早于开始日期')
        if data.get('biddingStrategy') not in ['LEGACY_FOR_SALES','AUTO_FOR_SALES','MANUAL']:raise HTTPException(422,'请选择竞价策略')
        if data.get('site','ALL') not in ['ALL','AMAZON_BUSINESS']:raise HTTPException(422,'站点选择无效')
        if data.get('site')=='AMAZON_BUSINESS':
            if data.get('audiences') or data.get('placementBusiness',0):raise HTTPException(422,'企业购专属活动不能叠加企业购广告位或受众加价')
            data.pop('offAmazonStrategy',None);data.pop('placementBusiness',None);data.pop('audiences',None)
        if data.get('portfolioId') and not any(str(x.get('portfolioId'))==data['portfolioId'] for x in c.options('portfolios')):raise HTTPException(422,'广告组合不存在或不属于此账户')
        if data.get('audiences'):
            valid={str(x.get('audienceId')) for x in c.options('audiences')}
            if any(a['audienceSegments'][0]['audienceId'] not in valid for a in data['audiences']):raise HTTPException(422,'所选受众不属于此账户')
        plan['campaign']=data;plan['campaign_id']=''
    else:
        if body.campaign:raise HTTPException(422,'新建广告组不修改现有活动设置')
        parent=remote_one(c,'campaign',body.campaign_id)
        if not parent or parent.get('state')=='ARCHIVED':raise HTTPException(409,'活动已归档或不存在')
        if parent.get('targetingType')!=body.targeting:raise HTTPException(409,'投放类型须与所属广告活动一致，请重新选择活动')
        if parent.get('endDate') and parent['endDate']<today:raise HTTPException(409,'所属活动已结束，请先调整结束日期')
    validate_targets(body,plan,body.targeting)
    return plan,parent

def validate_targets(body,plan,targeting):
    if targeting=='AUTO':
        if {x.type for x in body.auto_targets}!=set(AUTO) or len(body.auto_targets)!=4 or not any(x.enabled for x in body.auto_targets):raise HTTPException(422,'自动投放需设置四类定向并至少开启一类')
        if body.keywords or body.targets:raise HTTPException(422,'自动活动不能添加手动投放')
    elif not body.keywords and not body.targets:raise HTTPException(422,'请添加关键词或商品投放')
    elif body.auto_targets:raise HTTPException(422,'手动活动不能添加自动定向')
    for field,negative in [('keywords',False),('negative_keywords',True)]:
        seen=set()
        for k in plan[field]:
            k['text']=k['text'].strip()
            if not k['text'] or k['match'].startswith('NEGATIVE_')!=negative:raise HTTPException(422,'关键词内容或匹配方式无效')
            key=(k['text'].casefold(),k['match'])
            if key in seen:raise HTTPException(422,'关键词和匹配方式重复')
            seen.add(key)
    if len({t['asin'] for t in plan['targets']})!=len(plan['targets']):raise HTTPException(422,'商品投放重复')
    if any(not re.fullmatch('[A-Z0-9]{10}',a) for a in body.negative_asins) or len(set(body.negative_asins))!=len(body.negative_asins):raise HTTPException(422,'否定ASIN无效或重复')


@router.post('/create/preview')
def preview_creation(body:Creation,actor=Depends(require_admin)):
    if (body.extra_groups or body.paused) and not body.copy_source:
        raise HTTPException(422,'仅复制广告活动时允许附加广告组')
    with Session() as db:
        p=profile_checked(db,body.profile_id)
        if body.copy_source:
            origin=profile_checked(db,body.copy_source.profile_id)
            source=source_campaign(db,origin,body.copy_source.campaign_id)
            if body.copy_source.extra_adgroup_ids and not body.copy_source.adgroup_id:
                raise HTTPException(422,'缺少首个广告组')
            if body.copy_source.adgroup_id:
                if origin.id != p.id:
                    raise HTTPException(422,'广告组只能复制到原店铺、原站点的同一广告账户')
                if len(body.extra_groups)>len(body.copy_source.extra_adgroup_ids):
                    raise HTTPException(422,'复制的广告组数量超过所选数量')
                source_groups(db,origin,source,[body.copy_source.adgroup_id,*body.copy_source.extra_adgroup_ids])
            check_destination(source,origin,p)
            if body.mode!='campaign' or body.targeting!=source.data['targetingType']:
                raise HTTPException(422,'复制活动不能更改投放方式')
            valid={r['sku']:r.get('asin') for r in product_rows(db,p)}
            vendor=profile_metadata(p)['account_type']=='vendor'
            # Same-store copies can precede the destination's catalog sync.
            originals=set()
            if origin.account==p.account:
                originals={((d.get('sku') or '').strip(),(d.get('asin') or '').strip().upper())
                    for d in db.scalars(select(AdsEntity.data).where(
                        AdsEntity.profile_id==origin.id,AdsEntity.campaign_id==source.entity_id,
                        AdsEntity.kind=='ad',AdsEntity.state=='ENABLED'))}
            by_asin={}
            for sku,asin in valid.items():
                if asin:by_asin.setdefault(asin,[]).append(sku)
            names=set()
            for g in [body,*body.extra_groups]:
                if not g.name.strip() or g.name.strip().casefold() in names:
                    raise HTTPException(422,'请核对广告组名称，不能重复或留空')
                names.add(g.name.strip().casefold())
                for product in g.products:
                    product.sku=product.sku.strip()
                    product.asin=product.asin.strip().upper()
                    sku,asin=product.sku,product.asin
                    if asin and not re.fullmatch('[A-Z0-9]{10}',asin):
                        raise HTTPException(422,f'{g.name} 的 ASIN 无效')
                    from_source=(sku,asin) in originals
                    if not from_source and (not sku or sku not in valid or (asin and valid[sku]!=asin)):
                        raise HTTPException(422,f'{g.name} 的商品 {sku or asin} 与目标账户不符，请重新选择')
                    if vendor:
                        product.asin=asin or valid.get(sku) or ''
                        if not re.fullmatch('[A-Z0-9]{10}',product.asin):
                            raise HTTPException(422,f'{g.name} 的 {sku} 缺少 Vendor 所需的 ASIN，请核对商品')
                        product.sku=''
                    elif not sku:
                        matches=by_asin.get(asin,[])
                        if len(matches)!=1:
                            raise HTTPException(422,f'{g.name} 的 {asin} 无法唯一匹配卖家 SKU，请核对商品')
                        product.sku=matches[0]
                    elif asin and valid.get(sku) and valid[sku]!=asin:
                        raise HTTPException(422,f'{g.name} 的 {sku} 在目标站点对应不同 ASIN，请核对商品')
    for g in [body,*body.extra_groups]:
        for item in g.keywords:validate_keyword(item.text)
    c=Client(body.profile_id)
    try:plan,parent=normalized(body,p,c)
    except AdsError as e:raise HTTPException(502,str(e)) from None
    finally:c.close()
    for group,entry in zip(body.extra_groups,plan.get('extra_groups',[])):
        entry['name']=group.name.strip()
        if len({r.sku or r.asin for r in group.products})!=len(group.products):
            raise HTTPException(422,'同一广告组中不能重复添加商品')
        validate_targets(group,entry,body.targeting)
    digest=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()
    with Session.begin() as db:
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':'ads-create:'+body.profile_id+actor['username']})
        recent=db.scalars(select(AdsChange).where(AdsChange.profile_id==body.profile_id,AdsChange.actor==actor['username'],AdsChange.kind.in_(['create_campaign','create_adgroup','create_ad']),AdsChange.created_at>now()-timedelta(minutes=15)))
        for old in recent:
            if old.before.get('digest')==digest:
                if old.status=='preview':return {'id':old.id,'plan':plan,'parent':parent,'currency':p.currency}
                raise HTTPException(409,'相同创建请求已提交，请先查看创建结果或同步核对')
        a=AdsChange(id=str(uuid.uuid4()),profile_id=p.id,kind='create_'+body.mode,entity_id='',campaign_id=body.campaign_id or None,actor=actor['username'],status='preview',before={'_name':body.campaign.get('name') or body.name,'plan':plan,'parent':parent,'digest':digest,'steps':[]},changes={'创建类型':{'campaign':'复制广告活动' if body.copy_source else '广告活动及首个广告组','adgroup':'广告组','ad':'广告商品'}[body.mode],'广告组':body.name,'商品数量':len(body.products)+sum(len(g.products) for g in body.extra_groups),'投放类型':body.targeting,'完成后状态':body.state});db.add(a)
    return {'id':a.id,'plan':plan,'parent':parent,'currency':p.currency}

class AddProducts(Strict):
    request_id: uuid.UUID
    profile_id: str
    campaign_id: str = Field(min_length=1)
    adgroup_id: str = Field(min_length=1)
    products: list[Product] = Field(min_length=1, max_length=100)

@router.post('/create/ad-submit')
def submit_products(body:AddProducts,tasks:BackgroundTasks,actor=Depends(require_admin)):
    bulk_permission(actor,'ad','operate')
    plan=Creation(profile_id=body.profile_id,mode='ad',campaign_id=body.campaign_id,adgroup_id=body.adgroup_id,products=body.products).model_dump(exclude={'copy_source','extra_groups','paused'})
    for product in plan['products']:
        product['sku']=product['sku'].strip();product['asin']=product['asin'].strip().upper()
        if not product['sku'] or (product['asin'] and not re.fullmatch('[A-Z0-9]{10}',product['asin'])):raise HTTPException(422,'商品SKU或ASIN无效')
    skus={p['sku'] for p in plan['products']}
    if len(skus)!=len(plan['products']):raise HTTPException(422,'不能重复添加同一个SKU')
    identifier=str(body.request_id)
    with Session.begin() as db:
        p=profile_checked(db,body.profile_id)
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':'ads-create-request:'+identifier})
        old=db.get(AdsChange,identifier)
        if old:
            if old.actor!=actor['username'] or old.kind!='create_ad' or old.before.get('plan')!=plan:raise HTTPException(409,'提交编号已使用，请查看原任务')
            return status_result(old)
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':'ads-create-group:'+body.profile_id+':'+body.adgroup_id})
        parent=db.get(AdsEntity,(p.id,'adgroup',body.adgroup_id));campaign=db.get(AdsEntity,(p.id,'campaign',body.campaign_id))
        if not parent or parent.state=='ARCHIVED' or parent.campaign_id!=body.campaign_id or not campaign or campaign.state=='ARCHIVED':raise HTTPException(409,'请选择此账户下有效的广告活动和广告组')
        valid={r['sku']:r for r in product_rows(db,p)}
        existing={e.data.get('sku') for e in db.scalars(select(AdsEntity).where(AdsEntity.profile_id==p.id,AdsEntity.kind=='ad',AdsEntity.adgroup_id==body.adgroup_id,AdsEntity.state!='ARCHIVED'))}
        for product in plan['products']:
            if product['sku'] not in valid or (product['asin'] and product['asin']!=valid[product['sku']].get('asin')):raise HTTPException(422,'请选择当前店铺站点的商品')
            if product['sku'] in existing:raise HTTPException(409,'该广告组已包含商品 '+product['sku'])
        for pending in db.scalars(select(AdsChange).where(AdsChange.profile_id==p.id,AdsChange.kind=='create_ad',AdsChange.status.in_(['sending','unknown']))):
            previous=pending.before.get('plan',{})
            if previous.get('adgroup_id')==body.adgroup_id and skus.intersection(r['sku'] for r in previous.get('products',[])):raise HTTPException(409,'所选商品已有处理中或结果待核对的添加任务，请勿重复提交')
        a=AdsChange(id=identifier,profile_id=p.id,kind='create_ad',entity_id='',campaign_id=body.campaign_id,adgroup_id=body.adgroup_id,actor=actor['username'],status='sending',before={'_name':'添加广告商品','plan':plan,'steps':[],'direct':True},changes={'创建类型':'广告商品','商品数量':len(plan['products'])})
        db.add(a)
    tasks.add_task(run_creation,identifier)
    return status_result(a)

class Confirm(Strict):
    id:str

def status_result(a):
    result={'id':a.id,'created_at':a.created_at,'status':a.status,'message':a.error or ('创建成功' if a.status=='succeeded' else '正在创建，请稍候'),'campaign_id':a.campaign_id,'adgroup_id':a.adgroup_id,'steps':a.before.get('steps',[]),'current':a.before.get('current')}
    if a.before.get('direct'):
        completed={s['label'] for s in a.before.get('steps',[]) if s['kind']=='ad'}
        result['items']=[]
        for product in a.before['plan']['products']:
            label='添加商品 '+product['sku'];done=label in completed
            state='succeeded' if done else ('queued' if a.status=='sending' else 'unknown' if a.status=='unknown' and label==a.before.get('current') else 'failed')
            result['items'].append({'text':product['sku'],'asin':product['asin'],'status':state,'message':'' if done or a.status=='sending' else a.error if label==a.before.get('current') else '未执行；请核对任务结果后再添加'})
    return result
@router.get('/create/status/{identifier}')
def creation_status(identifier:str,actor=Depends(require_admin)):
    with Session() as db:
        a=db.get(AdsChange,identifier)
        if not a or a.actor!=actor['username'] or not a.kind.startswith('create_'):raise HTTPException(404,'创建记录不存在')
        profile_checked(db,a.profile_id)
        if a.kind=='create_ad':bulk_permission(actor,'ad','view')
        return status_result(a)

@router.post('/create/confirm')
def confirm_creation(body:Confirm,tasks:BackgroundTasks,actor=Depends(require_admin)):
    with Session.begin() as db:
        a=db.scalar(select(AdsChange).where(AdsChange.id==body.id).with_for_update())
        if not a or a.actor!=actor['username'] or a.kind not in ['create_campaign','create_adgroup','create_ad']:raise HTTPException(404,'创建预览不存在')
        profile_checked(db,a.profile_id)
        if a.status!='preview' or now()-a.created_at>timedelta(minutes=15):raise HTTPException(409,'预览已处理或过期，请查看操作日志')
        a.status='sending';a.updated_at=now()
    tasks.add_task(run_creation,a.id)
    return status_result(a)

def run_creation(identifier):
    c=None;status='unknown';error=None
    with Session.begin() as db:
        a=db.scalar(select(AdsChange).where(AdsChange.id==identifier).with_for_update())
        if not a or a.status!='sending' or a.before.get('started'):return
        a.before={**a.before,'started':True}
        plan=copy.deepcopy(a.before['plan']);pid=a.profile_id
    cid=plan['campaign_id'];gid=None
    def checkpoint(label,kind,payload,create=True):
        # Record intent before each write, then the returned identity before the next write.
        with Session.begin() as db:
            log=db.get(AdsChange,identifier);log.before={**log.before,'current':label};log.updated_at=now()
        result=c.update_one(kind,payload,create)
        field=IDS[kind];nested={'campaign':'campaign','adgroup':'adGroup','ad':'productAd','keyword':'keyword','target':'targetingClause','negative_keyword':'negativeKeyword','negative_target':'negativeTargetingClause'}[kind]
        eid=str(result.get(field) or (result.get(nested) or {}).get(field) or (payload.get(field) if not create else '') or '')
        if not eid:raise AdsUnknown('已收到成功响应但没有对象编号，请同步核对；不会重复创建')
        row={**payload,**(result.get(nested) or {}),field:eid}
        with Session.begin() as db:
            old=db.get(AdsEntity,(pid,kind,eid))
            if old:row={**old.data,**row}
            db.merge(AdsEntity(profile_id=pid,kind=kind,entity_id=eid,campaign_id=str(row.get('campaignId') or cid or '') or None,adgroup_id=str(row.get('adGroupId') or gid or '') or None,name=row.get('name') or row.get('sku') or row.get('keywordText') or eid,state=row.get('state','PAUSED'),data=row,synced_at=now()))
            log=db.get(AdsChange,identifier);log.before={**log.before,'steps':log.before.get('steps',[])+[{'label':label,'kind':kind,'id':eid}],'current':None};log.updated_at=now()
            if kind=='campaign' and create:log.campaign_id=eid;log.entity_id=eid
            if kind=='adgroup' and create:log.adgroup_id=eid;log.entity_id=log.entity_id or eid
        return eid
    try:
        c=Client(pid)
        if plan['mode']=='ad':
            gid=plan['adgroup_id'];parent=remote_one(c,'adgroup',gid)
            if not parent or parent.get('state')=='ARCHIVED' or str(parent.get('campaignId'))!=cid:raise AdsError('广告组已变化，请同步后核对')
            campaign=remote_one(c,'campaign',cid)
            if not campaign or campaign.get('state')=='ARCHIVED':raise AdsError('所属广告活动已归档或不存在')
            existing=c.list('ad',{'adGroupIdFilter':{'include':[gid]}})
            if any(e.get('sku') in {r['sku'] for r in plan['products']} and e.get('state')!='ARCHIVED' for e in existing):raise AdsError('广告组中已存在所选商品，请同步后核对')
            for product in plan['products']:checkpoint('添加商品 '+product['sku'],'ad',{'campaignId':cid,'adGroupId':gid,'sku':product['sku'],**({'asin':product['asin']} if product.get('asin') else {}),'state':plan['state']})
            status='succeeded'
            return
        if plan['mode']=='adgroup':
            parent=remote_one(c,'campaign',cid)
            old=a.before['parent']
            if not parent or any(parent.get(k)!=old.get(k) for k in ['state','targetingType','endDate','siteRestrictions']):raise AdsError('所属活动状态或设置已变化，请同步后重新预览')
        else:
            d=plan['campaign']
            with Session() as db:zone=profile_checked(db,pid).timezone
            if d['startDate']<datetime.now(ZoneInfo(zone)).date().isoformat():raise AdsError('预览后日期已变化，请重新预览开始日期')
            payload=campaign_payload({'campaignId':'new'}, {k:v for k,v in d.items() if k not in ['site','startDate','note']})
            payload.pop('campaignId');payload={k:v for k,v in payload.items() if v is not None};payload.update(state='PAUSED',startDate=d['startDate'],targetingType=plan['targeting'])
            if d.get('site')=='AMAZON_BUSINESS':payload['siteRestrictions']=['AMAZON_BUSINESS']
            cid=checkpoint('创建广告活动（配置期间暂停）','campaign',payload)
            with Session.begin() as db:save_note(db,pid,cid,d.get('note',''))
        campaign_plan=plan
        for group in [campaign_plan,*campaign_plan.get('extra_groups',[])]:
            plan={**group,'targeting':campaign_plan['targeting']}
            gid=None
            gid=checkpoint('创建广告组（配置期间暂停）','adgroup',{'campaignId':cid,'name':plan['name'],'defaultBid':plan['default_bid'],'state':'PAUSED'})
            base={'campaignId':cid,'adGroupId':gid,'state':'ENABLED'}
            if plan['targeting']=='AUTO':
                targets=c.list('target',{'adGroupIdFilter':{'include':[gid]}})
                for t in plan['auto_targets']:
                    matches=[r for r in targets if str(r.get('adGroupId'))==gid and r.get('expression')==[{'type':t['type']}]]
                    if len(matches)!=1:raise AdsError('亚马逊尚未返回完整自动定向；已创建对象保留暂停，请同步后补全，勿重复创建')
                    r=matches[0]
                    with Session.begin() as db:db.merge(AdsEntity(profile_id=pid,kind='target',entity_id=str(r['targetId']),campaign_id=cid,adgroup_id=gid,name=t['type'],state=r['state'],data=r,synced_at=now()))
                    checkpoint('设置自动定向 '+t['type'],'target',{'targetId':str(r['targetId']),'state':'ENABLED' if t['enabled'] else 'PAUSED','bid':t['bid'] or plan['default_bid']},False)
            for k in plan['keywords']:checkpoint('创建关键词 '+k['text'],'keyword',{**base,'keywordText':k['text'],'matchType':k['match'],'bid':k['bid'] or plan['default_bid']})
            for t in plan['targets']:checkpoint('创建商品投放 '+t['asin'],'target',{**base,'expressionType':'MANUAL','expression':[{'type':'ASIN_SAME_AS','value':t['asin']}],'bid':t['bid'] or plan['default_bid']})
            for k in plan['negative_keywords']:checkpoint('创建否定关键词 '+k['text'],'negative_keyword',{**base,'keywordText':k['text'],'matchType':k['match']})
            for asin in plan['negative_asins']:checkpoint('创建否定商品 '+asin,'negative_target',{**base,'expression':[{'type':'ASIN_SAME_AS','value':asin}]})
            for p in plan['products']:
                identity={key:p[key] for key in ('sku','asin') if p.get(key)}
                checkpoint('添加商品 '+(p['sku'] or p['asin']),'ad',{**base,**identity})
            if (campaign_plan['state']=='ENABLED' or campaign_plan.get('copy_source')) and not plan.get('paused'):
                checkpoint('开启广告组','adgroup',{'adGroupId':gid,'state':'ENABLED'},False)
        gid=None
        if campaign_plan['state']=='ENABLED' and campaign_plan['mode']=='campaign':
            checkpoint('开启广告活动','campaign',{'campaignId':cid,'state':'ENABLED'},False)
        status='succeeded'
    except AdsUnknown as e:error=str(e)
    except (AdsError,HTTPException) as e:status='failed';error=str(e.detail if isinstance(e,HTTPException) else e)
    except Exception:error='提交中断，结果待核对。请同步广告数据并查看已完成步骤，不要重复创建。'
    finally:
        if c:c.close()
        with Session.begin() as db:
            log=db.get(AdsChange,identifier);log.status=status;log.error=error;log.updated_at=now()

class SuggestedKeyword(Strict):
    text:str=Field(min_length=1,max_length=250)
    match:Literal['EXACT','PHRASE','BROAD']

class Suggested(Strict):
    profile_id:str
    asins:list[str]=Field(min_length=1,max_length=50)
    strategy:Literal['LEGACY_FOR_SALES','AUTO_FOR_SALES','MANUAL']='LEGACY_FOR_SALES'
    keywords:list[SuggestedKeyword]=Field(default_factory=list,max_length=100)
@router.post('/create/suggestions')
def suggestions(body:Suggested):
    for item in body.keywords:validate_keyword(item.text)
    with Session() as db:profile_checked(db,body.profile_id)
    if any(not re.fullmatch('[A-Z0-9]{10}',x) for x in body.asins):raise HTTPException(422,'ASIN无效')
    c=Client(body.profile_id)
    try:
        keywords={}
        for k in body.keywords:
            value=' '.join(k.text.split())
            validate_keyword(value)
            keywords.setdefault((value.casefold(),k.match),{'text':value,'match':k.match})
        expressions=[{'type':'KEYWORD_'+k['match']+'_MATCH','value':k['text']} for k in keywords.values()] if keywords else [{'type':x} for x in AUTO.values()]
        raw=c.request('POST','/sp/targets/bid/recommendations',{'recommendationType':'BIDS_FOR_NEW_AD_GROUP','asins':list(dict.fromkeys(body.asins)),'bidding':{'strategy':body.strategy},'targetingExpressions':expressions},'application/vnd.spthemebasedbidrecommendation.v3+json')
        parsed=parse_recommendations(raw)
        if keywords:
            normalized={expression_key({**json.loads(key),'value':' '.join(json.loads(key).get('value','').split()).casefold()}):v for key,v in parsed.items()}
            return {'keywords':[{**k,'suggestion':normalized.get(expression_key({'type':'KEYWORD_'+k['match']+'_MATCH','value':k['text'].casefold()}))} for k in keywords.values()]}
        return {k:parsed.get(expression_key({'type':v})) for k,v in AUTO.items()}
    except AdsError as e:raise HTTPException(502,str(e)) from None
    finally:c.close()
