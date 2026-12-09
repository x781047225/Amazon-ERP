from datetime import datetime,timedelta,timezone,date
from decimal import Decimal
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app import auth,logistics,dashboard_financials as home
from app.db import Session
from app.models import ExchangeRate
from app.operations_models import LogisticsSettlement,LogisticsChannel
from test_operations_hub import shipment,post,client
from conftest import business_reader

AT=datetime(2026,11,24,16,5,tzinfo=timezone.utc)

def setup():
 shipment()
 channel=post('/logistics/channels',{'name':'货代','country':'DE','channel':'海运','price':5}).json()['id']
 b=dict(store='DemoStoreA',shipment_id='FBA-TEST',channel_id=channel,date='2026-11-01',charge_weight=20,unit_price=5,surcharge=3,clearance_fee=4,declaration_fee=5,miscellaneous=6,total_override=99)
 r=post('/logistics/settlements',b);assert r.status_code==200,r.text
 return r.json(),b

def test_weight_settlement_actor_time_and_repeat(monkeypatch):
 row,b=setup();assert row['status']=='unsettled' and row['settled_at'] is None and row['actual_charge_weight'] is None
 assert row['total']=='99'
 monkeypatch.setattr(logistics,'now',lambda:AT)
 payload=dict(b,revision=row['revision'],actual_charge_weight=25)
 r=post(f"/logistics/settlements/{row['id']}/settle",payload);assert r.status_code==200,r.text
 settled=r.json();assert settled['status']=='settled' and Decimal(settled['total'])==143
 assert settled['charge_weight']=='20' and Decimal(settled['actual_charge_weight'])==25
 assert settled['settled_by']=='test-admin' and datetime.fromisoformat(settled['settled_at'])==AT
 assert settled['total_override'] is None
 assert post(f"/logistics/settlements/{row['id']}/settle",payload).status_code==409
 assert post(f"/logistics/settlements/{row['id']}",dict(b,revision=row['revision'])).status_code==409
 # Later corrections use actual weight and preserve original completion identity/time.
 monkeypatch.setattr(logistics,'now',lambda:AT+timedelta(days=1))
 r=post(f"/logistics/settlements/{row['id']}",dict(b,revision=settled['revision'],actual_charge_weight=26,total_override=1))
 assert r.status_code==200,r.text
 assert Decimal(r.json()['total'])==148 and r.json()['settled_at']==settled['settled_at'] and r.json()['settled_by']==settled['settled_by']


def test_validation_access_and_no_implicit_settlement(monkeypatch):
 row,b=setup();url=f"/logistics/settlements/{row['id']}/settle"
 assert post('/logistics/settlements/0/settle',dict(b,revision=1,actual_charge_weight=24)).status_code==404
 assert post(url,dict(b,revision=1)).status_code==422
 assert post(url,dict(b,revision=1,actual_charge_weight=0)).status_code==422
 assert post(url,dict(b,revision=1,actual_charge_weight=-1)).status_code==422
 r=post(f"/logistics/settlements/{row['id']}",dict(b,revision=1,actual_charge_weight=24));assert r.json()['status']=='unsettled'
 monkeypatch.setattr(auth,'resolve_session',lambda r:{**business_reader([]),'username':'readonly','id':3,'is_admin':False,'stores':['DemoStoreA']})
 assert post(url,dict(b,revision=2,actual_charge_weight=24)).status_code==403
 monkeypatch.setattr(auth,'resolve_session',lambda r:{**business_reader(['logistics.settlements.operate']),'username':'operator','id':3,'is_admin':False,'stores':['DemoStoreB']})
 assert post(url,dict(b,revision=2,actual_charge_weight=24)).status_code==403
 assert client.get('/api/logistics/settlements').json()['rows']==[]
 monkeypatch.setattr(auth,'resolve_session',lambda r:{**business_reader(['logistics.settlements.operate']),'username':'operator','id':3,'is_admin':False,'stores':['DemoStoreA']})
 r=post(url,dict(b,revision=2,actual_charge_weight=24));assert r.status_code==200,r.text
 assert r.json()['settled_by']=='operator'


def test_home_freight_uses_settlement_time_status_store_currency_and_country():
 with Session.begin() as db:
  db.add(ExchangeRate(source='ECB',rate_date='2026-11-24',rates={'EUR':'1','CNY':'8','GBP':'.8'}))
  for sid,store,status,when,country,total,currency in [
   ('yes','DemoStoreA','settled',AT,'DE','800','CNY'),
   ('uk','DemoStoreA','settled',AT,'UK','80','GBP'),
   ('pending','DemoStoreA','unsettled',None,'DE','999','CNY'),
   ('yesterday','DemoStoreA','settled',AT-timedelta(minutes=6),'DE','999','CNY'),
   ('future','DemoStoreA','settled',AT+timedelta(days=1),'DE','999','CNY'),
   ('other','DemoStoreB','settled',AT,'DE','999','CNY')]:
   db.add(LogisticsSettlement(store=store,shipment_id=sid,status=status,settled_at=when,settled_by='test' if when else None,actual_charge_weight=10 if when else None,actor='test',detail={'total':total,'channel':{'currency':currency,'country':country},'date':'2020-01-01'}))
 with Session() as db:
  all=home.calculate(db,'DemoStoreA','',date(2026,11,25),date(2026,11,25),'EUR',AT+timedelta(hours=1))
  de=home.calculate(db,'DemoStoreA','DE',date(2026,11,25),date(2026,11,25),'EUR',AT+timedelta(hours=1))
 assert all['summary']['freight']=='200.00' and all['summary']['gross_profit']=='-200.00'
 assert de['summary']['freight']=='100.00' and de['summary']['settlement_profit']=='0.00'
 assert de['composition']['expense']['rows']==[{'label':'头程成本','amount':'-100.00','percent':'100'}]
 assert de['points'][0]['freight']=='100.00'


def test_missing_freight_fx_does_not_invalidate_settlement_profit():
 with Session.begin() as db:db.add(LogisticsSettlement(store='DemoStoreA',shipment_id='unknown',status='settled',settled_at=AT,actual_charge_weight=1,actor='test',detail={'total':'12','channel':{'currency':'ZZZ','country':'DE'}}))
 with Session() as db:d=home.calculate(db,'DemoStoreA','',date(2026,11,25),date(2026,11,25),'EUR',AT+timedelta(hours=1))
 assert d['summary']['gross_profit'] is None and d['summary']['settlement_profit']=='0.00' and d['summary']['unknown_freight']==1


def test_extra_name_fee_negative_other_fee_save_settle_and_audit():
 from app.models import AccessAudit
 row,b=setup();assert row['extra_product_name_fee']=='0'
 payload=dict(b,revision=row['revision'],extra_product_name_fee='30.25',miscellaneous='-20.50',total_override=None)
 edited=post(f"/logistics/settlements/{row['id']}",payload)
 assert edited.status_code==200,edited.text
 detail=edited.json();assert detail['total']=='121.75' and detail['computed_total']=='121.75'
 listed=client.get('/api/logistics/settlements').json()['rows'][0]
 assert listed['extra_product_name_fee']=='30.25' and listed['miscellaneous']=='-20.50'
 settled=post(f"/logistics/settlements/{row['id']}/settle",dict(payload,revision=detail['revision'],actual_charge_weight=25,total_override=999))
 assert settled.status_code==200,settled.text
 assert settled.json()['total']=='146.75' and settled.json()['total_override'] is None
 with Session() as db:
  stored=db.get(LogisticsSettlement,row['id'])
  event=db.scalar(select(AccessAudit).where(AccessAudit.action=='logistics_settlement_complete').order_by(AccessAudit.id.desc()))
  assert stored.detail['extra_product_name_fee']=='30.25' and stored.detail['miscellaneous']=='-20.50'
  assert event.detail['total']=='146.75' and event.detail['miscellaneous']=='-20.50'
 # Updating an already settled record also retains signed fees and actual weight.
 changed=post(f"/logistics/settlements/{row['id']}",dict(payload,revision=settled.json()['revision'],actual_charge_weight=25,miscellaneous='-25.50'))
 assert changed.status_code==200 and changed.json()['total']=='141.75'


def test_fee_validation_and_legacy_record_default():
 row,b=setup()
 with Session.begin() as db:
  stored=db.get(LogisticsSettlement,row['id']);stored.detail={k:v for k,v in stored.detail.items() if k!='extra_product_name_fee'}
 legacy=client.get('/api/logistics/settlements').json()['rows'][0]
 assert legacy['extra_product_name_fee']=='0' and legacy['miscellaneous']=='6' and legacy['total']=='99'
 for field,value in [('extra_product_name_fee','-1'),('surcharge','-1'),('miscellaneous','-1.234'),('miscellaneous','NaN')]:
  response=post(f"/logistics/settlements/{row['id']}",dict(b,revision=1,**{field:value}))
  assert response.status_code==422,response.text
 # A credit larger than the other fees is still preserved as a signed amount.
 response=post(f"/logistics/settlements/{row['id']}",dict(b,revision=1,miscellaneous='-150',total_override=None))
 assert response.status_code==200 and response.json()['total']=='-38.00'


def test_duty_fee_total_settlement_audit_and_legacy_default():
 row,b=setup()
 assert row['duty_fee']=='0'
 payload=dict(b,revision=row['revision'],duty_fee='12.50',total_override=None)
 edited=post(f"/logistics/settlements/{row['id']}",payload)
 assert edited.status_code==200,edited.text
 assert edited.json()['total']=='130.50'
 listed=client.get('/api/logistics/settlements').json()['rows'][0]
 assert listed['duty_fee']=='12.50'
 settled=post(f"/logistics/settlements/{row['id']}/settle",dict(payload,revision=edited.json()['revision'],actual_charge_weight=25,total_override=999))
 assert settled.status_code==200,settled.text
 assert settled.json()['total']=='155.50' and settled.json()['duty_fee']=='12.50'
 logs=client.get('/api/logistics/settlements/audit/logs').json()['rows']
 assert any(c['field']=='Duty 关税' and c['after']=='12.50' for e in logs for c in e['changes'])
 for value in ('-1','1.234','NaN'):
  assert post(f"/logistics/settlements/{row['id']}",dict(payload,revision=settled.json()['revision'],duty_fee=value)).status_code==422
 with Session.begin() as db:
  stored=db.get(LogisticsSettlement,row['id']);stored.detail={k:v for k,v in stored.detail.items() if k!='duty_fee'}
 legacy=client.get('/api/logistics/settlements').json()['rows'][0]
 assert legacy['duty_fee']=='0' and legacy['total']=='155.50'


def test_creator_is_distinct_from_settler_and_survives_edits(monkeypatch):
 row,b=setup();assert row['created_by']=='test-admin' and row['settled_by'] is None
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':2,'username':'finance-user','is_admin':True,'stores':['DemoStoreA']})
 settled=post(f"/logistics/settlements/{row['id']}/settle",dict(b,revision=row['revision'],actual_charge_weight=25)).json()
 assert settled['created_by']=='test-admin' and settled['settled_by']=='finance-user'
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':3,'username':'editor-user','is_admin':True,'stores':['DemoStoreA']})
 changed=post(f"/logistics/settlements/{row['id']}",dict(b,revision=settled['revision'],actual_charge_weight=26)).json()
 assert changed['created_by']=='test-admin' and changed['settled_by']=='finance-user'
 listed=client.get('/api/logistics/settlements').json()['rows'][0]
 detail=client.get(f"/api/logistics/settlements/{row['id']}").json()
 assert all(r['created_by']=='test-admin' and r['settled_by']=='finance-user' for r in (listed,detail))
 with Session() as db:assert db.get(LogisticsSettlement,row['id']).actor=='test-admin'
