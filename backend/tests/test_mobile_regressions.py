"""Mobile chart date alignment and stale bid regressions; no live Amazon calls."""
from datetime import datetime,timezone
from app import mobile
from test_mobile_business import client,order
from test_ads_direct_bids import setup,item,status
from app.db import Session
from app.models import AdsChange,AdsEntity
import uuid
import pytest

@pytest.mark.parametrize('period',['7','14','30'])
@pytest.mark.parametrize('comparison',['current','previous','year'])
def test_rolling_trend_keeps_local_day_count_at_timezone_boundary(monkeypatch,period,comparison):
    monkeypatch.setattr(mobile,'now',lambda:datetime(2026,12,8,23,30,tzinfo=timezone.utc))
    # At this instant DE is already Dec 9, UK is still Dec 8.
    order(market='DE',stamp='2026-12-08T12:00:00+00:00',units=3)
    order(market='UK',stamp='2026-12-07T12:00:00+00:00',units=4)
    for markets,aligned in [('DE,UK',True),('DE',False)]:
        r=client.get('/api/mobile/sales',params={'stores':'DemoStoreA','markets':markets,'period':period,'comparison':comparison,'include_ranking':'false'})
        assert r.status_code==200,r.text
        data=r.json();points=data['trend']
        assert len(points)==int(period)
        assert len({p['date'] for p in points})==int(period)
        assert sum(p['units'] for p in points)==data['units']
        assert sum(p['orders'] for p in points)==data['orders']
        assert data['trend_local_aligned']==aligned
        if comparison=='current':assert points[-1]['units']==(7 if aligned else 3)
    custom=client.get('/api/mobile/sales',params={'stores':'DemoStoreA','markets':'DE,UK','period':'custom','start':'2026-12-01','end':'2026-12-08','include_ranking':'false'}).json()
    assert len(custom['trend'])==8 and not custom['trend_local_aligned']

@pytest.mark.parametrize('new_bid',[.3,.4])
def test_mobile_stale_bid_is_queued_and_reconciled_with_audit(monkeypatch,new_bid):
    queued,reads,writes=setup(monkeypatch)
    body={'request_id':str(uuid.uuid4()),'items':[item(changes={'bid':new_bid})]}
    r=client.post('/api/advertising/edit/bulk-bid-submit',headers={'X-ERP-Client':'mobile'},json=body)
    assert r.status_code==200,r.text
    assert not reads and not writes
    fn,args=queued[0];fn(*args)
    result=status(body);child=result['items'][0]
    assert result['status']=='succeeded'
    assert child['before_value']==.4 and child['after_value']==new_bid
    assert len(writes)==(0 if new_bid==.4 else 1)
    if new_bid==.4:assert '无须修改' in child['message']
    with Session() as db:
        change=db.get(AdsChange,child['id'])
        assert change.before['_source']=='mobile'
        assert db.get(AdsEntity,(child['profile_id'],'keyword','0')).data['bid']==new_bid


def test_today_and_yesterday_are_grouped_by_local_hour(monkeypatch):
    monkeypatch.setattr(mobile,'now',lambda:datetime(2026,12,10,9,30,tzinfo=timezone.utc))
    order(market='DE',stamp='2026-12-10T08:15:00+00:00',units=3)
    order(market='DE',stamp='2026-12-09T08:15:00+00:00',units=4)
    args={'stores':'DemoStoreA','markets':'DE','period':'today','include_ranking':'false','include_hourly':'true'}
    today=client.get('/api/mobile/sales',params=args).json()['hourly']
    yesterday=client.get('/api/mobile/sales',params={**args,'comparison':'previous'}).json()['hourly']
    assert len(today)==len(yesterday)==24
    assert today[9]['units']==3 and yesterday[9]['units']==4
    assert today[11]['units'] is None and yesterday[11]['units']==0
