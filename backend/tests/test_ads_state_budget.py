from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
import pytest
from sqlalchemy import select
from app import ads_strategies as rules,ads_strategy_worker as worker
from app.db import Session
from app.models import AdsChange
from app.ads_strategy_models import AdsStrategy,AdsStrategyBinding
from test_advertising import seed,PID,client
from test_ads_workspace import HEAD
from test_ads_improvements import AT,PROFILE

def configuration(op='lt',amount=5,state='ENABLED'):
    return rules.Configuration(windows=[rules.Window(start='08:00',end='23:00',state=state,budget_operator=op,budget_amount=amount)]).model_dump(mode='json')
def objects(op='lt',amount=5,state='ENABLED'):
    return SimpleNamespace(kind='state_budget',enabled=True,deleted=False,config=configuration(op,amount,state)),SimpleNamespace(active=True,field='state',original={'value':'PAUSED'})

@pytest.mark.parametrize('op,budget,expected',[('lt',4.99,True),('lt',5,False),('lt',5.01,False),('gt',5.01,True),('gt',5,False),('gt',4.99,False),('eq',4.99,False),('eq',5,True),('eq',5.01,False),('le',4.99,True),('le',5,True),('le',5.01,False),('ge',4.99,False),('ge',5,True),('ge',5.01,True)])
@pytest.mark.parametrize('state',['ENABLED','PAUSED'])
def test_strict_budget_thresholds(op,budget,expected,state):
    t,b=objects(op,state=state)
    assert worker.desired(t,b,PROFILE,AT,budget=budget)==(state if expected else worker.NO_CHANGE,False)

@pytest.mark.parametrize('budget',[None,True,-1,float('nan'),float('inf'),'5'])
def test_unknown_or_invalid_budget_never_controls_state(budget):
    t,b=objects()
    with pytest.raises(ValueError,match='每日预算'):worker.desired(t,b,PROFILE,AT,budget=budget)

def test_time_timezone_overnight_and_rollback():
    t,b=objects()
    assert worker.desired(t,b,PROFILE,AT.replace(hour=23))==(worker.NO_CHANGE,False)
    t.config['windows'][0].update(start='22:00',end='02:00',weekdays=[4]);t.config['mode']='weekly'
    assert worker.desired(t,b,PROFILE,AT.replace(hour=1),budget=4)==('ENABLED',False)
    assert worker.desired(t,b,PROFILE,AT.replace(hour=3))==(worker.NO_CHANGE,False)
    assert worker.desired(t,b,SimpleNamespace(timezone='Asia/Shanghai'),AT.replace(hour=1))==(worker.NO_CHANGE,False)
    t.enabled=False
    assert worker.desired(t,b,PROFILE,AT)==('PAUSED',True)
    assert worker.budget_window(t,b,PROFILE,AT) is None
    t.enabled=True;t.config['end']='2026-11-20'
    assert worker.desired(t,b,PROFILE,AT)==('PAUSED',True)

@pytest.mark.parametrize('missing',['budget_amount','budget_operator'])
def test_template_requires_condition_per_window(missing):
    c=configuration();c['windows'][0].pop(missing)
    with pytest.raises(ValueError,match='每个时间段'):rules.Template(name='条件',country='UK',kind='state_budget',config=c)

class Remote:
    remote={'campaignId':'1','state':'PAUSED','budget':{'budgetType':'DAILY','budget':4}}
    writes=[];reads=0
    def __init__(self,*a):pass
    def close(self):pass
    def update_one(self,kind,payload,create=False):
        assert kind=='campaign' and set(payload)=={'campaignId','state'}
        self.writes.append(deepcopy(payload));self.remote.update(payload)

def setup(monkeypatch,operator='lt'):
    seed();Remote.remote={'campaignId':'1','state':'PAUSED','budget':{'budgetType':'DAILY','budget':4}};Remote.writes=[];Remote.reads=0
    def read(*a):Remote.reads+=1;return deepcopy(Remote.remote)
    monkeypatch.setattr(rules,'Client',Remote);monkeypatch.setattr(worker,'Client',Remote)
    monkeypatch.setattr(rules,'remote_one',read);monkeypatch.setattr(worker,'remote_one',read)
    r=client.post('/api/advertising/strategies',json={'name':'分时状态-预算','country':'FR','kind':'state_budget','config':configuration(operator)},headers=HEAD)
    assert r.status_code==200,r.text
    tid=r.json()['id']
    options=client.get('/api/advertising/strategy-options',params={'profile_id':PID,'template_id':tid}).json()['rows']
    assert all(r['kind']=='campaign' for r in options)
    r=client.post('/api/advertising/strategies/'+tid+'/apply',json={'profile_id':PID,'entities':[{'kind':'campaign','id':'1'}]},headers=HEAD)
    assert r.status_code==200,r.text
    with Session.begin() as db:
        b=db.scalar(select(AdsStrategyBinding).where(AdsStrategyBinding.template_id==tid));b.next_at=AT
        return tid,b.id

def test_worker_fresh_budget_no_budget_writes_and_cancellation(monkeypatch):
    tid,bid=setup(monkeypatch)
    Remote.remote['budget']['budget']=6
    worker.run_binding(bid,AT)
    assert Remote.writes==[]
    with Session() as db:
        b=db.get(AdsStrategyBinding,bid);assert '预算条件未满足' in b.runtime['message'];assert b.runtime['budget_value']==6
    Remote.remote['budget']['budget']=4
    worker.run_binding(bid,AT+timedelta(minutes=1))
    assert Remote.writes==[{'campaignId':'1','state':'ENABLED'}]
    with Session() as db:
        log=db.scalar(select(AdsChange).where(AdsChange.before['_strategy'].astext==tid));assert log.status=='succeeded';assert '4 EUR' in log.before['_budget_condition']
    reads=Remote.reads
    worker.run_binding(bid,AT+timedelta(minutes=2));assert Remote.reads==reads+1 and len(Remote.writes)==1
    worker.run_binding(bid,AT.replace(hour=23));assert Remote.reads==reads+1
    with Session.begin() as db:
        b=db.get(AdsStrategyBinding,bid);b.active=False;b.next_at=AT+timedelta(days=1)
    worker.run_binding(bid,AT+timedelta(days=1));assert Remote.writes[-1]['state']=='PAUSED'
    assert Remote.remote['budget']['budget']==4

@pytest.mark.parametrize('budget',[{}, {'budgetType':'LIFETIME','budget':4},{'budgetType':'DAILY','budget':None}])
def test_missing_daily_budget_does_not_write(monkeypatch,budget):
    _,bid=setup(monkeypatch);Remote.remote['budget']=budget
    worker.run_binding(bid,AT)
    assert Remote.writes==[]
    with Session() as db:assert db.get(AdsStrategyBinding,bid).runtime['status']=='waiting'


@pytest.mark.parametrize('op,non_matching,label',[('le',5.01,'小于等于'),('ge',4.99,'大于等于')])
def test_worker_applies_inclusive_budget_and_records_condition(monkeypatch,op,non_matching,label):
    tid,bid=setup(monkeypatch,op)
    Remote.remote['budget']['budget']=non_matching
    worker.run_binding(bid,AT)
    assert Remote.writes==[]
    Remote.remote['budget']['budget']=5.00
    worker.run_binding(bid,AT+timedelta(minutes=1))
    assert Remote.writes==[{'campaignId':'1','state':'ENABLED'}]
    with Session() as db:
        log=db.scalar(select(AdsChange).where(AdsChange.before['_strategy'].astext==tid))
        assert label+' 5' in log.before['_budget_condition']
