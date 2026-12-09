"""MCP history annotations must never change inventory or business state."""
from datetime import date
from uuid import uuid4
import pytest
from sqlalchemy import select,func
from app.db import Session
from app.models import LocalProduct,AccessAudit,User
from app.procurement_models import PurchasePlan,PurchaseOrder,PurchaseBatch
from app.shipping_models import ShippingTask,ShippingPacking
from app.operations_models import LogisticsSettlement
from app.warehouse_models import StockLot,StockMovement
from app.access_models import Role
from app.permissions import normalize,token_route
from app.document_tags import ACTION,KINDS
from app.integration_document_tags import TOOLS
from test_rbac_tokens import setup,real_auth
from test_mcp_products import call,rpc,invalid

PERMS=[p+'.operate' for p in set(KINDS.values())]
def seed():
 c,ids,token=setup(PERMS);w=ids[3][0]
 with Session.begin() as db:
  product=LocalProduct(code='HISTORY-P',name='History test',cost_cny=2,primary_supplier='Supplier');db.add(product);db.flush();pid=product.id
  batch=PurchaseBatch(id=str(uuid4()),actor='seed',request={});db.add(batch);db.flush();keys={}
  for store in ['DemoStoreA','DemoStoreB']:
   plan=PurchasePlan(batch_code='PP-HISTORY-'+store,product_id=pid,store=store,country='UK',channel='sea',warehouse_id=w,quantity=10)
   order=PurchaseOrder(batch_id=batch.id,document_number='PO-HISTORY-'+store,product_id=pid,warehouse_id=w,product_code='HISTORY-P',product_name='History test',quantity=10,received=0,unit_cost=2,supplier='Supplier',expected_date=date(2026,11,1),status='waiting',store=store)
   task=ShippingTask(store=store,country='UK',channel='sea',warehouse_id=w,ship_date=date(2026,11,1),items=[],actor='seed',lock_inventory=False)
   settlement=LogisticsSettlement(store=store,shipment_id='FBA-HISTORY-'+store,detail={'total':'25'},actor='seed')
   db.add_all([plan,order,task,settlement]);db.flush()
   packing=ShippingPacking(task_id=task.id,digest='a'*64,filename='history.xlsx',content=b'fixture',detail={},actor='seed');db.add(packing);db.flush();task.packing_id=packing.id
   keys[store]={'purchase_plan':plan.batch_code,'purchase_order':str(order.id),'shipping_plan':str(task.id),'packing_list':str(packing.id),'settlement':str(settlement.id)}
  db.add(StockLot(warehouse_id=w,product_id=pid,quantity=100,locked=0,pending=10,unit_cost=2))
 return c,ids,token,pid,keys

def read(c,kind,key):return call(c,kind+'_history_query',{'keys':str(key)})['rows'][str(key)]
def mark(c,kind,key,value=True,revision=0,ok=True):return call(c,kind+'_history_set',{'code':str(key),'body':{'historical':value,'revision':revision}},ok=ok)
def snapshot():
 with Session() as db:return {m.__tablename__:[tuple(r) for r in db.execute(select(m.__table__).order_by(m.id))] for m in [PurchasePlan,PurchaseOrder,ShippingTask,ShippingPacking,LogisticsSettlement,StockLot,StockMovement]}

def test_all_five_mark_read_clear_retry_and_no_business_side_effects():
 c,_,raw,_,keys=seed();before=snapshot()
 assert {t[0] for t in TOOLS}<={t['name'] for t in rpc(c,'tools/list')['result']['tools']}
 for kind,key in keys['DemoStoreA'].items():
  assert read(c,kind,key)=={'historical':False,'tags':[],'revision':0}
  marked=mark(c,kind,key);assert marked['tags']==['历史'] and marked['historical']
  assert read(c,kind,key)==mark(c,kind,key)==marked
  assert 'detail' in mark(c,kind,key,False,revision=0,ok=False)
  cleared=mark(c,kind,key,False,revision=marked['revision']);assert cleared['tags']==[] and not cleared['historical']
  assert read(c,kind,key)==mark(c,kind,key,False,revision=marked['revision'])==cleared
 assert snapshot()==before
 with Session() as db:
  records=list(db.scalars(select(AccessAudit).where(AccessAudit.action==ACTION)))
  assert len(records)==10 and all(r.actor=='member' and r.detail['source']=='mcp' for r in records)
  assert raw not in str([r.detail for r in records])
 for _,_,_,_,method,path,_ in TOOLS:assert token_route(method,path.replace('{code}','1'))

@pytest.mark.parametrize('kind',list(KINDS))
def test_store_permission_and_read_only_token(kind):
 c,(uid,rid,_,_),_,_,keys=seed();hidden=keys['DemoStoreB'][kind];own=keys['DemoStoreA'][kind]
 assert 'detail' in call(c,kind+'_history_query',{'keys':hidden},ok=False)
 assert 'detail' in mark(c,kind,hidden,ok=False)
 with Session.begin() as db:db.get(Role,rid).permissions=normalize([KINDS[kind]+'.view'])
 names={t['name'] for t in rpc(c,'tools/list')['result']['tools']}
 assert kind+'_history_query' in names and kind+'_history_set' not in names
 assert read(c,kind,own)['tags']==[]
 assert c.post('/api/document-tags/'+kind+'/'+own,json={'historical':True,'revision':0}).status_code==403
 with Session.begin() as db:db.get(User,uid).stores=['DemoStoreB']
 assert 'detail' in call(c,kind+'_history_query',{'keys':own},ok=False)

def test_validation_batch_read_concurrent_retry():
 from concurrent.futures import ThreadPoolExecutor
 c,_,_,_,keys=seed();key=keys['DemoStoreA']['purchase_plan']
 invalid(c,'purchase_plan_history_set',{'code':key,'body':{'historical':'true','revision':0}})
 invalid(c,'purchase_plan_history_set',{'code':key,'body':{'historical':True,'revision':0,'tags':['other']}})
 invalid(c,'purchase_plan_history_set',{'code':key,'body':{'historical':True}})
 assert c.get('/api/document-tags/listing',params={'keys':'1'}).status_code in (403,422)
 with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(lambda _:mark(c,'purchase_plan',key),range(3)))
 assert results[0]==results[1]==results[2]
 with Session() as db:assert db.scalar(select(func.count()).select_from(AccessAudit).where(AccessAudit.action==ACTION))==1
 assert call(c,'purchase_plan_history_query',{'keys':key+','+key})['rows']=={key:results[0]}

def test_normal_creates_and_generated_order_do_not_inherit_history():
 c,(_,_,_,ws),_,pid,_=seed();w=ws[0]
 b={'request_id':str(uuid4()),'product_id':pid,'warehouse_id':w,'store':'DemoStoreA','routes':[{'country':'UK','channel':'sea','quantity':5}]}
 code=call(c,'purchase_plan_create',{'body':b})['batch_code'];assert read(c,'purchase_plan',code)['tags']==[]
 mark(c,'purchase_plan',code)
 plan=call(c,'purchase_plan_detail',{'code':code})['items'][0];selection={'plans':[{'id':plan['id'],'revision':plan['revision']}]}
 preview=call(c,'purchase_plan_order_preview',{'body':selection})
 groups=[{k:g[k] for k in ['product_id','warehouse_id','unit_cost','supplier']}|{'expected_date':'2026-12-10'} for g in preview['groups']]
 orders=call(c,'purchase_plan_generate_orders',{'body':{**selection,'request_id':str(uuid4()),'groups':groups}})['orders']
 for order in orders:assert read(c,'purchase_order',order['id'])['tags']==[]
 second=call(c,'purchase_plan_create',{'body':{**b,'request_id':str(uuid4())}})['batch_code'];assert read(c,'purchase_plan',second)['tags']==[]
 sid=call(c,'shipping_plan_create',{'body':{'request_id':str(uuid4()),'store':'DemoStoreA','country':'UK','channel':'sea','warehouse_id':w,'ship_date':'2026-12-10','items':[{'product_id':pid,'quantity':1}],'lock_inventory':False}})['id']
 assert read(c,'shipping_plan',sid)['tags']==[]

def test_order_shared_label_and_mixed_store_document_denial():
 c,_,_,_,keys=seed();pk=int(keys['DemoStoreA']['purchase_order'])
 with Session.begin() as db:
  original=db.get(PurchaseOrder,pk)
  other=PurchaseOrder(**{col.name:getattr(original,col.name) for col in PurchaseOrder.__table__.columns if col.name not in ('id','created_at','updated_at')});db.add(other);db.flush();other_id=other.id
 result=mark(c,'purchase_order',pk);other_label=read(c,'purchase_order',other_id)
 assert {k:other_label[k] for k in ('historical','tags','revision')}=={k:result[k] for k in ('historical','tags','revision')}
 assert other_label['line_id']==other_id and result['line_id']==pk
 with Session.begin() as db:db.get(PurchaseOrder,other_id).store='DemoStoreB'
 assert 'detail' in call(c,'purchase_order_history_query',{'keys':str(pk)},ok=False)
 assert 'detail' in mark(c,'purchase_order',pk,False,result['revision'],ok=False)
