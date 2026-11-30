from datetime import timedelta
from sqlalchemy import select
from app import ads_strategy_worker as worker,auth
from app.ads_client import AdsError
from app.db import Session
from app.models import AdsChange,AdsProfile
from app.ads_strategy_models import AdsStrategy,AdsStrategyBinding
from test_ads_improvements import setup_worker,Remote,AT,PID,config
from test_advertising import client
from conftest import business_reader

def logs(**params):return client.get('/api/advertising/strategies/t/logs',params=params)

def test_execution_history_survives_rename_unbinding_and_covers_rollback(monkeypatch):
 setup_worker(monkeypatch)
 original=Remote.update_one
 def update(self,*args,**kwargs):
  with Session() as db:
   record=db.scalar(select(AdsChange).where(AdsChange.status=='sending'))
   assert record and record.before['_strategy']=='t' and record.before['_binding']=='b'
  return original(self,*args,**kwargs)
 monkeypatch.setattr(Remote,'update_one',update)
 worker.run_binding('b',AT);worker.run_binding('b',AT+timedelta(minutes=2))
 assert logs().json()['total']==1  # unchanged minute checks do not flood history
 with Session.begin() as db:
  t=db.get(AdsStrategy,'t');t.name='改名后';t.enabled=False
 worker.run_binding('b',AT+timedelta(minutes=4))
 with Session.begin() as db:db.get(AdsStrategyBinding,'b').active=False
 response=logs();assert response.status_code==200,response.text
 data=response.json();assert data['total']==2
 first,second=data['rows'];assert first['action']=='rollback' and first['changes']=={'bid':1.0}
 assert second['created_at'] and second['status']=='succeeded'
 assert second['changes']=={'bid':.8} and second['before']=={'bid':1}
 assert second['timezone']=='Europe/Paris' and second['name']=='bag'
 assert logs(page=1,page_size=1).json()['rows'][0]['id']==first['id']
 assert logs(page=2,page_size=1).json()['rows'][0]['id']==second['id']
 assert logs(status='failed').json()['total']==0
 assert logs(status='invalid').status_code==422
 assert logs(page=0).status_code==422
 assert logs(campaign_id='other').json()['total']==0
 assert logs(profile_id=PID,adgroup_id='3').json()['total']==2

def test_execution_before_submission_failure_is_persisted(monkeypatch):
 setup_worker(monkeypatch)
 def unavailable(*a):raise AdsError('模拟读取失败')
 monkeypatch.setattr(Remote,'list',unavailable)
 worker.run_binding('b',AT)
 result=logs(status='failed').json();assert result['total']==1
 record=result['rows'][0];assert record['error']=='模拟读取失败' and record['changes']=={} and record['action']=='check'
 assert Remote.calls==[]
 with Session() as db:assert db.get(AdsStrategyBinding,'b').runtime['status']=='waiting'

def test_external_conflict_and_unknown_result_are_not_reported_as_success(monkeypatch):
 setup_worker(monkeypatch);Remote.unknown=True;worker.run_binding('b',AT)
 first=logs().json()['rows'][0];assert first['status']=='unknown'
 Remote.value=.8;worker.run_binding('b',AT+timedelta(hours=2))
 recovered=logs().json();assert recovered['total']==1 and recovered['rows'][0]['status']=='succeeded'
 assert recovered['rows'][0]['id']==first['id'] and recovered['rows'][0]['created_at']==first['created_at']
 Remote.unknown=False;Remote.value=.5;worker.run_binding('b',AT.replace(hour=23))
 failed=logs(status='failed').json();assert failed['total']==1 and '人工或其他规则修改' in failed['rows'][0]['error']
 assert len(Remote.calls)==1

def test_strategy_logs_scoped_to_allowed_stores_and_log_permission(monkeypatch):
 setup_worker(monkeypatch);worker.run_binding('b',AT)
 with Session.begin() as db:
  db.add(AdsProfile(id='other',account='DemoStoreA',country='UK',currency='GBP',timezone='Europe/London',data={}))
  db.add(AdsStrategy(id='unrelated',owner='another',name='相同名称',country='UK',kind='bid',config=config()))
  db.flush()
  db.add(AdsChange(id='legacy',profile_id='other',kind='keyword',entity_id='x',actor='策略:旧名称',status='failed',before={'_strategy':'t','_name':'历史关键词','bid':1},changes={'bid':2},error='历史失败',created_at=AT,updated_at=AT))
  db.add(AdsChange(id='different-template',profile_id='other',kind='keyword',entity_id='y',actor='策略:旧名称',status='failed',before={'_strategy':'unrelated'},changes={},created_at=AT,updated_at=AT))
 monkeypatch.setattr(auth,'resolve_session',lambda r:{**business_reader(),'username':'reader','id':1,'is_admin':False,'stores':['DemoStoreA']})
 result=logs();assert result.status_code==200,result.text
 assert result.json()['total']==1 and result.json()['rows'][0]['id']=='legacy'
 assert logs(profile_id=PID).status_code in (403,404)
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'permissions':['advertising.view'],'username':'reader','id':1,'is_admin':False,'stores':['DemoStoreA']})
 assert logs().status_code==403
