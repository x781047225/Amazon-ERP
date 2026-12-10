"""Real MCP routes and local writes against the isolated database."""
from uuid import uuid4
from sqlalchemy import select,func
from app.db import Session
from app.models import AccessAudit,User,Shipment
from app.access_models import Role
from app.operations_models import LogisticsChannel,LogisticsSettlement
from app.permissions import normalize,token_route
from app.integration_settlements import TOOLS
from app.logistics_settlement_commands import ACTION
from test_rbac_tokens import setup,real_auth
from test_mcp_products import call,rpc,invalid

def seed():
 with Session.begin() as db:
  c=LogisticsChannel(name='Test forwarder',country='DE',channel='铁路',revision=1,detail={'price':'5','currency':'EUR','clearance_fee':'4','declaration_fee':'5'})
  db.add(c);db.add_all([Shipment(store=store,shipment_id='FBA-TEST',destination_country='DE',status='SHIPPED') for store in ('DemoStoreA','DemoStoreB')]);db.flush();return c.id

def body(channel,**changes):
 return {'request_id':str(uuid4()),'store':'DemoStoreA','shipment_id':'FBA-TEST','channel_id':channel,'date':'2026-12-04','charge_weight':'20','unit_price':'5','surcharge':'3','clearance_fee':'4','declaration_fee':'5','extra_product_name_fee':'30.25','miscellaneous':'-20.50',**changes}

def test_create_read_update_delete_receipts_and_business_logs():
 c,(_,_,tid,_),token=setup(['logistics.settlements.operate']);channel=seed();b=body(channel)
 names={t['name']:t for t in rpc(c,'tools/list')['result']['tools']}
 assert {t[0] for t in TOOLS}<=set(names)
 assert names['logistics_settlement_delete']['annotations']['destructiveHint']
 ctx=call(c,'logistics_settlement_context',{'store':'DemoStoreA','shipment_id':'FBA-TEST'})
 assert ctx['existing_settlement'] is None and ctx['channels'][0]['currency']=='EUR'
 created=call(c,'logistics_settlement_create',{'body':b});pk=created['settlement_id']
 assert created['status']=='succeeded' and created['log_id'] and created['result']['status']=='unsettled'
 assert created['result']['total']=='121.75' and created['result']['settled_at'] is None
 assert call(c,'logistics_settlement_create',{'body':b})==created
 assert call(c,'logistics_settlements_query')['total']==1
 detail=call(c,'logistics_settlement_detail',{'id':pk});assert detail['miscellaneous']=='-20.50'
 update={**b,'request_id':str(uuid4()),'revision':detail['revision'],'miscellaneous':'-30.50'}
 changed=call(c,'logistics_settlement_update',{'id':pk,'body':update})
 assert changed['result']['total']=='111.75' and changed['before']['total']=='121.75'
 assert call(c,'logistics_settlement_update',{'id':pk,'body':update})==changed
 stale=call(c,'logistics_settlement_update',{'id':pk,'body':{**update,'request_id':str(uuid4())}},ok=False)
 assert stale['status']=='failed' and stale['log_id'] and stale['http_status']==409
 assert call(c,'logistics_settlement_log',{'id':stale['log_id']})['status']=='failed'
 delete={'store':'DemoStoreA','revision':changed['result']['revision'],'request_id':str(uuid4())}
 deleted=call(c,'logistics_settlement_delete',{'id':pk,'body':delete})
 assert deleted['result']['deleted'] and deleted['before']['total']=='111.75'
 assert call(c,'logistics_settlement_delete',{'id':pk,'body':delete})==deleted
 assert call(c,'logistics_settlements_query')['total']==0
 call(c,'logistics_settlement_detail',{'id':pk},ok=False)
 assert call(c,'logistics_settlement_log',{'id':created['log_id']})==created
 logs=call(c,'logistics_settlement_logs',{'entity_id':pk})['rows']
 assert [x['action'] for x in logs]==['删除结算','修改结算','新增结算']
 assert all(x['actor']=='member' and x['source']=='token' for x in logs)
 with Session() as db:
  assert db.scalar(select(func.count()).select_from(LogisticsSettlement))==0
  events=list(db.scalars(select(AccessAudit).where(AccessAudit.action==ACTION)))
  assert len(events)==4 and all(e.detail['token_id']==tid for e in events)
  assert token not in str([e.detail for e in events])
 for _,_,_,_,method,path,_ in TOOLS:assert token_route(method,path.replace('{id}','1'))
 assert not token_route('POST','/api/logistics/settlements/1/settle')
 assert not token_route('POST','/api/logistics/settlements/1')

def test_failed_creation_duplicate_and_request_id_conflicts():
 c,_,_=setup(['logistics.settlements.operate']);channel=seed()
 bad=body(9999);failed=call(c,'logistics_settlement_create',{'body':bad},ok=False)
 assert failed['status']=='failed' and failed['http_status']==422 and failed['settlement_id'] is None
 assert call(c,'logistics_settlement_create',{'body':bad},ok=False)==failed
 assert call(c,'logistics_settlements_query')['total']==0
 request=body(channel);created=call(c,'logistics_settlement_create',{'body':request})
 duplicate=call(c,'logistics_settlement_create',{'body':body(channel)},ok=False)
 assert duplicate['status']=='failed' and duplicate['http_status']==409
 conflict=call(c,'logistics_settlement_create',{'body':{**request,'note':'different'}},ok=False)
 assert 'detail' in conflict
 assert call(c,'logistics_settlements_query')['total']==1
 invalid(c,'logistics_settlement_create',{'body':body(channel,actual_charge_weight=25)})
 invalid(c,'logistics_settlement_update',{'id':created['settlement_id'],'body':body(channel)})
 invalid(c,'logistics_settlement_delete',{'id':created['settlement_id'],'body':{'store':'DemoStoreA','revision':1}})

def test_permission_store_and_log_isolation():
 c,(uid,rid,_,_),_=setup(['logistics.settlements.operate']);channel=seed();created=call(c,'logistics_settlement_create',{'body':body(channel)})
 pk=created['settlement_id']
 assert c.post('/api/logistics/settlements/actions/create',json=body(channel,store='DemoStoreB')).status_code==403
 call(c,'logistics_settlement_context',{'store':'DemoStoreB','shipment_id':'FBA-TEST'},ok=False)
 with Session.begin() as db:db.get(Role,rid).permissions=normalize(['logistics.settlements.view'])
 names={t['name'] for t in rpc(c,'tools/list')['result']['tools']}
 assert 'logistics_settlement_create' not in names and 'logistics_settlement_log' in names
 assert 'logistics_settlement_confirm' not in names
 assert c.post(f'/api/logistics/settlements/{pk}/confirm',json={'store':'DemoStoreA','revision':1,'request_id':str(uuid4()),'actual_charge_weight':25}).status_code==403
 assert c.post(f'/api/logistics/settlements/{pk}/delete',json={'store':'DemoStoreA','revision':1,'request_id':str(uuid4())}).status_code==403
 with Session.begin() as db:db.get(User,uid).stores=['DemoStoreB']
 assert call(c,'logistics_settlements_query')['total']==0
 assert call(c,'logistics_settlement_logs')['total']==0
 call(c,'logistics_settlement_detail',{'id':pk},ok=False)
 call(c,'logistics_settlement_log',{'id':created['log_id']},ok=False)

def test_settled_update_and_delete_retain_original_snapshot(monkeypatch):
 from app.models import now
 from app import dashboard_financials
 invalidated=[];monkeypatch.setattr(dashboard_financials,'invalidate_cache',lambda:invalidated.append(True))
 c,_,_=setup(['logistics.settlements.operate']);channel=seed();b=body(channel);created=call(c,'logistics_settlement_create',{'body':b});pk=created['settlement_id']
 with Session.begin() as db:
  r=db.get(LogisticsSettlement,pk);r.status='settled';r.settled_at=now();r.settled_by='original';r.actual_charge_weight=25
 changed=call(c,'logistics_settlement_update',{'id':pk,'body':{**b,'request_id':str(uuid4()),'revision':1,'actual_charge_weight':'25','total_override':'1'}})
 assert changed['result']['total']=='146.75' and changed['result']['settled_by']=='original' and changed['result']['total_override'] is None
 deleted=call(c,'logistics_settlement_delete',{'id':pk,'body':{'store':'DemoStoreA','request_id':str(uuid4()),'revision':2}})
 assert deleted['before']['status']=='settled' and deleted['before']['total']=='146.75' and len(invalidated)==3


def test_concurrent_same_request_creates_one_record():
 from concurrent.futures import ThreadPoolExecutor
 from fastapi.testclient import TestClient
 from app.main import app
 c,_,_=setup(['logistics.settlements.operate']);channel=seed();b=body(channel)
 def invoke(_):
  peer=TestClient(app,headers=dict(c.headers))
  return call(peer,'logistics_settlement_create',{'body':b})
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(invoke,range(2)))
 assert results[0]==results[1]
 with Session() as db:
  assert db.scalar(select(func.count()).select_from(LogisticsSettlement))==1
  assert db.scalar(select(func.count()).select_from(AccessAudit).where(AccessAudit.action==ACTION))==1


def test_mcp_duty_create_update_and_legacy_request_replay():
 c,_,_=setup(['logistics.settlements.operate']);channel=seed();b=body(channel,duty_fee='12.50')
 created=call(c,'logistics_settlement_create',{'body':b});pk=created['settlement_id']
 assert created['result']['total']=='134.25' and created['result']['duty_fee']=='12.50'
 detail=call(c,'logistics_settlement_detail',{'id':pk});assert detail['duty_fee']=='12.50'
 changed=call(c,'logistics_settlement_update',{'id':pk,'body':{**b,'request_id':str(uuid4()),'revision':detail['revision'],'duty_fee':'20.00'}})
 assert changed['result']['total']=='141.75' and changed['before']['duty_fee']=='12.50'
 assert call(c,'logistics_settlement_create',{'body':b})==created
 call(c,'logistics_settlement_create',{'body':body(channel,duty_fee='-1')},ok=False)
 old=body(channel,shipment_id='FBA-LEGACY')
 with Session.begin() as db:db.add(Shipment(store='DemoStoreA',shipment_id='FBA-LEGACY',destination_country='DE',status='SHIPPED'))
 original=call(c,'logistics_settlement_create',{'body':old})
 with Session.begin() as db:
  e=db.get(AccessAudit,original['log_id']);e.detail={**e.detail,'request':{k:v for k,v in e.detail['request'].items() if k!='duty_fee'}}
 replay=call(c,'logistics_settlement_create',{'body':old})
 assert replay['log_id']==original['log_id'] and replay['result']==original['result']


def test_mcp_boxes_fill_correct_preserve_audit_and_legacy_replay(monkeypatch):
 from app import logistics
 original_context=logistics.shipment_context
 def context(*args,**kwargs):
  return {**original_context(*args,**kwargs),'boxes':9}
 monkeypatch.setattr(logistics,'shipment_context',context)
 c,_,_=setup(['logistics.settlements.operate']);channel=seed();b=body(channel)
 names={t['name']:t for t in rpc(c,'tools/list')['result']['tools']}
 assert 'boxes' in str(names['logistics_settlement_create']['inputSchema'])
 assert 'boxes' in str(names['logistics_settlement_update']['inputSchema'])
 created=call(c,'logistics_settlement_create',{'body':b});pk=created['settlement_id']
 assert created['result']['boxes']==9 and created['result']['boxes_source']=='packing'
 with Session.begin() as db:
  event=db.get(AccessAudit,created['log_id'])
  event.detail={**event.detail,'request':{k:v for k,v in event.detail['request'].items() if k!='boxes'}}
 assert call(c,'logistics_settlement_create',{'body':b})['result']==created['result']
 update={**b,'request_id':str(uuid4()),'revision':1,'boxes':4,'note':'Correct invoice carton count'}
 changed=call(c,'logistics_settlement_update',{'id':pk,'body':update})
 assert changed['before']['boxes']==9 and changed['result']['boxes']==4
 assert changed['result']['boxes_source']=='manual' and changed['result']['total']==created['result']['total']
 assert changed['actor']=='member' and changed['created_at'] and changed['source']=='token'
 assert call(c,'logistics_settlement_update',{'id':pk,'body':update})==changed
 conflict=call(c,'logistics_settlement_update',{'id':pk,'body':{**update,'boxes':5}},ok=False)
 assert 'detail' in conflict
 receipt=call(c,'logistics_settlement_log',{'id':changed['log_id']})
 assert receipt['before']['boxes']==9 and receipt['result']['boxes']==4
 logs=call(c,'logistics_settlement_logs',{'entity_id':pk})['rows']
 assert logs[0]['before']['boxes']==9 and logs[0]['after']['boxes']==4
 assert {'field':'箱数','before':9,'after':4} in logs[0]['changes']
 for extra in ({},{'boxes':None}):
  detail=call(c,'logistics_settlement_detail',{'id':pk})
  saved=call(c,'logistics_settlement_update',{'id':pk,'body':{**b,'request_id':str(uuid4()),'revision':detail['revision'],**extra}})
  assert saved['result']['boxes']==4 and saved['result']['boxes_source']=='manual'
 with Session.begin() as db:
  row=db.get(LogisticsSettlement,pk);row.status='settled';row.actual_charge_weight=25;row.settled_by='original'
 detail=call(c,'logistics_settlement_detail',{'id':pk})
 saved=call(c,'logistics_settlement_update',{'id':pk,'body':{**b,'request_id':str(uuid4()),'revision':detail['revision'],'boxes':6}})
 assert saved['result']['boxes']==6 and saved['before']['boxes']==4 and saved['result']['settled_by']=='original'
 with Session() as db:assert logistics.shipment_context(db,b['store'],b['shipment_id'])['boxes']==9


def test_mcp_boxes_create_and_invalid_values():
 c,_,_=setup(['logistics.settlements.operate']);channel=seed()
 for value in [-1,1.5,True,'3']:
  invalid(c,'logistics_settlement_create',{'body':body(channel,boxes=value)})
 b=body(channel,boxes=0);created=call(c,'logistics_settlement_create',{'body':b})
 assert created['result']['boxes']==0 and created['result']['boxes_source']=='manual'
 assert call(c,'logistics_settlement_create',{'body':b})==created
 for value in [-1,1.5,True,'3']:
  invalid(c,'logistics_settlement_update',{'id':created['settlement_id'],'body':body(channel,revision=1,boxes=value)})


def test_mcp_confirm_settlement_keeps_saved_fees_and_is_replayable():
 c,_,_=setup(['logistics.settlements.operate']);channel=seed()
 created=call(c,'logistics_settlement_create',{'body':body(channel,boxes=4,duty_fee='12.50',total_override='999')})
 pk=created['settlement_id']
 request={'store':'DemoStoreA','revision':1,'request_id':str(uuid4()),'actual_charge_weight':'25'}
 tool='logistics_settlement_confirm'
 assert c.post(f'/api/logistics/settlements/{pk}/confirm',json={**request,'store':'DemoStoreB'}).status_code==403
 invalid(c,tool,{'id':pk,'body':{**request,'actual_charge_weight':0}})
 missing=call(c,tool,{'id':pk,'body':{**request,'request_id':str(uuid4()),'actual_charge_weight':None}},ok=False)
 assert missing['http_status']==422
 stale=call(c,tool,{'id':pk,'body':{**request,'request_id':str(uuid4()),'revision':2}},ok=False)
 assert stale['http_status']==409
 settled=call(c,tool,{'id':pk,'body':request})
 assert settled['operation']=='confirm' and settled['before']['status']=='unsettled'
 current=settled['result']
 assert current['status']=='settled' and current['revision']==2
 assert current['settled_by']=='member' and current['settled_at']
 assert current['actual_charge_weight']=='25' and current['total']=='159.25'
 assert current['total_override'] is None and current['boxes']==4 and current['boxes_source']=='manual'
 assert call(c,tool,{'id':pk,'body':request})==settled
 repeated=call(c,tool,{'id':pk,'body':{**request,'request_id':str(uuid4()),'revision':2}},ok=False)
 assert repeated['http_status']==409 and '已结算' in repeated['message']
 assert call(c,'logistics_settlement_log',{'id':settled['log_id']})==settled
 logs=call(c,'logistics_settlement_logs',{'entity_id':pk})['rows']
 assert [log['action'] for log in logs]==['确认结算','新增结算']


def test_concurrent_mcp_confirm_can_use_previously_saved_weight():
 from concurrent.futures import ThreadPoolExecutor
 from fastapi.testclient import TestClient
 from app.main import app
 c,_,_=setup(['logistics.settlements.operate']);channel=seed();b=body(channel)
 created=call(c,'logistics_settlement_create',{'body':b});pk=created['settlement_id']
 updated=call(c,'logistics_settlement_update',{'id':pk,'body':{**b,'request_id':str(uuid4()),'revision':1,'actual_charge_weight':'25'}})
 assert updated['result']['status']=='unsettled'
 request={'id':pk,'body':{'store':'DemoStoreA','revision':2,'request_id':str(uuid4())}}
 def invoke(_):
  peer=TestClient(app,headers=dict(c.headers))
  return call(peer,'logistics_settlement_confirm',request)
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(invoke,range(2)))
 assert results[0]==results[1]
 assert results[0]['result']['total']=='146.75'
 with Session() as db:
  assert db.get(LogisticsSettlement,pk).revision==3
  assert db.scalar(select(func.count()).select_from(AccessAudit).where(AccessAudit.action=='logistics_settlement_complete'))==1
