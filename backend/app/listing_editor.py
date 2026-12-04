"""All template attributes, scoped edits and original-schema validation."""
import copy,html,re,math
from jsonschema import Draft201909Validator,validators,ValidationError,FormatChecker
from .settings import MARKETS
from .listing_presentation import chinese_schema
from .listing_amazon import ATTRIBUTE_LANGUAGES
from .listing_schema import effective,section,SECTIONS,FORMAT_CHECKER
FIELDS={
'item_name':'标题','title_differentiation':'亮点','bullet_point':'五点','product_description':'长描述','generic_keyword':'关键词','color':'颜色','material':'材质','model_number':'型号','model_name':'型号名称','item_dimensions':'产品长宽高','item_length_width_height':'产品长宽高','item_length_width':'产品长宽（品类尺寸）','item_width_height':'产品宽高（品类尺寸）','item_display_dimensions':'产品展示尺寸','item_weight':'产品重量（不含包装）','item_package_dimensions':'运输包装长宽高','item_package_weight':'运输包装重量','unit_count':'单位计数及类型','included_components':'包装组成','country_of_origin':'产地','batteries_required':'是否需要电池','supplier_declared_dg_hz_regulation':'危险商品规管','gpsr_safety_attestation':'GPSR 安全认证','dsa_responsible_party_address':'负责人的电子邮件或电子地址','gpsr_manufacturer_reference':'GPSR 制造商参考'}
FIELDS.update({'purchasable_offer':'售价与促销计划','fulfillment_availability':'配送方式与自配送数量','list_price':'建议零售价','condition_type':'商品状况','merchant_shipping_group':'配送模板','parentage_level':'父子级别','variation_theme':'变体主题','child_parent_sku_relationship':'父 SKU 关联','main_product_image_locator':'主图','other_product_image_locator_1':'附图 1'})
FIELDS.update({'unspsc_code':'UNSPSC 分类代码','national_stock_number':'国家库存编号（NSN）','package_level':'包装级别','externally_assigned_product_identifier':'外部产品 ID','merchant_suggested_asin':'商家建议的 ASIN','manufacturer_minimum_age':'制造商建议最低年龄（月）','has_less_than_30_percent_state_of_charge':'运输时电池电量低于 30%','item_package_quantity':'内包装数量'})
HELP={
 'unspsc_code':'用于采购和商品服务分类的 UNSPSC 代码，不是 ASIN、EAN、GTIN 或 UPC。普通零售商品不必为了补齐表单而填写。',
 'national_stock_number':'NSN 是用于政府及国防供应体系的国家库存编号。只有商品确有该编号时填写，不是亚马逊 SKU 或 ASIN。',
 'package_level':'表示包装层级：Unit 为销售单元，Case 为整箱，Pallet 为托盘。不是套装内的件数，也不是包装尺寸。',
}
UNCOMMON={'unspsc_code','national_stock_number','package_level','package_contains_sku','merchant_suggested_asin'}
RECOMMENDED=set(FIELDS)|{'brand','recommended_browse_nodes','supplier_declared_has_product_identifier_exemption','manufacturer','model_name','model_number','is_customizable','is_customized','size','style','number_of_items','subject_character','occasion_type','occasion','item_shape','theme','pattern','item_package_quantity','number_of_boxes','merchant_release_date','warranty_description','eu_toys_safety_directive_language','eu_toys_safety_directive_age_warning','eu_toys_safety_directive_warning','is_this_product_subject_to_buyer_age_restrictions','compliance_media','epr_product_packaging'}
COMPLIANCE={'country_of_origin','batteries_required','supplier_declared_dg_hz_regulation','gpsr_safety_attestation','dsa_responsible_party_address','gpsr_manufacturer_reference'}
DIMENSION_FIELDS={'item_dimensions','item_length_width_height','item_length_width','item_width_height','item_display_dimensions'}
METADATA={'marketplace_id','language_tag'}
class EditError(Exception):pass
class EditConflict(EditError):pass

def resolve(node,root):
    n=copy.deepcopy(node)
    if '$ref' in n:
        ref=n.pop('$ref')
        if not ref.startswith('#/'):raise EditError('模板包含不支持的外部引用，请先同步模板。')
        target=root
        for part in ref[2:].split('/'):target=target[part.replace('~1','/').replace('~0','~')]
        n={**resolve(target,root),**n}
    return n

def expand(node,root,depth=0):
    if depth>12:raise EditError('模板结构过深，暂不支持编辑。')
    n=resolve(node,root)
    if 'properties' in n:n['properties']={k:expand(v,root,depth+1) for k,v in n['properties'].items()}
    if 'items' in n and isinstance(n['items'],dict):n['items']=expand(n['items'],root,depth+1)
    for key in ('anyOf','oneOf','allOf'):
        if key in n:n[key]=[expand(v,root,depth+1) for v in n[key]]
    return n

def has_input(n):
    if n.get('hidden') or n.get('readOnly') or n.get('editable') is False:return False
    if n.get('type')=='array':return has_input(n.get('items',{}))
    if n.get('type')=='object':return any(k not in METADATA and has_input(v) for k,v in n.get('properties',{}).items())
    return n.get('type') in ('string','number','integer','boolean') or any(has_input(v) for v in n.get('variants',[]))

def supported(n):
    if n.get('readOnly') or n.get('editable') is False or n.get('hidden'):return False
    return has_input(n)

def blank(n,market):
    kind=n.get('type')
    if kind=='object':
        result={}
        for k,v in n.get('properties',{}).items():
            if k=='marketplace_id':result[k]=MARKETS[market]
            elif k=='language_tag':result[k]=ATTRIBUTE_LANGUAGES[market]
            elif not v.get('hidden') and k in n.get('required',[]):result[k]=blank(v,market)
        return result
    if kind=='array':return [blank(n.get('items',{}),market)]
    return '' if kind=='string' else None

def scope(entry,market):
    return isinstance(entry,dict) and entry.get('marketplace_id',MARKETS[market])==MARKETS[market] and entry.get('language_tag',ATTRIBUTE_LANGUAGES[market])==ATTRIBUTE_LANGUAGES[market]

def combined_attributes(row,changes):
    result=copy.deepcopy(row.attributes)
    for k,v in changes.items():
        remaining=[x for x in result.get(k,[]) if not scope(x,row.marketplace)]+v
        if remaining:result[k]=remaining
        else:result.pop(k,None)
    return result

def editor_fields(row,template,changes=None):
    root=template.schema_data if template else {};out=[]
    current=combined_attributes(row,changes or {})
    active=effective(root,current,root) if root else {}
    properties=active.get('properties',{})
    for key in dict.fromkeys([*properties,*row.attributes,*(changes or {})]):
        raw=copy.deepcopy(row.attributes.get(key,[]));prop=properties.get(key)
        n=chinese_schema(prop,key) if prop is not None else None
        if n and isinstance(current.get(key),list):n['itemSchemas']=[n.get('itemSchemas',[])[i] for i,x in enumerate(current[key]) if scope(x,row.marketplace) and i<len(n.get('itemSchemas',[]))]
        editable=bool(n and supported(n) and not row.template_error)
        if key=='fulfillment_availability' and (any(x.get('fulfillment_channel_code') not in (None,'DEFAULT') for x in raw) or any(x.get('fulfillmentChannelCode') not in (None,'DEFAULT') for x in getattr(row,'listing_data',{}).get('fulfillmentAvailability',[]))):editable=False
        target=[x for x in raw if scope(x,row.marketplace)] if isinstance(raw,list) else []
        value=copy.deepcopy(target)
        if n:
            def metadata(node):
                for k,v in node.get('properties',{}).items():
                    if k=='marketplace_id':v['default']=MARKETS[row.marketplace]
                    if k=='language_tag':v['default']=ATTRIBUTE_LANGUAGES[row.marketplace]
                    metadata(v)
                for child in [node.get('items'),*node.get('itemSchemas',[]),*node.get('variants',[])]:
                    if isinstance(child,dict):metadata(child)
            metadata(n)
        catalog=(getattr(row,'catalog_data',None) or {}).get('attributes',{}).get(key,[])
        reference=[x for x in catalog if scope(x,row.marketplace)] if not target and isinstance(catalog,list) else []
        out.append({'recommended':key in active.get('required',[]) or key not in UNCOMMON and bool(key in RECOMMENDED or target or reference or 'product_image_locator' in key),'reference':reference,'key':key,'label':FIELDS.get(key) or (n or {}).get('title') or key,'section':section(key,template.groups if template else {}),'required':key in active.get('required',[]),'editable':editable,'reason':None if editable else ('模板未定义的现有属性，保留原值' if not n else '亚马逊库存只读' if key=='fulfillment_availability' else '当前模板将此属性设为只读或不适用'),'schema':n,'value':value,'raw':raw,'description':'\n'.join(x for x in [HELP.get(key),n.get('description','') if n else ''] if x)})
    ordered=[key for group in ('product_identity','product_details','images','variations','offer','shipping','safety_and_compliance') for key in (template.groups if template else {}).get(group,{}).get('propertyNames',[])]
    rank={key:i for i,key in enumerate(dict.fromkeys(ordered))}
    return sorted(out,key=lambda f:rank.get(f['key'],len(rank)))

def utf8(validator,maximum,instance,schema):
    if isinstance(instance,str) and len(instance.encode('utf-8'))>maximum:yield ValidationError(f'UTF-8 字节数超过 {maximum}')
def min_utf8(validator,minimum,instance,schema):
    if isinstance(instance,str) and len(instance.encode('utf-8'))<minimum:yield ValidationError(f'UTF-8 字节数少于 {minimum}')

def unique_limit(validator,limit,instance,schema,minimum=False):
    if not isinstance(instance,list):return
    selectors=schema.get('selectors',[])
    import json
    from collections import Counter
    counts=Counter(json.dumps({k:x[k] for k in selectors if k in x} if selectors and isinstance(x,dict) else x,sort_keys=True) for x in instance)
    # Amazon's official MaxUniqueItems implementation limits occurrences per selector combination.
    if minimum:
        if len(counts)<limit:yield ValidationError(f'至少需要 {limit} 组属性值')
    elif any(count>limit for count in counts.values()):yield ValidationError(f'相同站点、币种及买家类型的条目最多允许 {limit} 项，请合并重复条目')

Validator=validators.extend(Draft201909Validator,{'maxUtf8ByteLength':utf8,'minUtf8ByteLength':min_utf8,'maxUniqueItems':unique_limit,'minUniqueItems':lambda v,m,i,s:unique_limit(v,m,i,s,True)})

def protect(node,before,after,path=''):
    """Opaque/read-only values survive edits; hidden metadata cannot be changed."""
    if node.get('readOnly') or node.get('editable') is False or node.get('hidden'):
        if before!=after and not (before is None and node.get('hidden') and node.get('enum')==[after]):raise EditError(f'{path} 为只读字段。')
    if isinstance(after,dict):
        props=node.get('properties',{})
        for k,v in after.items():
            if k not in props and (not isinstance(before,dict) or before.get(k)!=v):raise EditError(f'{path}/{k} 不是本次支持的字段。')
            if k in props and k not in METADATA:protect(props[k],before.get(k) if isinstance(before,dict) else None,v,path+'/'+k)
        for k,v in (before.items() if isinstance(before,dict) else []):
            if k not in after and (k not in props or props[k].get('editable') is False or props[k].get('readOnly') or props[k].get('hidden')):raise EditError(f'{path}/{k} 不可删除。')
    elif isinstance(after,list):
        for i,v in enumerate(after):protect(node.get('itemSchemas',[])[i] if i<len(node.get('itemSchemas',[])) else node.get('items',{}),before[i] if isinstance(before,list) and i<len(before) else None,v,path+f'/{i}')
    elif isinstance(after,float) and not math.isfinite(after):raise EditError(f'{path} 必须为有限数值。')

def sanitize_metadata(n,value,market):
    if isinstance(value,dict):
        result={}
        for k,v in value.items():
            if k=='marketplace_id':
                if v!=MARKETS[market]:raise EditError('不能修改站点标识。')
            if k=='language_tag':
                if v!=ATTRIBUTE_LANGUAGES[market]:raise EditError('不能修改语言标识。')
            result[k]=sanitize_metadata(n.get('properties',{}).get(k,{}),v,market)
        for k in n.get('properties',{}):
            if k=='marketplace_id':result[k]=MARKETS[market]
            if k=='language_tag':result[k]=ATTRIBUTE_LANGUAGES[market]
        return result
    if isinstance(value,list):return [sanitize_metadata(n.get('itemSchemas',[])[i] if i<len(n.get('itemSchemas',[])) else n.get('items',{}),v,market) for i,v in enumerate(value)]
    return value

def compile_changes(row,template,changes):
    if not template or row.template_error:raise EditError('请先成功同步产品类型模板。')
    fields={f['key']:f for f in editor_fields(row,template,changes)};out={};diff=[];counts={};warnings=[]
    if not changes or len(changes)>500:raise EditError('没有可提交的修改，或字段数量超出范围。')
    for key,values in changes.items():
        f=fields.get(key)
        if not f or not f['editable']:raise EditError(f'{FIELDS.get(key,key)} 不在当前可提交范围。')
        if not isinstance(values,list):raise EditError(f'{f["label"]} 必须是属性列表。')
        n=f['schema'];new=sanitize_metadata(n,copy.deepcopy(values),row.marketplace)
        if key=='fulfillment_availability' and any(x.get('fulfillment_channel_code')!='DEFAULT' for x in new):raise EditError('只允许编辑卖家自配送数量，FBA 库存由亚马逊管理。')
        old=[x for x in row.attributes.get(key,[]) if scope(x,row.marketplace)]
        if key=='item_display_dimensions':
            # Optional axes left blank in a new entry are not submitted as null measurements.
            for i,entry in enumerate(new):
                prior=old[i] if i<len(old) else {}
                for axis in list(entry):
                    value=entry[axis]
                    if axis not in prior and axis not in METADATA and isinstance(value,dict) and all(v is None or v=='' for v in value.values()):entry.pop(axis)
                if not any(axis not in METADATA for axis in entry):raise EditError('产品展示尺寸请至少填写一个尺寸及单位。')
        protect(n,old,new,key)
        errors=list(Validator(template.schema_data,format_checker=FORMAT_CHECKER).evolve(schema=template.schema_data.get('properties',{}).get(key,n)).iter_errors(new)) if new else []
        if errors:
            e=errors[0];raise EditError(f'{f["label"]} / {"/".join(map(str,e.absolute_path))}：{e.message}')
        maximum=n.get('maxItems',1000)
        if len(new)>maximum:raise EditError(f'{f["label"]} 最多 {maximum} 条。')
        if key in ('item_name','title_differentiation','product_description','generic_keyword') and any(not str(x.get('value','')).strip() for x in new):raise EditError(f'{f["label"]} 不能为空。')
        if key in DIMENSION_FIELDS|{'item_weight','item_package_dimensions','item_package_weight','unit_count'}:
            def positive(v):
                if isinstance(v,dict):
                    for k,z in v.items():
                        if k=='value' and type(z) in (int,float) and z<=0:raise EditError(f'{f["label"]} 必须为正数。')
                        positive(z)
                if isinstance(v,list):
                    for z in v:positive(z)
            positive(new)
        if key=='gpsr_manufacturer_reference' and any(not str(x.get('gpsr_manufacturer_email_address','')).strip() for x in new):raise EditError('请填写制造商的电子邮件或电子地址。')
        if new==old:continue
        # Replace only the selected language/market instances; other instances are not sent.
        out[key]=new;diff.append({'key':key,'label':f['label'],'before':old,'after':new,'schema':n})
        texts=[x.get('value') for x in new if isinstance(x,dict) and isinstance(x.get('value'),str)]
        if texts:
            visible=[html.unescape(re.sub('<[^>]+>','',t)) if key=='product_description' else t for t in texts]
            counts[key]={'characters':[len(t) for t in visible],'utf8_bytes':[len(t.encode('utf-8')) for t in texts]}
            if key=='item_name' and not 70<=len(visible[0])<=75:warnings.append('标题个人目标为 70–75 字符；当前 '+str(len(visible[0]))+' 字符。')
            if key=='title_differentiation' and not 110<=len(visible[0])<=125:warnings.append('亮点个人目标为 110–125 字符；当前 '+str(len(visible[0]))+' 字符。')
            if key=='bullet_point' and any(len(t)<250 for t in visible):warnings.append('部分五点少于个人写作目标 250 字符。')
            if key=='product_description' and len(visible[0])<3000:warnings.append('长描述可见字符少于个人写作目标 3000 字符。')
    if not out:raise EditError('没有实际变化。')
    # Validate newly introduced cross-field requirements without blocking unrelated legacy defects.
    root=template.schema_data;baseline=row.attributes;combined=combined_attributes(row,out)
    validator=Validator(root,format_checker=FORMAT_CHECKER)
    old_errors={(tuple(e.absolute_schema_path),e.message) for e in validator.iter_errors(baseline)}
    added=[e for e in validator.iter_errors(combined) if (tuple(e.absolute_schema_path),e.message) not in old_errors]
    if added:
        message=added[0].message
        raise EditError('模板关联校验：'+message)
    return out,diff,counts,warnings

def local_check(row,template,changes):
    """Incomplete drafts are allowed. Report errors without issuing any Amazon request."""
    fields=editor_fields(row,template,changes)
    current=combined_attributes(row,changes)
    issues=[];seen=set()
    labels={f['key']:f['label'] for f in fields}
    if template:
        validation=Validator(template.schema_data,format_checker=FORMAT_CHECKER)
        old_errors={(tuple(e.absolute_schema_path),e.message) for e in validation.iter_errors(row.attributes)}
        for error in validation.iter_errors(current):
            path=list(error.absolute_path)
            if error.validator=='required':
                missing=re.match(r"'([^']+)' is a required property",error.message)
                if missing:path.append(missing.group(1))
            key=str(path[0]) if path else ''
            # Existing incomplete seller contributions are not new form errors.
            if key not in changes and (not changes or (tuple(error.absolute_schema_path),error.message) in old_errors):continue
            label=labels.get(key,key)
            message=error.message
            if error.validator=='required':message=f'请填写{labels.get(str(path[-1]),str(path[-1]))}'
            elif error.validator in ('oneOf','anyOf'):message=f'{label}的内容或格式不符合模板要求，请检查填写值'
            elif error.validator=='format':message=f'{label}的日期或时间格式不正确'
            elif error.validator=='type':message=f'{label}的数据类型不正确'
            elif error.validator=='enum':message=f'{label}请选择模板提供的选项'
            elif error.validator=='minLength':message=f'{label}至少填写 {error.validator_value} 个字符'
            elif error.validator=='maxLength':message=f'{label}最多填写 {error.validator_value} 个字符'
            unique=(key,message)
            if unique in seen:continue
            seen.add(unique);issues.append({'fields':[key] if key else [],'path':'/'.join(map(str,path)),'message':message})
    return {'fields':fields,'issues':issues[:200]}

def save_editor_draft(db,row,template,body):
    from .models import ListingDraft,now
    from .listing_audit import record
    draft=db.get(ListingDraft,row.id)
    if row.version!=body.expected_version:raise EditConflict('商品快照已更新，请读取最新信息后核对草稿。')
    if (draft.revision if draft else 0)!=body.expected_draft_revision:raise EditConflict('草稿已在另一页面修改，请重新打开商品核对。')
    fields={f['key']:f for f in editor_fields(row,template,body.changes)}
    for key,value in body.changes.items():
        if key not in fields or not fields[key]['editable']:raise EditError(f'{key} 当前不可编辑。')
    if not draft:
        draft=ListingDraft(listing_pk=row.id,product_type=row.product_type,base_attributes=copy.deepcopy(row.attributes),revision=0,changes={});db.add(draft)
    if draft.product_type!=row.product_type and body.changes:raise EditConflict('草稿所属产品类型已变化，请先清空旧草稿。')
    base=copy.deepcopy(draft.base_attributes)
    for key in body.changes:
        if key not in draft.changes or key in body.rebase_fields:base[key]=copy.deepcopy(row.attributes.get(key))
    draft.base_attributes=base;draft.changes=copy.deepcopy(body.changes);draft.product_type=row.product_type;draft.revision+=1;draft.saved_at=now()
    record(db,row.id,'draft_saved',{'fields':list(body.changes),'local_only':True});db.flush()
    return {'revision':draft.revision,'saved_at':draft.saved_at,'changes':draft.changes}
