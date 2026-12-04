"""Real MCP dispatch with isolated DB and mocked Amazon only."""
from copy import deepcopy
from uuid import uuid4
from unittest.mock import Mock
import pytest
from sqlalchemy import select
from app.db import Session
from app.models import ListingSubmission,ListingEvent,User
from app import listing_direct as direct,listing_submit as workflow,listing_amazon
from app.listing_write import PatchUnknown,PatchRejected
from app.integration_listing import TOOLS,TOKEN_ROUTES,DESTRUCTIVE
from app.permissions import token_route,normalize
from app.access_models import Role
from test_listing import seed,payload
from test_listing_full_editor import full_template as base_template
from test_listing_submit import Redis
from test_rbac_tokens import setup,real_auth
from test_mcp_products import call,rpc,invalid

def full_template():
 t=base_template();t['locale']='de_DE';t['schema']['required']=['item_name'];return t

@pytest.fixture
def remote(monkeypatch):
 data=payload();read=Mock(return_value=deepcopy(data));patch=Mock(return_value={'status':'ACCEPTED','submissionId':'mock-id','issues':[]})
 monkeypatch.setattr(listing_amazon,'listing',read)
 monkeypatch.setattr(listing_amazon,'definition',Mock(side_effect=AssertionError('unexpected template download')))
 monkeypatch.setattr(direct,'patch_listing',patch)
 monkeypatch.setattr(workflow,'patch_listing',Mock(side_effect=AssertionError('preview forbidden')))
 monkeypatch.setattr(direct,'redis',Redis());monkeypatch.setattr(workflow,'redis',Redis())
 return data,read,patch

def request(pk,**changes):return {'id':pk,'body':{'request_id':str(uuid4()),'expected_version':1,'changes':changes or {'new_feature':[{'value':'New feature'}]}}}

def test_discovery_schemas_and_routes():
 from jsonschema import Draft202012Validator
 c,_,_=setup(['listing.operate']);found={t['name']:t for t in rpc(c,'tools/list')['result']['tools']}
 assert 'listing_update' in found and 'listing_preview' not in found and 'listing_submit' not in found
 for name,_,_,action,_,_,schema in TOOLS:
  Draft202012Validator.check_schema(schema)
  assert found[name]['annotations']['readOnlyHint']==(action=='view')
  assert found[name]['annotations']['destructiveHint']==(name in DESTRUCTIVE)
 assert c.get('/api/integration/capabilities').json()['listing_fields']['scope']=='all_template_editable'
 for verb,pattern in TOKEN_ROUTES:
  path=pattern.replace(r'\d+','1').replace('[0-9a-f-]+',str(uuid4()))
  assert token_route(verb,path) and not token_route('DELETE',path)
 invalid(c,'listing_update',{'id':1,'body':{'request_id':'bad','expected_version':1,'changes':{'color':[]}}})

def test_full_attributes_receipt_replay_and_readback(remote):
 data,read,patch=remote;c,(_,_,tid,_),token=setup(['listing.operate']);pk=seed(data,full_template())
 req=request(pk,new_feature=[{'value':'New feature'}],main_product_image_locator=[{'media_location':'https://example.com/image.jpg'}],choice=[{'amount':0}])
 result=call(c,'listing_update',req);sid=result['log_id']
 assert sid==req['body']['request_id'] and result['status']=='accepted' and not result['readback_confirmed']
 assert result['amazon_submission_id']=='mock-id' and patch.call_count==1 and patch.call_args.kwargs['preview'] is False
 assert patch.call_args.kwargs['validated_attributes']==set(req['body']['changes'])
 assert call(c,'listing_update',req)['log_id']==sid and patch.call_count==1
 changed=deepcopy(req);changed['body']['changes']['choice']=[{'amount':1}]
 assert call(c,'listing_update',changed,ok=False)['detail']
 count=read.call_count;log=call(c,'listing_execution_get',{'log_id':sid})
 assert log['actor']=='member' and log['source']=='token' and read.call_count==count
 fresh=deepcopy(data);fresh['attributes'].update(result['proposed']);read.return_value=fresh
 assert call(c,'listing_execution_verify',{'log_id':sid})['status']=='verified' and patch.call_count==1
 with Session() as db:
  assert db.query(ListingSubmission).count()==1
  e=db.scalar(select(ListingEvent).where(ListingEvent.detail['submission_id'].astext==sid))
  assert e.detail['token_id']==tid and token not in str(e.detail)
 assert any(r['status']=='verified' and r['log_id']==sid for r in call(c,'listing_logs',{'id':pk})['rows'])
 assert result['readback_checked_at'] is None
 verified=call(c,'listing_execution_get',{'log_id':sid})
 assert verified['readback_status']=='matched' and verified['readback_checked_at']

@pytest.mark.parametrize('changes',[{'brand':[{'value':'Changed'}]},{'undeclared':[{'value':'x'}]},{'item_name':[]},{'color':[{'value':'Purple'}]},{'color':[{'value':'Red','language_tag':'en_GB'}]},{'fulfillment_availability':[{'fulfillment_channel_code':'AMAZON_EU','quantity':3}]}])
def test_invalid_fields_return_failure_log_without_patch(remote,changes):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);pk=seed(data,full_template());req=request(pk,**changes)
 result=call(c,'listing_update',req);assert result['status']=='failed' and result['log_id'] and result['message']
 patch.assert_not_called();read.assert_not_called()
 assert call(c,'listing_execution_get',{'log_id':result['log_id']})['status']=='failed'
 assert call(c,'listing_execution_verify',{'log_id':result['log_id']})['status']=='failed'
 assert call(c,'listing_update',req)['status']=='failed'
 with Session() as db:assert db.query(ListingSubmission).count()==1

@pytest.mark.parametrize('failure,status',[(PatchRejected('mock rejection'),'rejected'),(PatchUnknown('mock timeout'),'unknown')])
def test_dispatch_failure_truth_and_no_retry(remote,failure,status):
 data,read,patch=remote;patch.side_effect=failure;c,_,_=setup(['listing.operate']);pk=seed(data,full_template());req=request(pk)
 result=call(c,'listing_update',req);assert result['status']==status
 assert call(c,'listing_update',req)['status']==status and patch.call_count==1
 assert call(c,'listing_execution_get',{'log_id':result['log_id']})['status']==status
 checked=call(c,'listing_execution_verify',{'log_id':result['log_id']})
 assert checked['status']==status and patch.call_count==1 and not checked['readback_confirmed']

def test_external_conflict_and_version_failure(remote):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);pk=seed(data,full_template());req=request(pk);req['body']['expected_version']=9
 assert call(c,'listing_update',req)['status']=='failed';read.assert_not_called()
 read.return_value['attributes']['new_feature']=[{'value':'External'}]
 assert call(c,'listing_update',request(pk))['status']=='failed';patch.assert_not_called()

def test_delete_retains_other_language(remote):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);tpl=full_template();tpl['schema']['properties']['color']['maxItems']=2
 data['attributes']['color'].append({'value':'English','language_tag':'en_GB'});read.return_value=deepcopy(data);pk=seed(data,tpl)
 assert call(c,'listing_update',request(pk,color=[]))['status']=='accepted'
 change=patch.call_args.args[4][0];assert change['op']=='replace' and change['value']==[{'value':'English','language_tag':'en_GB'}]

def test_permissions_store_isolation_and_log_scope(remote):
 data,read,patch=remote;c,(uid,rid,_,_),_=setup(['listing.operate']);pk=seed(data,full_template());result=call(c,'listing_update',request(pk))
 other=seed(payload(sku='OTHER'),full_template(),store='DemoStoreB')
 assert call(c,'listing_update',request(other),ok=False)['detail']
 with Session.begin() as db:db.get(Role,rid).permissions=normalize(['listing.view'])
 names={x['name'] for x in rpc(c,'tools/list')['result']['tools']}
 assert 'listing_update' not in names and 'listing_execution_get' in names
 assert c.post(f'/api/listings/{pk}/update',json=request(pk)['body']).status_code==403
 assert call(c,'listing_execution_get',{'log_id':result['log_id']})['status']=='accepted'
 with Session.begin() as db:db.get(User,uid).stores=['DemoStoreB']
 assert call(c,'listing_execution_get',{'log_id':result['log_id']},ok=False)['detail']
 assert patch.call_count==1

def test_same_id_during_dispatch_returns_inflight_receipt(remote):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);pk=seed(data,full_template());req=request(pk)
 def send(*args,**kwargs):
  inflight=call(c,'listing_update',req)
  assert inflight['status']=='submitting' and inflight['log_id']==req['body']['request_id']
  return {'status':'ACCEPTED','issues':[]}
 patch.side_effect=send
 assert call(c,'listing_update',req)['status']=='accepted' and patch.call_count==1


def test_last_value_delete_and_readback(remote):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);tpl=full_template()
 tpl['schema']['properties']['color']['selectors']=['marketplace_id','language_tag']
 pk=seed(data,tpl);result=call(c,'listing_update',request(pk,color=[]))
 change=patch.call_args.args[4][0]
 assert change['op']=='delete' and set(change['value'][0])=={'marketplace_id','language_tag'}
 read.return_value['attributes'].pop('color')
 verified=call(c,'listing_execution_verify',{'log_id':result['log_id']})
 assert verified['status']=='verified' and patch.call_count==1


def test_amazon_invalid_and_readback_unavailable(remote):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);pk=seed(data,full_template())
 patch.return_value={'status':'INVALID','submissionId':'mock-rejection','issues':[{'code':'INVALID_ATTRIBUTE','severity':'ERROR','message':'invalid'}]}
 rejected=call(c,'listing_update',request(pk))
 assert rejected['status']=='rejected' and rejected['response']['issues'][0]['code']=='INVALID_ATTRIBUTE'
 patch.return_value={'status':'ACCEPTED','submissionId':'mock-accepted','issues':[]}
 accepted=call(c,'listing_update',request(pk));read.side_effect=direct.AmazonError('mock read failure')
 checked=call(c,'listing_execution_verify',{'log_id':accepted['log_id']})
 assert checked['status']=='accepted' and checked['readback_status']=='unavailable' and checked['readback_checked_at']
 assert patch.call_count==2


def test_readback_identity_conflict_is_logged(remote):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);pk=seed(data,full_template())
 result=call(c,'listing_update',request(pk));read.return_value['sku']='DIFFERENT'
 checked=call(c,'listing_execution_verify',{'log_id':result['log_id']})
 assert checked['status']=='accepted' and checked['response']['readback_error'] and not checked['readback_confirmed']
 assert call(c,'listing_execution_get',{'log_id':result['log_id']})['response']['readback_error']
 assert patch.call_count==1


def test_other_request_while_inflight_fails_with_receipt(remote):
 data,read,patch=remote;c,_,_=setup(['listing.operate']);pk=seed(data,full_template())
 def send(*args,**kwargs):
  blocked=call(c,'listing_update',request(pk))
  assert blocked['status']=='failed' and blocked['log_id']
  return {'status':'ACCEPTED','issues':[]}
 patch.side_effect=send
 assert call(c,'listing_update',request(pk))['status']=='accepted' and patch.call_count==1
