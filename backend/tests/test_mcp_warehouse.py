from copy import deepcopy
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import json
import pytest
from sqlalchemy import select,func
from jsonschema import Draft202012Validator
from app.db import Session
from app.models import LocalProduct,User,AccessAudit
from app.warehouse_models import StockLot,StockMovement
from app.access_models import Role,PersonalToken
from app.models import now
from app.permissions import normalize,token_route
from app.integration_warehouse import TOOLS
from test_rbac_tokens import setup,real_auth
from test_mcp_products import call,rpc,invalid


def fixture():
 c,ids,raw=setup(['warehouse.operate'])
 with Session.begin() as db:
  p=LocalProduct(code='GM-WH-DEMO',name='Warehouse demo');db.add(p);db.flush();pid=p.id
 return c,ids,raw,pid

def item(w,p,**kw):
 return {'warehouse_id':w,'product_id':p,'kind':'in','quantity':10,'unit_cost':'2.50','note':'测试入库',**kw}

def single(c,w,p,**kw):
 body={'request_id':str(uuid4()),**item(w,p,**kw)}
 return body,call(c,'warehouse_movement_create',{'body':body})

def count(model):
 with Session() as db:return db.scalar(select(func.count()).select_from(model))

def test_discovery_scope_allowlist_and_single_audit():
 c,(uid,rid,tid,ws),raw,p=fixture()
 catalog={t['name']:t for t in rpc(c,'tools/list')['result']['tools']}
 for name,_,_,action,_,_,_ in TOOLS:
  t=catalog[name];Draft202012Validator.check_schema(t['inputSchema'])
  assert '$ref' not in json.dumps(t['inputSchema'])
  assert t['annotations']['readOnlyHint']==(action=='view')
  assert t['annotations']['destructiveHint']==(action=='operate')
 assert [w['id'] for w in call(c,'warehouse_options')['warehouses']]==[ws[0]]
 assert not token_route('POST','/api/warehouse/movements')
 assert c.post('/api/warehouse/movements',json={'request_id':str(uuid4()),**item(ws[0],p)}).status_code==403
 body,result=single(c,ws[0],p,note='  盘点入库  ')
 assert call(c,'warehouse_movement_create',{'body':body})=={'id':result['id'],'replayed':True}
 call(c,'warehouse_movement_create',{'body':{**body,'quantity':11}},ok=False)
 stock=call(c,'inventory_query',{'merge':False});assert stock['total']==1
 lot=stock['rows'][0]['lot_id'];assert lot
 single(c,ws[0],p,kind='out',quantity=3,unit_cost=None,lot_id=lot,note='样品领用')
 logs=call(c,'warehouse_movement_logs',{'warehouse_id':ws[0],'product_id':p,'lot_id':lot})
 assert logs['total']==2 and logs['rows'][0]['note']=='样品领用'
 assert logs['rows'][1]['note']=='盘点入库' and logs['rows'][0]['actor']=='member'
 call(c,'warehouse_movement_logs',{'warehouse_id':ws[1],'product_id':p},ok=False)
 with Session() as db:
  audits=list(db.scalars(select(AccessAudit).where(AccessAudit.action=='token_write')))
  assert audits and all(a.detail['token_id']==tid for a in audits)
  assert raw not in str([a.detail for a in audits])
 with Session.begin() as db:db.get(Role,rid).permissions=normalize(['warehouse.view'])
 names={t['name'] for t in rpc(c,'tools/list')['result']['tools']}
 assert 'warehouse_movement_create' not in names and 'warehouse_movements_bulk' not in names
 assert c.post('/api/warehouse/movements/record',json=body).status_code==403
 with Session.begin() as db:db.get(PersonalToken,tid).revoked_at=now()
 assert c.get('/api/warehouse/options').status_code==401

@pytest.mark.parametrize('note',[None,'',' ','\t\n'])
def test_notes_required_on_mcp_and_direct_bearer_rest(note):
 c,(_,_,_,ws),_,p=fixture();row=item(ws[0],p)
 if note is None:row.pop('note')
 else:row['note']=note
 body={'request_id':str(uuid4()),**row}
 invalid(c,'warehouse_movement_create',{'body':body})
 assert c.post('/api/warehouse/movements/record',json=body).status_code==422
 batch={'request_id':str(uuid4()),'items':[item(ws[0],p),row]}
 invalid(c,'warehouse_movements_bulk',{'body':batch})
 assert c.post('/api/warehouse/movements/bulk',json=batch).status_code==422
 assert count(StockLot)==0 and count(StockMovement)==0


def test_batch_atomic_failures_and_scope():
 c,(_,_,_,ws),_,p=fixture();w=ws[0]
 for change in ({'product_id':999999},{'warehouse_id':ws[1]},{'unit_cost':None},{'lot_id':1},{'kind':'out','quantity':11}):
  body={'request_id':str(uuid4()),'items':[item(w,p),item(w,p,**change)]}
  call(c,'warehouse_movements_bulk',{'body':body},ok=False)
  assert count(StockLot)==0 and count(StockMovement)==0
 with Session.begin() as db:db.get(LocalProduct,p).archived=1
 call(c,'warehouse_movements_bulk',{'body':{'request_id':str(uuid4()),'items':[item(w,p)]}},ok=False)
 assert count(StockLot)==0
 for rows in ([],[item(w,p)]*201):
  invalid(c,'warehouse_movements_bulk',{'body':{'request_id':str(uuid4()),'items':rows}})
 for quantity in (0,-1,1.5,True):
  invalid(c,'warehouse_movements_bulk',{'body':{'request_id':str(uuid4()),'items':[item(w,p,quantity=quantity)]}})
 with Session() as db:assert not db.scalar(select(AccessAudit).where(AccessAudit.action=='warehouse_movement_bulk'))


def test_batch_concurrent_retry_fifo_locked_stock_and_revoked_scope():
 c,(uid,_,_,ws),_,p=fixture();w=ws[0]
 body={'request_id':str(uuid4()),'items':[item(w,p),item(w,p,quantity=5,unit_cost='5',note='补货') ]}
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:call(c,'warehouse_movements_bulk',{'body':body}),range(2)))
 assert sorted(r['replayed'] for r in results)==[False,True]
 assert results[0]['movements']==results[1]['movements']
 assert results[0]['created']==2 and [m['index'] for m in results[0]['movements']]==[0,1]
 assert count(StockLot)==2 and count(StockMovement)==2
 changed=deepcopy(body);changed['items'][0]['note']='变更备注'
 call(c,'warehouse_movements_bulk',{'body':changed},ok=False)
 with Session.begin() as db:
  lots=list(db.scalars(select(StockLot).order_by(StockLot.id)));lots[0].locked=4;first=lots[0].id
 batch={'request_id':str(uuid4()),'items':[item(w,p,kind='out',quantity=7,unit_cost=None,note='领用'),item(w,p,kind='out',quantity=5,unit_cost=None,note='领用')]}
 call(c,'warehouse_movements_bulk',{'body':batch},ok=False)
 assert count(StockMovement)==2
 batch['items'][1]['quantity']=4
 result=call(c,'warehouse_movements_bulk',{'body':batch});assert result['created']==2
 assert call(c,'warehouse_movements_bulk',{'body':batch})['replayed']
 with Session() as db:
  lots=list(db.scalars(select(StockLot).order_by(StockLot.id)))
  assert [(l.quantity,l.locked) for l in lots]==[(4,4),(0,0)]
  movement=db.get(StockMovement,result['movements'][0]['id'])
  assert float(movement.cost)==20 and movement.detail['allocations'][0]['lot_id']==first
 with Session.begin() as db:db.get(User,uid).warehouse_ids=[]
 call(c,'warehouse_movements_bulk',{'body':body},ok=False)
 assert c.post('/api/warehouse/movements/bulk',json=body).status_code==403


def test_competing_batches_cannot_oversell():
 c,(_,_,_,ws),_,p=fixture();w=ws[0];single(c,w,p)
 def run(_):
  return rpc(c,'tools/call',{'name':'warehouse_movements_bulk','arguments':{'body':{'request_id':str(uuid4()),'items':[item(w,p,kind='out',quantity=7,unit_cost=None,note='出库')]}}})['result']['isError']
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,range(2)))
 assert sorted(results)==[False,True]
 assert call(c,'inventory_query')['summary']['available']==3
 assert count(StockMovement)==2
