from datetime import datetime,timezone,timedelta
from app import ads_current_cards as cards,auth
from app.db import Session
from app.models import AdsDay,AdsEntity
from test_advertising import seed,PID,client
from test_ads_live import Cache
import pytest

@pytest.fixture
def setup(monkeypatch):
    seed();cache=Cache();monkeypatch.setattr(cards,'redis',cache)
    stamp=datetime(2026,12,8,23,30,tzinfo=timezone.utc)
    monkeypatch.setattr(cards,'now',lambda:stamp)
    calls=[]
    class Fake:
        def __init__(self,p,fast_read=False):assert p==PID and fast_read
        def list(self,kind,filters):
            calls.append((kind,filters))
            return [{'campaignId':'1','state':'ENABLED','name':'Example campaign','budget':{'budget':10},'extendedData':{'servingStatus':'OUT_OF_BUDGET'}}]
        def close(self):pass
    monkeypatch.setattr(cards,'Client',Fake)
    return calls,cache

def request(**kw):
    return client.post('/api/advertising/campaign-current',headers={'X-ERP-Client':'mobile'},json={'profile_id':PID,'campaign_ids':['1'],**kw})

def test_visible_campaign_read_does_not_wait_for_groups_or_reports(setup):
    calls,cache=setup
    with Session.begin() as db:
        e=db.get(AdsEntity,(PID,'campaign','1'));e.synced_at=datetime(2026,1,1,tzinfo=timezone.utc);e.state='PAUSED'
        # Europe/Paris is already Dec 9. Yesterday's report must never be today's spend.
        db.add(AdsDay(profile_id=PID,level='campaign',day=datetime(2026,12,8).date(),rows=[{'campaignId':'1','cost':99}]))
    r=request();assert r.status_code==200,r.text
    data=r.json();row=data['rows'][0]
    assert data['status']=='succeeded' and row['state']=='ENABLED' and row['servingStatus']=='OUT_OF_BUDGET'
    assert row['today_spend'] is None and row['spend_date']=='2026-12-09'
    assert calls==[('campaign',{'campaignIdFilter':{'include':['1']}})]
    assert request().json()['status']=='succeeded' and len(calls)==1
    assert request(force=True).json()['status']=='succeeded' and len(calls)==1
    with Session.begin() as db:
        db.add(AdsDay(profile_id=PID,level='campaign',day=datetime(2026,12,9).date(),rows=[{'campaignId':'1','cost':3},{'campaignId':'1','cost':4},{'campaignId':'2','cost':100}]))
    row=request().json()['rows'][0]
    assert row['today_spend']==7 and row['spend_updated_at']

def test_read_failure_keeps_cached_values_and_warns(setup,monkeypatch):
    def fail(*args):raise RuntimeError('private diagnostic')
    monkeypatch.setattr(cards,'Client',fail)
    data=request().json()
    assert data['status']=='failed' and data['rows'][0]['budget']==5
    assert 'private' not in str(data)

def test_campaign_snapshot_authorization_and_request_limit(setup,monkeypatch):
    assert request(campaign_ids=[]).status_code==422
    assert request(campaign_ids=[str(i) for i in range(51)]).status_code==422
    monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':5,'username':'reader','is_admin':False,'stores':['DemoStoreD'],'permissions':['advertising.view']})
    assert request().status_code==200
    monkeypatch.setattr(auth,'resolve_session',lambda r:{'id':5,'username':'other','is_admin':True,'stores':['DemoStoreA']})
    assert request().status_code==404
    assert len(setup[0])==1

def test_newer_local_changes_are_not_overwritten(setup):
    with Session.begin() as db:
        e=db.get(AdsEntity,(PID,'campaign','1'));e.synced_at=datetime(2027,1,1,tzinfo=timezone.utc);e.state='PAUSED'
    assert request().json()['rows'][0]['state']=='PAUSED'


def test_fast_refresh_read_has_no_multi_minute_retries(monkeypatch):
    from app.ads_client import Client,AdsError
    import requests
    c=Client.__new__(Client);c.fast_read=True;c.endpoint='https://ads.example';c.profile='test';c.credentials={'client_id':'test'};c.token=lambda:'test'
    calls=[]
    class FakeSession:
        def request(self,*args,**kwargs):calls.append(kwargs);raise requests.Timeout()
    c.session=FakeSession()
    with pytest.raises(AdsError):c.request('POST','/sp/campaigns/list',{})
    assert len(calls)==1 and calls[0]['timeout']==(5,10)


def test_today_report_is_campaign_only_and_deduplicated(setup):
    from app.models import AdsSync
    from sqlalchemy import select
    request();request()
    with Session() as db:
        jobs=list(db.scalars(select(AdsSync)))
        assert len(jobs)==1
        j=jobs[0]
        assert j.phase=='reports' and j.data['plans']==[{'level':'campaign','start':'2026-12-09','end':'2026-12-09'}]
        assert j.data['mobile_today_spend'] and j.status=='queued'
    assert request().json()['rows'][0]['spend_status']=='updating'


def test_list_contains_cached_today_spend_without_live_refresh(setup,monkeypatch):
    from app import ads_today_spend
    from app.models import AdsSync
    from sqlalchemy import select
    monkeypatch.setattr(ads_today_spend,'now',cards.now)
    with Session.begin() as db:
        db.add(AdsDay(profile_id=PID,level='campaign',day=datetime(2026,12,9).date(),rows=[{'campaignId':'1','cost':4.5}],fetched_at=cards.now()))
    r=client.get('/api/advertising/workspace',params={'profile_id':PID,'level':'campaign','start':'2026-12-01','end':'2026-12-07'})
    assert r.status_code==200,r.text
    row=next(x for x in r.json()['rows'] if x['id']=='1')
    assert row['today_spend']==4.5 and row['spend_status']=='available'
    assert not setup[0] # no Amazon metadata read needed for the initial list
    request()
    with Session() as db:assert db.scalar(select(AdsSync.id)) is None


def test_spend_failure_backoff_and_existing_report_job(setup):
    from app.models import AdsSync
    from sqlalchemy import select
    request()
    with Session.begin() as db:
        job=db.scalar(select(AdsSync));job.status='failed'
    assert request().json()['rows'][0]['spend_status']=='failed'
    with Session() as db:assert len(list(db.scalars(select(AdsSync))))==1
