"""Seller-template presentation. Validation always uses the original Amazon schema."""
import copy,re
from datetime import datetime
from jsonschema import Draft201909Validator,FormatChecker

# jsonschema's optional RFC3339 dependency is not installed on every ERP host.
# Explicitly register date-time so oneOf(date, date-time) never silently accepts both.
FORMAT_CHECKER=FormatChecker()
@FORMAT_CHECKER.checks('date-time',raises=(ValueError,TypeError))
def valid_datetime(value):
    if not isinstance(value,str):return True
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})',value):return False
    return datetime.fromisoformat(value.upper().replace('Z','+00:00')).tzinfo is not None

SECTIONS=[('identity','产品识别'),('description','描述'),('details','产品详情'),('variations','变种'),('offers','报价'),('compliance','安全与合规')]
GROUPS={'product_identity':'identity','product_details':'details','images':'description','offer':'offers','shipping':'offers','variations':'variations','safety_and_compliance':'compliance'}
TEXT={'bullet_point','product_description','generic_keyword'}

def merge(a,b):
    a=copy.deepcopy(a)
    for k,v in b.items():
        if k in ('properties','patternProperties'):
            a[k]={**a.get(k,{})}
            for key,value in v.items():a[k][key]=merge(a[k].get(key,{}),value)
        elif k=='items' and isinstance(v,dict) and isinstance(a.get(k,{}),dict):a[k]=merge(a.get(k,{}),v)
        elif k=='required':a[k]=list(dict.fromkeys(a.get(k,[])+v))
        elif k in ('allOf','anyOf','oneOf'):a[k]=a.get(k,[])+copy.deepcopy(v)
        else:a[k]=copy.deepcopy(v)
    return a

def deref(node,root,seen=()):
    if isinstance(node,bool):return {} if node else {'readOnly':True,'description':'此属性在当前模板中不适用'}
    node=copy.deepcopy(node)
    ref=node.pop('$ref',None)
    if ref:
        if not ref.startswith('#/') or ref in seen:raise ValueError('模板引用无法展开')
        target=root
        for part in ref[2:].split('/'):target=target[part.replace('~1','/').replace('~0','~')]
        node=merge(deref(target,root,(*seen,ref)),node)
    return node

def matches(schema,value,root):
    # Keep root definitions available for conditions containing local refs.
    return Draft201909Validator(root,format_checker=FORMAT_CHECKER).evolve(schema=schema).is_valid(value)

def effective(node,value,root,depth=0,condition_depth=0):
    if depth>30 or condition_depth>512:raise ValueError('模板嵌套层级超过编辑器限制')
    n=deref(node,root)
    for branch in n.pop('allOf',[]):n=merge(n,effective(branch,value,root,depth,condition_depth+1))
    condition=n.pop('if',None);yes=n.pop('then',{});no=n.pop('else',{})
    if condition is not None:n=merge(n,effective(yes if matches(condition,value,root) else no,value,root,depth,condition_depth+1))
    for key,branch in n.pop('dependentSchemas',{}).items():
        if isinstance(value,dict) and key in value:n=merge(n,effective(branch,value,root,depth,condition_depth+1))
    for key,required in n.get('dependentRequired',{}).items():
        if isinstance(value,dict) and key in value:n=merge(n,{'required':required})
    # Alternative structures stay selectable; suggested enum + free text stays a combobox.
    alternatives=n.get('oneOf') or n.get('anyOf') or []
    if alternatives and (n.get('oneOf') or any(b.get('properties') or b.get('type') in ('object','array') for b in alternatives) or len({b.get('type',n.get('type')) for b in alternatives})>1):
        base={k:v for k,v in n.items() if k not in ('oneOf','anyOf')}
        variants=[effective(merge(base,b),value,root,depth,condition_depth+1) for b in alternatives]
        valid=[i for i,b in enumerate(alternatives) if matches(b,value,root)]
        def affinity(branch):
            if isinstance(value,dict):return len(set(value)&set(branch.get('properties',{})))+len(set(value)&set(branch.get('required',[])))
            kind=branch.get('type',n.get('type'))
            return int((kind=='string' and isinstance(value,str)) or (kind=='boolean' and type(value) is bool) or (kind in ('number','integer') and type(value) in (int,float)))
        chosen=valid[0] if valid else max(range(len(variants)),key=lambda i:affinity(variants[i]))
        n=merge(base,variants[chosen]);n['variants']=variants;n['variantIndex']=chosen
    if n.get('const') is not None:n['enum']=[n['const']]
    if 'properties' in n:
        n.setdefault('type','object')
        n['properties']={k:effective(v,value.get(k) if isinstance(value,dict) else None,root,depth+1) for k,v in n['properties'].items()}
    if isinstance(n.get('items'),dict):
        n.setdefault('type','array');item=n['items']
        n['items']=effective(item,None,root,depth+1)
        n['itemSchemas']=[effective(item,v,root,depth+1) for v in value] if isinstance(value,list) else []
    if isinstance(n.get('type'),list):n['nullable']='null' in n['type'];n['type']=next((v for v in n['type'] if v!='null'),'string')
    return n

def section(key,groups):
    if key in ('item_name','title_differentiation'):return 'identity'
    if key=='manufacturer' or key in ('item_dimensions','item_length_width_height','item_length_width','item_width_height','item_display_dimensions','item_weight'):return 'details'
    if key in TEXT or 'image_locator' in key:return 'description'
    for group,info in (groups or {}).items():
        if key in info.get('propertyNames',[]):return GROUPS.get(group,'details')
    if key in ('parentage_level','child_parent_sku_relationship','variation_theme'):return 'variations'
    if key in ('purchasable_offer','fulfillment_availability','merchant_shipping_group','list_price','condition_type'):return 'offers'
    if key in ('brand','externally_assigned_product_identifier','supplier_declared_has_product_identifier_exemption','recommended_browse_nodes'):return 'identity'
    if any(s in key for s in ('battery','batteries','gpsr','compliance','hazmat','safety','country_of_origin','dsa_','dangerous')):return 'compliance'
    return 'details'
