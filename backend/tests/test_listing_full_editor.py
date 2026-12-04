"""Full editor regression: isolated database and mocked Amazon only."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from app import listing_editor as e,listing_submit as s
from app.listing_api import EditorPreview
from app.settings import MARKETS
from test_listing import seed,payload,read,client,HEAD
from test_listing_submit import rich,fixture_remote

def full_template():
    t=rich();root=t['schema'];p=root['properties'];text=deepcopy(p['item_name'])
    p['brand']['editable']=False
    p['batteries_included']={'type':'array','items':{'type':'object','required':['value'],'properties':{'value':{'type':'boolean'}}}}
    p['new_feature']=deepcopy(text);p['new_feature']['title']='模板新增属性'
    p['parentage_level']={'type':'array','items':{'type':'object','required':['value'],'properties':{'value':{'type':'string','enum':['parent','child']}}}}
    p['variation_theme']=deepcopy(text)
    schedule={'type':'array','items':{'type':'object','required':['value_with_tax'],'properties':{'value_with_tax':{'type':'number','minimum':0},'start_at':{'type':'string'},'end_at':{'type':'string'}}}}
    price={'type':'array','items':{'type':'object','required':['schedule'],'properties':{'schedule':schedule}}}
    p['purchasable_offer']={'type':'array','selectors':['marketplace_id','currency','audience'],'maxUniqueItems':2,'items':{'type':'object','required':['currency','audience','our_price'],'properties':{'marketplace_id':{'type':'string'},'currency':{'type':'string','enum':['EUR']},'audience':{'type':'string','enum':['ALL','B2B']},'our_price':price}}}
    p['main_product_image_locator']={'type':'array','items':{'type':'object','required':['media_location'],'properties':{'media_location':{'type':'string'}}}}
    p['choice']={'type':'array','items':{'oneOf':[{'title':'文字格式','type':'object','required':['text'],'properties':{'text':{'type':'string'}}},{'title':'数字格式','type':'object','required':['amount'],'properties':{'amount':{'type':'number'}}}]}}
    p['immutable_nested']={'type':'array','items':{'type':'object','properties':{'value':{'type':'string'},'id':{'type':'string','editable':False}}}}
    p['fulfillment_availability']={'type':'array','items':{'type':'object','properties':{'fulfillment_channel_code':{'type':'string'},'quantity':{'type':'integer','minimum':0}}}}
    root['allOf']=[{'if':{'required':['batteries_required'],'properties':{'batteries_required':{'contains':{'required':['value'],'properties':{'value':{'const':True}}}}}},'then':{'required':['batteries_included']}}]
    t['groups']={'product_identity':{'propertyNames':['brand']},'product_details':{'propertyNames':['color','new_feature','choice','immutable_nested']},'offer':{'propertyNames':['purchasable_offer','fulfillment_availability']},'images':{'propertyNames':['main_product_image_locator']},'variations':{'propertyNames':['parentage_level','variation_theme']},'safety_and_compliance':{'propertyNames':['batteries_required','batteries_included']}}
    return t

def test_all_template_attributes_six_sections_and_conditions():
    pk=seed(tpl=full_template());row,t=s.context(pk)
    fs={f['key']:f for f in e.editor_fields(row,t)}
    assert set(fs)==set(t.schema_data['properties'])
    assert {f['section'] for f in fs.values()}=={s[0] for s in e.SECTIONS}
    assert fs['new_feature']['editable'] and not fs['brand']['editable']
    assert not fs['batteries_included']['required']
    state=e.local_check(row,t,{'batteries_required':[{'value':True}]})
    assert next(f for f in state['fields'] if f['key']=='batteries_included')['required']
    assert any('batteries_included' in i['fields'] for i in state['issues'])
    with pytest.raises(e.EditError,match='batteries_included'):e.compile_changes(row,t,{'batteries_required':[{'value':True}]})
    result=e.compile_changes(row,t,{'batteries_required':[{'value':True}],'batteries_included':[{'value':False}]})
    assert result[0]['batteries_included'][0]['value'] is False

def test_alternative_nested_readonly_unknown_and_managed_inventory():
    data=payload();data['attributes']['immutable_nested']=[{'value':'a','id':'locked','unknown':'keep'}]
    pk=seed(data,full_template());row,t=s.context(pk)
    result=e.compile_changes(row,t,{'choice':[{'amount':0}],'immutable_nested':[{'value':'b','id':'locked','unknown':'keep'}]})
    assert result[0]['choice']==[{'amount':0}]
    fields=e.editor_fields(row,t,{'choice':[{'amount':0}]})
    n=next(f for f in fields if f['key']=='choice')['schema']['itemSchemas'][0]
    assert n['variantIndex']==1 and 'amount' in n['properties']
    for value in ([{'value':'b','id':'changed','unknown':'keep'}],[{'value':'b','id':'locked'}]):
        with pytest.raises(e.EditError):e.compile_changes(row,t,{'immutable_nested':value})
    with pytest.raises(e.EditError,match='FBA'):e.compile_changes(row,t,{'fulfillment_availability':[{'fulfillment_channel_code':'AMAZON_EU','quantity':3}]})

def test_delete_scoped_language_and_required_guard(monkeypatch):
    data=payload();data['attributes']['color'].append({'value':'English','language_tag':'en_GB','marketplace_id':MARKETS['DE']})
    t=full_template();t['schema']['properties']['color']['maxItems']=2
    pk,data,calls,_=fixture_remote(monkeypatch,data,t)
    p=s.prepare(pk,EditorPreview(expected_version=read(pk)['version'],changes={'color':[]}))
    assert p['can_submit'] and calls[0][0][0]['op']=='replace' and calls[0][0][0]['value']==[data['attributes']['color'][1]]
    t['schema']['required']=['item_name'];seed(data,t)
    with pytest.raises(e.EditError):s.prepare(pk,EditorPreview(expected_version=read(pk)['version'],changes={'item_name':[]}))

def test_full_delete_selector_patch(monkeypatch):
    t=full_template();t['schema']['properties']['color']['selectors']=['marketplace_id','language_tag']
    pk,data,calls,_=fixture_remote(monkeypatch,tpl=t)
    p=s.prepare(pk,EditorPreview(expected_version=read(pk)['version'],changes={'color':[]}))
    assert p['can_submit'] and calls[0][0][0]['op']=='delete'
    assert calls[0][0][0]['value']==[{'marketplace_id':MARKETS['DE'],'language_tag':'de_DE'}]
    r=s.submit(pk,p['preview_id']);assert r['status']=='accepted'
    data['attributes'].pop('color');assert s.verify(pk,r['id'])['status']=='verified'

def test_draft_persists_incomplete_nested_values_and_revision(monkeypatch):
    pk=seed(tpl=full_template());amazon=MagicMock(side_effect=AssertionError('No Amazon traffic allowed'));monkeypatch.setattr(s.listing_amazon,'listing',amazon)
    body={'expected_version':read(pk)['version'],'expected_draft_revision':0,'changes':{'purchasable_offer':[{'currency':'EUR','audience':'ALL','our_price':[]}]}}
    url=f'/api/listings/{pk}/editor/draft'
    first=client.post(url,json=body,headers=HEAD);assert first.status_code==200,first.text
    assert read(pk)['draft']['changes']==body['changes']
    assert client.post(url,json=body,headers=HEAD).status_code==409
    check=client.post(f'/api/listings/{pk}/editor/resolve',json={'changes':{'batteries_required':[{'value':True}]}},headers=HEAD)
    assert check.status_code==200 and check.json()['issues']
    body['expected_draft_revision']=first.json()['revision'];body['changes']={}
    assert client.post(url,json=body,headers=HEAD).status_code==200
    assert not read(pk)['draft']['changes'];amazon.assert_not_called()

def test_template_change_blocks_confirmation(monkeypatch):
    pk,data,calls,_=fixture_remote(monkeypatch,tpl=full_template())
    p=s.prepare(pk,EditorPreview(expected_version=read(pk)['version'],changes={'new_feature':[{'value':'New'}]}))
    t=full_template();t['schema']['properties']['new_feature']['editable']=False;seed(data,t)
    with pytest.raises(e.EditConflict,match='模板'):s.submit(pk,p['preview_id'])
    assert len(calls)==1

def test_write_browser_fixture():
    pk=seed(tpl=full_template());d=read(pk)
    row,t=s.context(pk)
    output={'detail':d,'conditional':e.local_check(row,t,{'batteries_required':[{'value':True}]})}
    Path('../docs/listing-full-editor-fixture.json').write_text(json.dumps(output,ensure_ascii=False,default=str))

def test_long_conditional_chain_is_not_form_nesting():
    from app.listing_schema import effective
    chain={'required':['final_field']}
    for i in range(80):chain={'if':{'required':[f'condition_{i}']},'then':{},'else':chain}
    root={'type':'object','properties':{'final_field':{'type':'string'}},'allOf':[chain]}
    assert 'final_field' in effective(root,{},root)['required']

def test_accepted_submission_clears_matching_unsanitized_draft(monkeypatch):
    pk,data,calls,_=fixture_remote(monkeypatch,tpl=full_template())
    changes={'new_feature':[{'value':'New'}]};version=read(pk)['version']
    response=client.post(f'/api/listings/{pk}/editor/draft',json={'expected_version':version,'expected_draft_revision':0,'changes':changes},headers=HEAD)
    assert response.status_code==200
    p=s.prepare(pk,EditorPreview(expected_version=version,changes=changes));assert s.submit(pk,p['preview_id'])['status']=='accepted'
    assert read(pk)['draft']['changes']=={}

def test_managed_inventory_readonly_even_without_attribute():
    data=payload();data['fulfillmentAvailability']=[{'fulfillmentChannelCode':'AMAZON_EU','quantity':100}]
    pk=seed(data,full_template());f=next(f for f in read(pk)['edit_fields'] if f['key']=='fulfillment_availability')
    assert not f['editable']

def test_template_transport_allows_validated_fields_but_not_arbitrary_paths(monkeypatch):
    from app import listing_write as w
    transport=MagicMock();transport.patch.return_value.ok=True;transport.patch.return_value.json.return_value={'sku':'SKU','status':'ACCEPTED','issues':[]}
    monkeypatch.setattr(w,'token',lambda *a:'mock-token');monkeypatch.setattr(w,'STORES',{'TEST':{'seller_id':'MOCK','proxy_url':''}})
    monkeypatch.setattr(w,'build_request_proxies',lambda *a:{});monkeypatch.setattr(w.requests,'Session',lambda:transport)
    monkeypatch.setattr(w,'redis',MagicMock(eval=lambda *a:0))
    patches=[{'op':'replace','path':'/attributes/new_feature','value':[{'value':'new'}]},{'op':'delete','path':'/attributes/color','value':[{'marketplace_id':MARKETS['DE']}]}]
    assert w.patch_listing('TEST','DE','SKU','TYPE',patches,validated_attributes={'new_feature','color'})['status']=='ACCEPTED'
    with pytest.raises(w.PatchRejected):w.patch_listing('TEST','DE','SKU','TYPE',patches,validated_attributes={'color'})
    with pytest.raises(w.PatchRejected):w.patch_listing('TEST','DE','SKU','TYPE',[{'op':'replace','path':'/attributes/color/0/value','value':[{'value':'bad'}]}],validated_attributes={'color'})
    assert transport.patch.call_count==1

def test_incomplete_alternative_retains_selected_structure():
    pk=seed(tpl=full_template());row,t=s.context(pk)
    fields=e.editor_fields(row,t,{'choice':[{'amount':None}]})
    n=next(f for f in fields if f['key']=='choice')['schema']['itemSchemas'][0]
    assert n['variantIndex']==1 and 'amount' in n['properties']


def test_conditional_item_fragments_keep_full_object_and_price_controls():
    from app.listing_schema import effective
    schema={'type':'object','properties':{
        'relation':{'type':'array','items':{'type':'object','properties':{'parent_sku':{'type':'string'},'type':{'type':'string','enum':['variation']}}}},
        'offer':{'type':'array','items':{'type':'object','properties':{'currency':{'type':'string'},'our_price':{'type':'array','items':{'type':'object','properties':{'schedule':{'type':'array','items':{'type':'object','properties':{'value_with_tax':{'type':'number'}}}}}}}}}}
    },'allOf':[{'properties':{'relation':{'items':{'required':['parent_sku']}},'offer':{'items':{'properties':{'quantity_discount_plan':{'type':'object','properties':{'type':{'type':'string'}}}}}}}}]}
    result=effective(schema,{'relation':[{'parent_sku':'P'}],'offer':[{'currency':'GBP'}]},schema)['properties']
    assert result['relation']['itemSchemas'][0]['type']=='object'
    assert set(result['relation']['items']['properties'])=={'parent_sku','type'}
    assert result['relation']['items']['required']==['parent_sku']
    assert set(result['offer']['items']['properties'])=={'currency','our_price','quantity_discount_plan'}
    assert result['offer']['itemSchemas'][0]['properties']['our_price']['items']['properties']['schedule']['items']['properties']['value_with_tax']['type']=='number'


def test_iso_date_union_and_selector_occurrences():
    from app.listing_schema import FORMAT_CHECKER
    schema={'type':'array','selectors':['marketplace_id','currency','audience'],'maxUniqueItems':1,'items':{'type':'object','properties':{'date':{'oneOf':[{'type':'string','format':'date'},{'type':'string','format':'date-time'}]}}}}
    normal={'marketplace_id':'M','currency':'GBP','audience':'ALL','date':'2026-02-27T03:56:24.573Z'}
    business={**normal,'audience':'B2B'}
    check=e.Validator(schema,format_checker=FORMAT_CHECKER)
    assert check.is_valid([normal,business])
    assert not check.is_valid([normal,normal])
    assert check.is_valid([{**normal,'date':'2026-12-04'}])
    assert not check.is_valid([{**normal,'date':'not a date'}])


def test_required_issues_are_field_specific_deduplicated_and_not_initial_noise():
    pk=seed(tpl=full_template());row,t=s.context(pk)
    t.schema_data['allOf']=[{'required':['new_feature','model_number']},{'required':['new_feature']}]
    assert not e.local_check(row,t,{})['issues']
    issues=e.local_check(row,t,{'new_feature':[]})['issues']
    assert not any('model_number' in i['fields'] for i in issues)
    # A new conditional requirement still appears on its actual missing target.
    t.schema_data['allOf']=full_template()['schema']['allOf']
    issues=e.local_check(row,t,{'batteries_required':[{'value':True}]})['issues']
    assert any(i['fields']==['batteries_included'] for i in issues)


def test_directory_reference_does_not_become_seller_change():
    pk=seed(tpl=full_template());row,t=s.context(pk)
    row.attributes.pop('item_name');row.catalog_data={'attributes':{'item_name':[{'value':'Catalog title','language_tag':'de_DE','marketplace_id':MARKETS['DE']}]}}
    f=next(f for f in e.editor_fields(row,t) if f['key']=='item_name')
    assert f['value']==[] and f['reference'][0]['value']=='Catalog title'
    assert 'item_name' not in row.attributes


def variation_template():
    t=full_template();p=t['schema']['properties']
    p['child_parent_sku_relationship']={'type':'array','selectors':['marketplace_id'],'maxUniqueItems':1,'items':{'type':'object','required':['parent_sku','child_relationship_type'],'properties':{'parent_sku':{'type':'string'},'marketplace_id':{'type':'string','hidden':True},'child_relationship_type':{'type':'string','enum':['variation'],'hidden':True,'editable':False}}}}
    p['variation_theme']={'type':'array','items':{'type':'object','properties':{'name':{'type':'string','enum':['COLOR']}}}}
    return t


def test_variation_family_lookup_store_market_isolation_and_reparent_guard():
    parent=payload(sku='PARENT');parent['attributes']['parentage_level']=[{'value':'parent'}];parent['attributes']['variation_theme']=[{'name':'COLOR'}]
    parent['relationships']=[{'marketplaceId':MARKETS['DE'],'relationships':[{'type':'VARIATION','childSkus':['CHILD','MISSING'],'variationTheme':{'theme':'COLOR','attributes':['color']}}]}]
    pk=seed(parent,variation_template())
    child=payload(sku='CHILD');child['attributes']['child_parent_sku_relationship']=[{'parent_sku':'PARENT','child_relationship_type':'variation'}];child_id=seed(child,variation_template())
    seed(child,variation_template(),store='DemoStoreB')
    other=payload(sku='TAKEN');other['attributes']['child_parent_sku_relationship']=[{'parent_sku':'OTHER','child_relationship_type':'variation'}];seed(other,variation_template())
    result=client.get(f'/api/listings/{pk}/variations');assert result.status_code==200
    data=result.json();assert data['is_parent'] and data['dimensions']==['color']
    assert [c['id'] for c in data['children']]==[child_id] and data['missing_skus']==['MISSING']
    assert client.get(f'/api/listings/{pk}/variations?sku=TAKEN').status_code==422
    assert client.get(f'/api/listings/{pk}/variations?sku=PARENT').status_code==422
    assert client.get(f'/api/listings/{pk}/variations?sku=DOES-NOT-EXIST').status_code==422


def test_new_variation_relation_keeps_hidden_constant_but_no_arbitrary_readonly_write():
    pk=seed(tpl=variation_template());row,t=s.context(pk)
    out=e.compile_changes(row,t,{'child_parent_sku_relationship':[{'parent_sku':'PARENT','child_relationship_type':'variation'}]})[0]
    assert out['child_parent_sku_relationship'][0]['marketplace_id']==MARKETS['DE']
    with pytest.raises(e.EditError):e.compile_changes(row,t,{'child_parent_sku_relationship':[{'parent_sku':'PARENT','child_relationship_type':'accessory'}]})
    t.schema_data['properties']['brand']['editable']=True
    t.schema_data['properties']['brand']['items']['properties']['value']['editable']=False
    assert not next(f for f in e.editor_fields(row,t) if f['key']=='brand')['editable']

def test_recommended_fields_keep_required_uncommon_and_preserve_raw_sources():
    t=full_template();p=t['schema']['properties']
    for key in ['unspsc_code','national_stock_number','package_level']:
        p[key]=deepcopy(p['item_name'])
    t['groups']['product_identity']['propertyNames']+=['unspsc_code','national_stock_number','package_level']
    t['schema']['required']=['package_level']
    row=SimpleNamespace(attributes={'unspsc_code':[{'value':'52151500'}]},marketplace='DE',template_error=None,catalog_data={'attributes':{'national_stock_number':[{'value':'1234567890123'}]}},listing_data={})
    tpl=SimpleNamespace(schema_data=t['schema'],groups=t['groups'])
    before=deepcopy(row.attributes)
    fs={f['key']:f for f in e.editor_fields(row,tpl)}
    assert not fs['unspsc_code']['recommended'] and not fs['national_stock_number']['recommended']
    assert fs['package_level']['recommended'] and fs['package_level']['required']
    assert fs['national_stock_number']['label']=='国家库存编号（NSN）'
    assert fs['national_stock_number']['value']==[] and fs['national_stock_number']['reference']
    assert row.attributes==before
    assert fs['item_name']['section']=='identity' and fs['bullet_point']['section']=='description'
