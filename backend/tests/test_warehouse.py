from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from app.main import app
from app.db import Session
from app.models import LocalProduct
from app.warehouse_models import StockLot,StockMovement
from app import auth
client=TestClient(app);HEAD={'X-ERP-Client':'web'}
def post(path,body):return client.post('/api/warehouse'+path,json=body,headers=HEAD)
def setup():
 w=post('/warehouses',{'name':'深圳仓','manager':'张三'});assert w.status_code==200,w.text
 with Session.begin() as db:
  p=LocalProduct(code='GM-Cup-6P',name='纸杯 六只装',cost_cny=3);db.add(p);db.flush();pk=p.id
 return w.json()['id'],pk
def receipt(w,p,n=10,cost='2',**extra):
 body={'request_id':str(uuid4()),'warehouse_id':w,'product_id':p,'kind':'in','quantity':n,'unit_cost':cost,**extra}
 r=post('/movements',body);assert r.status_code==200,r.text
 return body,r.json()
def stock(**kw):
 r=client.get('/api/warehouse/stock',params=kw);assert r.status_code==200,r.text;return r.json()
def test_batches_merge_cost_fifo_logs_and_zero():
 w,p=setup();receipt(w,p,10,'2');receipt(w,p,5,'5')
 d=stock();r=d['rows'][0];assert d['total']==1 and r['available']==15 and float(r['value'])==45 and float(r['unit_cost'])==3
 assert stock(merge='false')['total']==2
 assert stock(q='纸杯')['total']==1 and stock(q='GM-Cup')['total']==1 and stock(q='%')['total']==0
 second=post('/warehouses',{'name':'英国仓','manager':'李四','address':'London'}).json()['id'];receipt(second,p,3,'8')
 assert stock()['total']==2 and stock(warehouse_id=second)['summary']['available']==3
 body={'request_id':str(uuid4()),'warehouse_id':w,'product_id':p,'kind':'out','quantity':12,'note':'发货001'}
 assert post('/movements',body).status_code==200
 assert stock(warehouse_id=w)['rows'][0]['available']==3 and float(stock(warehouse_id=w)['rows'][0]['value'])==15
 log=client.get('/api/warehouse/logs',params={'warehouse_id':w,'product_id':p}).json();assert log['total']==3
 entry=log['rows'][0];assert entry['actor']=='test-admin' and float(entry['cost'])==30 and len(entry['detail']['allocations'])==2
 assert post('/movements',{**body,'request_id':str(uuid4()),'quantity':4}).status_code==409
 assert post('/movements',{**body,'request_id':str(uuid4()),'quantity':3}).status_code==200
 assert stock(warehouse_id=w,hide_zero='true')['total']==0
 assert stock(warehouse_id=w)['total']==1
 assert stock(warehouse_id=w,merge='false')['total']==2
 assert stock(warehouse_id=w)['rows'][0]['unit_cost'] is None

def test_validation_retry_and_lot_isolation():
 w,p=setup();body,result=receipt(w,p)
 assert post('/movements',body).json()['replayed']
 assert stock()['summary']['available']==10
 assert post('/movements',{**body,'quantity':11}).status_code==409
 for quantity in [0,-1,1.5,True]:
  assert post('/movements',{**body,'request_id':str(uuid4()),'quantity':quantity}).status_code==422
 for cost in [None,'-1','NaN']:
  assert post('/movements',{**body,'request_id':str(uuid4()),'unit_cost':cost}).status_code==422
 assert post('/warehouses',{'name':'深圳仓','manager':'其他'}).status_code==409
 assert post('/warehouses',{'name':'   ','manager':'张三'}).status_code==422
 assert post('/warehouses',{'name':'xx','manager':' '}).status_code==422
 with Session.begin() as db:
  lot=db.scalar(select(StockLot));lot.locked=4;lid=lot.id
 assert stock()['rows'][0]['available']==6
 out={**body,'kind':'out','unit_cost':None,'request_id':str(uuid4()),'quantity':7}
 assert post('/movements',out).status_code==409
 assert post('/movements',{**out,'quantity':1,'lot_id':lid+999}).status_code==409
 assert post('/movements',{**out,'quantity':6,'lot_id':lid}).status_code==200
 assert stock(hide_zero='true')['rows'][0]['locked']==4
 with Session.begin() as db:db.get(LocalProduct,p).archived=1
 assert post('/movements',{**body,'request_id':str(uuid4())}).status_code==409

def test_concurrent_outbounds_cannot_oversell():
 w,p=setup();receipt(w,p,10)
 def run(_):return post('/movements',{'request_id':str(uuid4()),'warehouse_id':w,'product_id':p,'kind':'out','quantity':7}).status_code
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,range(2)))
 assert sorted(results)==[200,409] and stock()['summary']['available']==3
 with Session() as db:assert db.scalar(select(func.count()).select_from(StockMovement))==2

def test_permissions(monkeypatch):
 w,p=setup();receipt(w,p)
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':1,'username':'member','is_admin':False,'permissions':['warehouse.view'],'warehouse_ids':[w],'stores':['DemoStoreA'],'default_store':'DemoStoreA','current_store':'DemoStoreA'})
 assert client.get('/api/warehouse/stock').status_code==200
 assert post('/warehouses',{'name':'other','manager':'m'}).status_code==403
 assert post('/movements',{'request_id':str(uuid4()),'warehouse_id':w,'product_id':p,'kind':'out','quantity':1}).status_code==403
 monkeypatch.setattr(auth,'resolve_session',lambda r:None)
 assert client.get('/api/warehouse/stock').status_code==401

def transfer_case():
 w,p=setup()
 target=post('/warehouses',{'name':'英国仓','manager':'李四'}).json()['id']
 receipt(w,p,10,'2');receipt(w,p,5,'5')
 return {'warehouse_id':w,'destination_id':target,'product_id':p,'quantity':10,'request_id':str(uuid4()),'note':'调拨'}

def test_transfer_fifo_cost_logs_and_replay():
 body=transfer_case();w=body['warehouse_id'];target=body['destination_id']
 with Session.begin() as db:
  first=db.scalar(select(StockLot).where(StockLot.warehouse_id==w).order_by(StockLot.id))
  first.locked=3;first.pending=8
 with ThreadPoolExecutor(2) as pool:
  results=list(pool.map(lambda _:post('/transfers',body).json(),range(2)))
 assert sorted(r['replayed'] for r in results)==[False,True]
 assert post('/transfers',{**body,'quantity':1}).status_code==409
 src=stock(warehouse_id=w)['rows'][0]
 assert (src['available'],src['locked'],src['pending'],float(src['value']))==(2,3,8,16)
 dst=stock(warehouse_id=target,merge='false')['rows']
 assert sorted((r['available'],float(r['unit_cost'])) for r in dst)==[(3,5),(7,2)]
 for wid,kind in [(w,'out'),(target,'in')]:
  row=client.get('/api/warehouse/logs',params={'warehouse_id':wid,'product_id':body['product_id']}).json()['rows'][0]
  assert row['kind']==kind and row['note']=='调拨' and float(row['cost'])==29
  assert row['detail']['transfer_id']==body['request_id'] and len(row['detail']['allocations'])==2

def test_transfer_batch_permissions_and_validation(monkeypatch):
 body=transfer_case();w=body['warehouse_id'];target=body['destination_id']
 batch=next(r for r in stock(merge='false')['rows'] if r['available']==5)
 body['lot_id']=batch['lot_id']
 assert post('/transfers',body).status_code==409
 assert post('/transfers',{**body,'destination_id':w}).status_code==422
 assert stock(warehouse_id=target)['total']==0 and stock(warehouse_id=w)['summary']['available']==15
 body['quantity']=4
 user={'id':1,'username':'member','is_admin':False,'permissions':['warehouse.view','warehouse.operate'],'warehouse_ids':[w],'stores':['DemoStoreA'],'default_store':'DemoStoreA','current_store':'DemoStoreA'}
 monkeypatch.setattr(auth,'resolve_session',lambda r:user)
 assert post('/transfers',body).status_code==403
 user['warehouse_ids'].append(target)
 assert post('/transfers',body).status_code==200
 assert float(stock(warehouse_id=target)['rows'][0]['value'])==20
 user['warehouse_ids']=[w]
 row=client.get('/api/warehouse/logs',params={'warehouse_id':w,'product_id':body['product_id'],'lot_id':batch['lot_id']}).json()['rows'][0]
 assert row['detail']['destination_name']=='其他仓库' and 'destination_id' not in row['detail']['request']

def test_transfer_rolls_back_both_warehouses_and_logs(monkeypatch):
 from app import shipping
 from fastapi import HTTPException
 body=transfer_case()
 def fail_reservation(db,wid,pid):
  assert wid==body['destination_id']
  assert db.scalar(select(func.count()).select_from(StockMovement))==4
  raise HTTPException(409,'目标仓锁定失败')
 monkeypatch.setattr(shipping,'reserve_waiting',fail_reservation)
 assert post('/transfers',body).status_code==409
 assert stock(warehouse_id=body['warehouse_id'])['summary']['available']==15
 assert stock(warehouse_id=body['destination_id'])['total']==0
 with Session() as db:
  assert db.scalar(select(func.count()).select_from(StockMovement))==2
