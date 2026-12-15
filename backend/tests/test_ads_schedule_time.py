from datetime import datetime, timezone
from types import SimpleNamespace
import pytest
from app import ads_strategies as rules, ads_strategy_worker as worker
from test_advertising import client, seed, PID, save_entities
from test_ads_workspace import HEAD

PROFILE=SimpleNamespace(timezone='Europe/London')
def at(value):return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)

def test_short_clock_inputs_normalize_and_errors_are_chinese():
    for start,end in [('18','5'),('18:0','5：00'),('18:00','05:00')]:
        w=rules.Window(start=start,end=end);assert (w.start,w.end)==('18:00','05:00')
    assert rules.Configuration(inventory_time='5').inventory_time=='05:00'
    assert rules.Window(start='0',end='24').end=='24:00'
    for start,end in [('24','5'),('8','25'),('8','5:60'),('08','8:00')]:
        with pytest.raises(ValueError) as exc:rules.Window(start=start,end=end)
        assert 'String should match' not in str(exc.value)
        assert '时间' in str(exc.value)

@pytest.mark.parametrize('kind',['state','state_budget','budget','bid'])
@pytest.mark.parametrize('mode',['daily','weekly','calendar'])
def test_all_schedules_overnight_anchor_start_and_final_day(kind,mode):
    config=rules.Configuration(start='2026-12-04',end='2026-12-04',mode=mode,windows=[rules.Window(start='18',end='5',weekdays=[4],dates=['2026-12-04'],state='ENABLED',budget_operator='lt',budget_amount=5,percent=50)]).model_dump(mode='json')
    t=SimpleNamespace(kind=kind,config=config,enabled=True,deleted=False)
    isstate=kind in ['state','state_budget'];original='PAUSED' if isstate else 10
    b=SimpleNamespace(active=True,field='state' if isstate else 'dailyBudget' if kind=='budget' else 'bid',original={'value':original})
    # The first morning must not inherit an interval that started before activation.
    assert worker.window_at(config,at('2026-12-04T02:00:00')) is None
    for time in ['2026-12-04T18:00:00','2026-12-04T23:59:00','2026-12-05T00:00:00','2026-12-05T04:59:00']:
        assert worker.desired(t,b,PROFILE,at(time),budget=4)==('ENABLED' if isstate else 15,False)
        if kind=='state_budget':assert worker.budget_window(t,b,PROFILE,at(time)) is not None
    assert worker.desired(t,b,PROFILE,at('2026-12-05T05:00:00'),budget=4)==(original,True)
    assert worker.desired(t,b,PROFILE,at('2026-12-03T20:00:00'),budget=4)==(worker.NO_CHANGE,False)

def test_daily_open_close_and_uk_summer_winter():
    c=rules.Configuration(windows=[rules.Window(start='8',end='23')]).model_dump(mode='json')
    t=SimpleNamespace(kind='state',config=c,enabled=True,deleted=False)
    b=SimpleNamespace(active=True,field='state',original={'value':'PAUSED'})
    for stamp,wanted in [('2026-12-04T07:59:00','PAUSED'),('2026-12-04T08:00:00','ENABLED'),('2026-12-04T23:00:00','PAUSED'),('2026-07-04T06:59:00','PAUSED'),('2026-07-04T07:00:00','ENABLED'),('2026-07-04T22:00:00','PAUSED')]:
        assert worker.desired(t,b,PROFILE,at(stamp))==(wanted,False)

def test_week_end_and_calendar_next_date_overlap_rejected():
    for mode,anchors in [('weekly',{'weekdays':[6]}),('calendar',{'dates':['2026-12-31']})]:
        other={'weekdays':[0]} if mode=='weekly' else {'dates':['2027-01-01']}
        with pytest.raises(ValueError,match='重叠'):
            rules.Template(name='重叠',country='UK',kind='state',config={'mode':mode,'windows':[{'start':'23','end':'2',**anchors},{'start':'1','end':'3',**other}]})
    c=rules.Configuration(mode='weekly',windows=[rules.Window(start='23',end='2',weekdays=[6])]).model_dump(mode='json')
    assert worker.window_at(c,at('2026-12-07T01:00:00'))
    assert worker.window_at(c,at('2026-12-08T01:00:00')) is None

def test_save_short_overnight_and_bid_includes_manual_product_targets():
    seed();save_entities(PID,'target',[{'targetId':'manual-product','campaignId':'1','adGroupId':'3','state':'ENABLED','expressionType':'MANUAL','expression':[{'type':'ASIN_SAME_AS','value':'B0TEST0003'}],'bid':.5}])
    r=client.post('/api/advertising/strategies',json={'name':'分时竞价','country':'FR','kind':'bid','config':{'windows':[{'start':'18','end':'5'}]}},headers=HEAD)
    assert r.status_code==200,r.text
    assert r.json()['config']['windows'][0]['end']=='05:00'
    options=client.get('/api/advertising/strategy-options',params={'profile_id':PID,'template_id':r.json()['id']}).json()['rows']
    assert any(row['id']=='manual-product' and row['daily_budget']==5 and row['current_bid']==.5 for row in options)
    invalid=client.post('/api/advertising/strategies',json={'name':'错误','country':'FR','kind':'state','config':{'windows':[{'start':'18','end':'25'}]}},headers=HEAD)
    assert invalid.status_code==422 and '请输入有效时间' in invalid.text and 'String should match' not in invalid.text
