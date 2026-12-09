from datetime import datetime
from uuid import uuid4
from sqlalchemy import select,func
from app.db import Session
from app.models import AccessAudit
from app.procurement_models import PurchaseOrder,PurchaseEvent
from app.shipping_models import ShippingTask,ShippingPacking
from app.warehouse_models import StockLot,StockMovement
from test_mcp_history_labels import seed,read,mark
from test_mcp_products import call,rpc

OLD='2023-11-01T09:30:00+08:00'
ARRIVAL='2023-11-15T15:00:00+08:00'
def stock_snapshot():
 with Session() as db:return {m.__tablename__:[tuple(r) for r in db.execute(select(m.__table__).order_by(m.id))] for m in (StockLot,StockMovement)}
def update_times(c,kind,key,**times):
 label=read(c,kind,key)
 return call(c,kind+'_history_set',{'code':str(key),'body':{'historical':True,'revision':label['revision'],**times}})
def create_shipping(c,w,p,fba='FBA-HIST-001'):
 body={'request_id':str(uuid4()),'store':'DemoStoreA','country':'UK','channel':'sea','warehouse_id':w,'ship_date':'2023-11-10','lock_inventory':False,'items':[{'product_id':p,'quantity':10}],
       'history':{'created_at':OLD,'planned_ship_date':'2023-11-11','shipped_at':'2023-11-12T10:00:00+08:00','fba_shipment_id':fba}}
 result=call(c,'shipping_plan_create',{'body':body});assert call(c,'shipping_plan_create',{'body':body})==result
 return result['id'],body

def test_historical_purchase_create_receive_retry_and_correct_time_without_restock():
 c,(_,_,_,ws),_,p,_=seed()
 body={'request_id':str(uuid4()),'history':{'created_at':OLD},'rows':[{'product_id':p,'warehouse_id':ws[0],'store':'DemoStoreA','quantity':10,'expected_date':'2023-11-12','unit_cost':'2'}]}
 order=call(c,'purchase_order_create',{'body':body})['orders'][0];pk=order['id']
 assert datetime.fromisoformat(order['created_at'])==datetime.fromisoformat(OLD)
 assert call(c,'purchase_order_create',{'body':body})['replayed']
 assert read(c,'purchase_order',pk)['historical']
 request={'request_id':str(uuid4()),'orders':[{'id':pk,'revision':order['revision'],'quantity':10,'arrived_at':ARRIVAL}]}
 result=call(c,'purchase_orders_receive',{'body':request});assert result['received_delta']==10
 assert call(c,'purchase_orders_receive',{'body':request})['replayed']
 before=stock_snapshot()
 update_times(c,'purchase_order',pk,created_at='2022-01-01T00:00:00Z',arrived_at='2022-01-05T00:00:00Z')
 assert stock_snapshot()==before
 info=read(c,'purchase_order',pk);assert info['business_times']['arrived_at'].startswith('2022-01-05')
 logs=call(c,'purchase_order_history_logs',{'code':str(pk)})['rows']
 assert len(logs)==3 and all(datetime.fromisoformat(e['created_at']).year>2023 for e in logs)
 assert logs[0]['detail']['before']['business_times']['arrived_at'].startswith('2023-11-15')
 with Session() as db:
  assert db.get(PurchaseOrder,pk).created_at.year==2022
  events=list(db.scalars(select(PurchaseEvent).where(PurchaseEvent.order_id==pk,PurchaseEvent.kind=='received')))
  assert len(events)==1 and events[0].detail['request']['arrived_at'].startswith('2023-11-15')
  assert events[0].created_at.year>2023
 normal=call(c,'purchase_order_create',{'body':{'request_id':str(uuid4()),'rows':body['rows']}})['orders'][0]
 assert not read(c,'purchase_order',normal['id'])['historical']
 assert datetime.fromisoformat(normal['created_at']).year>2023
 bad={'request_id':str(uuid4()),'orders':[{'id':normal['id'],'revision':normal['revision'],'quantity':1,'arrived_at':ARRIVAL}]}
 assert 'detail' in call(c,'purchase_orders_receive',{'body':bad},ok=False)

def test_plan_and_settlement_create_original_time():
 c,(_,_,_,ws),_,p,_=seed()
 b={'request_id':str(uuid4()),'product_id':p,'warehouse_id':ws[0],'store':'DemoStoreA','routes':[{'country':'UK','channel':'sea','quantity':5}],'history':{'created_at':OLD}}
 result=call(c,'purchase_plan_create',{'body':b});assert call(c,'purchase_plan_create',{'body':b})['replayed']
 assert read(c,'purchase_plan',result['batch_code'])['historical']
 detail=call(c,'purchase_plan_detail',{'code':result['batch_code']})
 assert all(datetime.fromisoformat(i['created_at'])==datetime.fromisoformat(OLD) for i in detail['items'])
 from test_mcp_settlements import seed as settlement_seed,body
 channel=settlement_seed();request=body(channel,history={'created_at':OLD})
 r=call(c,'logistics_settlement_create',{'body':request})
 assert r['status']=='succeeded' and datetime.fromisoformat(r['result']['created_at'])==datetime.fromisoformat(OLD)
 assert call(c,'logistics_settlement_create',{'body':request})==r
 assert read(c,'settlement',r['settlement_id'])['historical']

def test_shipping_three_dates_edit_and_fba_packing_no_inventory_effect():
 c,(_,_,_,ws),_,p,_=seed();before=stock_snapshot()
 pk,request=create_shipping(c,ws[0],p)
 d=call(c,'shipping_plan_detail',{'id':pk});number=d['number']
 assert d['ship_date']=='2023-11-11' and datetime.fromisoformat(d['created_at'])==datetime.fromisoformat(OLD)
 assert d['historical_fba_id']=='FBA-HIST-001'
 assert d['historical'] and all(i['total_plan_difference']==0 for i in d['items'])
 update_times(c,'shipping_plan',pk,created_at='2020-01-01T00:00:00Z',planned_ship_date='2020-01-03',shipped_at='2020-01-04T00:00:00Z')
 d=call(c,'shipping_plan_detail',{'id':pk});assert d['number']==number and d['ship_date']=='2020-01-03'
 with Session.begin() as db:
  task=db.get(ShippingTask,pk);task.items=[{**i,'sku':'HIST-SKU','fnsku':'X000HIST01'} for i in task.items]
 d=call(c,'shipping_plan_detail',{'id':pk})
 packing={'request_id':str(uuid4()),'store':'DemoStoreA','fba_shipment_id':'FBA-HIST-001','plan_revision':d['revision'],'created_at':'2020-01-03T12:00:00+08:00',
          'boxes':[{'weight_kg':2,'length_cm':20,'width_cm':20,'height_cm':20,'items':[{'sku':'HIST-SKU','quantity':10}]}]}
 bad={**packing,'boxes':[{**packing['boxes'][0],'items':[{'sku':'WRONG-SKU','quantity':10}]}]}
 assert 'detail' in call(c,'historical_packing_create',{'body':bad},ok=False)
 result=call(c,'historical_packing_create',{'body':packing});assert result['historical']
 assert call(c,'historical_packing_create',{'body':packing})['replayed']
 assert 'detail' in call(c,'historical_packing_create',{'body':{**packing,'request_id':str(uuid4()),'plan_revision':result['plan_revision']}},ok=False)
 assert 'detail' in call(c,'historical_packing_create',{'body':{**packing,'store':'DemoStoreB'}},ok=False)
 d=call(c,'shipping_plan_detail',{'id':pk});assert d['packing_id']==result['packing_id'] and d['packed']==10 and d['boxes']==1
 update_times(c,'packing_list',result['packing_id'],created_at='2019-12-31T22:00:00Z')
 assert stock_snapshot()==before
 with Session() as db:
  task=db.get(ShippingTask,pk);assert not task.outbound_at and not task.reservations and not task.lock_inventory
  saved=db.get(ShippingPacking,result['packing_id']);assert saved.created_at.year==2019 and saved.content.startswith(b'PK')
  assert db.scalar(select(func.count()).select_from(ShippingPacking).where(ShippingPacking.task_id==pk))==1
  from app.shipping_files import parse_packing
  assert parse_packing(saved.content,task.items,number)['packed']==10

def test_time_validation_permissions_revision_and_original_label_compatibility():
 c,_,_,_,keys=seed();key=keys['DemoStoreA']['purchase_order']
 mark(c,'purchase_order',key);label=read(c,'purchase_order',key)
 request={'code':key,'body':{'historical':True,'revision':label['revision'],'created_at':OLD}}
 updated=call(c,'purchase_order_history_set',request)
 assert call(c,'purchase_order_history_set',request)==updated
 assert 'detail' in call(c,'purchase_order_history_set',{'code':key,'body':{**request['body'],'created_at':'2021-01-01T00:00:00Z'}},ok=False)
 for change in [{'created_at':'2023-01-01T00:00:00'}, {'created_at':OLD,'historical':False},{'shipped_at':OLD}]:
  call(c,'purchase_order_history_set',{'code':key,'body':{'historical':True,'revision':updated['revision'],**change}},ok=False)
 assert 'detail' in call(c,'purchase_order_history_logs',{'code':keys['DemoStoreB']['purchase_order']},ok=False)
 assert 'historical_packing_create' in {t['name'] for t in rpc(c,'tools/list')['result']['tools']}


def test_batch_receipts_same_historical_document_keep_line_revisions_and_latest_time():
 c,(_,_,_,ws),_,p,_=seed()
 rows=[{'product_id':p,'warehouse_id':ws[0],'store':'DemoStoreA','quantity':5,'expected_date':'2023-11-12','unit_cost':'2'} for _ in range(2)]
 created=call(c,'purchase_orders_bulk_create',{'body':{'request_id':str(uuid4()),'history':{'created_at':OLD},'rows':rows}})['orders']
 assert created[0]['number']==created[1]['number']
 receipt={'request_id':str(uuid4()),'orders':[{'id':o['id'],'revision':o['revision'],'quantity':5,'arrived_at':when} for o,when in zip(created,[ARRIVAL,'2023-11-14T10:00:00+08:00'])]}
 result=call(c,'purchase_orders_receive',{'body':receipt});assert result['received_delta']==10
 assert call(c,'purchase_orders_receive',{'body':receipt})['replayed']
 assert read(c,'purchase_order',created[0]['id'])['business_times']['arrived_at'].startswith('2023-11-15')


def test_history_times_change_only_addressed_line_and_keep_receipt_batches():
 c,(_,_,_,ws),_,p,_=seed()
 rows=[{'product_id':p,'warehouse_id':ws[0],'store':'DemoStoreA','quantity':10,'expected_date':'2023-11-12','unit_cost':'2'} for _ in range(2)]
 orders=call(c,'purchase_orders_bulk_create',{'body':{'request_id':str(uuid4()),'history':{'created_at':OLD},'rows':rows}})['orders']
 a,b=orders
 for o,when in [(a,'2023-11-03T10:00:00+08:00'),(b,'2023-11-04T10:00:00+08:00')]:
  call(c,'purchase_orders_receive',{'body':{'request_id':str(uuid4()),'orders':[{'id':o['id'],'revision':o['revision'],'quantity':5,'arrived_at':when}]}})
 with Session() as db:
  row=db.get(PurchaseOrder,a['id']);rev=row.revision
 call(c,'purchase_orders_receive',{'body':{'request_id':str(uuid4()),'orders':[{'id':a['id'],'revision':rev,'quantity':5,'arrived_at':'2023-11-05T10:00:00+08:00'}]}})
 before=stock_snapshot()
 with Session() as db:
  sibling=db.get(PurchaseOrder,b['id']);saved=(sibling.created_at,sibling.arrived_at,sibling.revision)
 label=read(c,'purchase_order',a['id'])
 request={'code':str(a['id']),'body':{'historical':True,'revision':label['revision'],'created_at':'2021-01-01T00:00:00Z','arrived_at':'2021-01-05T00:00:00Z'}}
 changed=call(c,'purchase_order_history_set',request)
 assert call(c,'purchase_order_history_set',request)==changed
 assert changed['line_id']==a['id']
 assert read(c,'purchase_order',b['id'])['business_times']['arrived_at'].startswith('2023-11-04')
 assert stock_snapshot()==before
 with Session() as db:
  sibling=db.get(PurchaseOrder,b['id']);assert (sibling.created_at,sibling.arrived_at,sibling.revision)==saved
  row=db.get(PurchaseOrder,a['id']);assert row.created_at.year==2021 and row.arrived_at.year==2021
  receipts=list(db.scalars(select(PurchaseEvent).where(PurchaseEvent.order_id==a['id'],PurchaseEvent.kind=='received').order_by(PurchaseEvent.id)))
  assert [e.detail['request']['arrived_at'][:10] for e in receipts]==['2023-11-03','2023-11-05']
 # Same desired timestamp on a different line is not mistaken for an order-level replay.
 update_times(c,'purchase_order',b['id'],created_at='2021-01-01T00:00:00Z',arrived_at='2021-01-05T00:00:00Z')
 with Session() as db:assert db.get(PurchaseOrder,b['id']).created_at.year==2021
 data=c.get('/api/procurement/orders',params={'grouped':True}).json()['rows']
 mine={r['id']:r for r in data if r['id'] in [a['id'],b['id']]}
 assert all(r['historical'] and r['arrived_at'].startswith('2021-01-05') for r in mine.values())


def test_arrival_migration_preserves_per_line_original_dates_and_normal_receipts():
 import importlib.util
 from pathlib import Path
 from datetime import timezone
 from sqlalchemy import text
 from alembic.migration import MigrationContext
 from alembic.operations import Operations
 from app.db import engine
 c,_,_,_,keys=seed();pk=int(keys['DemoStoreA']['purchase_order']);normal_pk=int(keys['DemoStoreB']['purchase_order'])
 with Session.begin() as db:
  original=db.get(PurchaseOrder,pk)
  sibling=PurchaseOrder(**{col.name:getattr(original,col.name) for col in PurchaseOrder.__table__.columns if col.name not in ('id','created_at','updated_at')});db.add(sibling);db.flush();sid=sibling.id
  for row,receipt in [(original,'2023-11-03T10:00:00+08:00'),(sibling,None),(db.get(PurchaseOrder,normal_pk),None)]:
   row.received=5
   db.add(PurchaseEvent(request_id=str(uuid4()),order_id=row.id,actor='seed',kind='received',detail={'request':{'arrived_at':receipt} if receipt else {}},created_at=datetime(2026,12,9,tzinfo=timezone.utc)))
  db.add(AccessAudit(actor='seed',action='document_history_label',target='purchase_order:'+original.document_number,detail={'historical':True,'business_times':{'arrived_at':'2023-11-05T10:00:00+08:00'}}))
 path=Path(__file__).resolve().parents[1]/'migrations/versions/0065_purchase_line_arrival.py'
 spec=importlib.util.spec_from_file_location('arrival_migration',path);migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
 with engine.begin() as conn:
  conn.execute(text('ALTER TABLE purchase_orders DROP COLUMN arrived_at'))
  with Operations.context(MigrationContext.configure(conn)):migration.upgrade()
 with Session() as db:
  assert db.get(PurchaseOrder,pk).arrived_at==datetime.fromisoformat('2023-11-03T10:00:00+08:00')
  assert db.get(PurchaseOrder,sid).arrived_at==datetime.fromisoformat('2023-11-05T10:00:00+08:00')
  assert db.get(PurchaseOrder,normal_pk).arrived_at==datetime(2026,12,9,tzinfo=timezone.utc)
