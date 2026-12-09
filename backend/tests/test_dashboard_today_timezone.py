"""Today follows each marketplace midnight, including when Beijing is already tomorrow."""
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient
from app.main import app
from app.db import Session
from app.models import Order
from app import dashboard_financials as home
from test_finance_records import tx,payload
import pytest

@pytest.fixture
def clock(monkeypatch):
    at=datetime(2026,12,2,17,tzinfo=timezone.utc)
    monkeypatch.setattr(home,'now',lambda:at)
    monkeypatch.setattr(home,'estimate_orders',lambda db,orders,items,queue:{o.id:{'display_amount':'10','display_currency':'EUR','gross_profit':'2','amount_estimated':o.status=='PENDING'} for o in orders})
    monkeypatch.setattr(home,'enrich',lambda db,rows,categories,fx:{r.id:{'purchase_cost':'10' if categories[r.id]=='sales' else '0','freight_cost':'0','cost_estimated':False,'settlement_gross_profit':'-4','refund_estimated':False} for r in rows})
    home.invalidate_cache()
    yield at
    home.invalidate_cache()

def add_order(db,name,market,stamp,qty=1,status='SHIPPED',store='DemoStoreA'):
    db.add(Order(store=store,order_id=name,marketplace=market,purchased_at=stamp,updated_at=stamp,status=status,quantity=qty,currency='EUR',amount=10))

def get(market='',**params):
    r=TestClient(app).get('/api/dashboard/financials',params={'store':'DemoStoreA','period':'today','marketplace':market,**params})
    assert r.status_code==200,r.text
    return r.json()

def test_beijing_midnight_does_not_discard_market_morning_orders(clock):
    mid=clock.replace(hour=0)
    with Session.begin() as db:
        add_order(db,'uk-first','UK',mid,1,'PENDING')
        add_order(db,'de-first','DE',mid-timedelta(hours=1),2)
        add_order(db,'ie-afternoon','IE',clock-timedelta(minutes=1),3)
        add_order(db,'uk-prior','UK',mid-timedelta(seconds=1),50)
        add_order(db,'de-prior','DE',mid-timedelta(hours=1,seconds=1),60)
        add_order(db,'future','UK',clock,70)
        add_order(db,'cancelled','UK',mid,80,'CANCELLED')
        add_order(db,'other-store','UK',mid,90,store='DemoStoreB')
        tx(db,'sale',amount=80,data=payload(sales=80),posted_at=mid,marketplace='UK')
        tx(db,'ad','AdvertisingFee',amount=-2,posted_at=mid,marketplace='UK')
        tx(db,'storage','StorageFee',amount=-3,posted_at=mid-timedelta(hours=1),marketplace='DE')
        tx(db,'refund','Refund',amount=-4,posted_at=mid,marketplace='IE')
        tx(db,'prior','StorageFee',amount=-100,posted_at=mid-timedelta(hours=1,seconds=1),marketplace='DE')
        tx(db,'future','StorageFee',amount=-200,posted_at=clock)
        tx(db,'deferred','StorageFee',amount=-300,posted_at=mid,status='DEFERRED')
    d=get();s=d['summary']
    assert d['start']==d['end']=='2026-12-02' and d['date_timezone']=='market_local'
    assert (s['orders'],s['units'],s['sales'],s['estimated_profit'])==(3,6,'30.00','6.00')
    assert s['settlement_profit']=='75.00' and s['gross_profit']=='61.00'
    assert s['estimated_sales']==1
    assert [(m,get(m)['summary']['units']) for m in ('UK','DE','IE')]==[('UK',1),('DE',2),('IE',3)]
    assert get(period='custom',start='2026-12-03',end='2026-12-03')['summary']['units']==0
    assert get()['summary']['units']==6

@pytest.mark.parametrize('at',[datetime(2026,12,2,23,30,tzinfo=timezone.utc),datetime(2026,7,2,22,30,tzinfo=timezone.utc)])
def test_each_market_keeps_own_date_across_midnight_and_dst(clock,monkeypatch,at):
    monkeypatch.setattr(home,'now',lambda:at)
    starts,_=home.boundaries(at,'today')
    with Session.begin() as db:
        for i,m in enumerate(('UK','DE','IE','AE','SA'),1):
            add_order(db,m+'first',m,starts[m],i)
            add_order(db,m+'prior',m,starts[m]-timedelta(seconds=1),100)
            tx(db,m+'storage','StorageFee',amount=-i,posted_at=starts[m],marketplace=m)
            tx(db,m+'prior-fee','StorageFee',amount=-100,posted_at=starts[m]-timedelta(seconds=1),marketplace=m)
    d=get()
    assert d['summary']['units']==15 and d['summary']['settlement_profit']=='-15.00'
    assert len(d['points'])==2 and sum(p['units'] for p in d['points'])==15
    windows={w['marketplace']:w for w in d['date_windows']}
    assert windows['UK']['date']!=windows['DE']['date']
    assert windows['UK']['date']==windows['IE']['date']
    for i,m in enumerate(('UK','DE','IE','AE','SA'),1):
        single=get(m)
        assert single['summary']['units']==i
        assert single['start']==single['end']==str(at.astimezone(ZoneInfo(home.ZONES[m])).date())
        assert len(single['date_windows'])==1

def test_cache_changes_when_only_one_market_crosses_midnight(clock,monkeypatch):
    before=clock.replace(hour=22,minute=59,second=59)
    with Session.begin() as db:
        add_order(db,'old-DE','DE',before-timedelta(minutes=1),10)
        add_order(db,'new-DE','DE',before+timedelta(seconds=1),2)
        add_order(db,'UK','UK',before-timedelta(minutes=1),3)
    monkeypatch.setattr(home,'now',lambda:before)
    assert get()['summary']['units']==13
    monkeypatch.setattr(home,'now',lambda:before+timedelta(seconds=2))
    assert get()['summary']['units']==5
    assert get('UK')['summary']['units']==3

def test_today_and_same_custom_dates_do_not_share_cache(clock,monkeypatch):
    at=clock.replace(hour=23,minute=30);monkeypatch.setattr(home,'now',lambda:at)
    with Session.begin() as db:
        add_order(db,'DE-yesterday','DE',at.replace(hour=12),50)
        add_order(db,'DE-today','DE',at.replace(hour=23,minute=0),2)
        add_order(db,'UK-today','UK',at.replace(hour=12),3)
    assert get()['summary']['units']==5
    assert get(period='custom',start='2026-12-02',end='2026-12-03')['summary']['units']==55
    assert get()['summary']['units']==5

@pytest.mark.parametrize('at,hours',[(datetime(2026,3,29,23,30,tzinfo=timezone.utc),23),(datetime(2026,10,26,0,30,tzinfo=timezone.utc),25)])
def test_uk_midnights_handle_23_and_25_hour_days(clock,at,hours):
    prior=at-timedelta(hours=1)
    starts,_=home.boundaries(at,'today');old,_=home.boundaries(prior,'today')
    assert (starts['UK'].astimezone(timezone.utc)-old['UK'].astimezone(timezone.utc)).total_seconds()==hours*3600

def test_today_freight_uses_destination_midnight_and_preserves_history(clock,monkeypatch):
    from app.operations_models import LogisticsSettlement
    at=clock.replace(hour=23,minute=30);monkeypatch.setattr(home,'now',lambda:at)
    with Session.begin() as db:
        for name,country,hour,amount in [('uk','GB',12,'5'),('de-old','DE',12,'50'),('de-new','DE',23,'7')]:
            db.add(LogisticsSettlement(store='DemoStoreA',shipment_id=name,status='settled',settled_at=at.replace(hour=hour,minute=0),settled_by='test',actual_charge_weight=1,actor='test',detail={'total':amount,'channel':{'currency':'EUR','country':country}}))
    assert get()['summary']['freight']=='12.00'
    assert get('UK')['summary']['freight']=='5.00'
    assert get('DE')['summary']['freight']=='7.00'
    assert get(period='custom',start='2026-12-02',end='2026-12-02')['summary']['freight']=='55.00'


@pytest.mark.parametrize('at',[
    datetime(2026,12,9,17,tzinfo=timezone.utc),  # Beijing Dec 10, Europe still Dec 9
    datetime(2026,12,9,23,30,tzinfo=timezone.utc),  # UK and DE on different dates
    datetime(2026,3,30,0,30,tzinfo=timezone.utc),  # 23-hour yesterday
    datetime(2026,10,26,0,30,tzinfo=timezone.utc),  # 25-hour yesterday
])
def test_yesterday_never_overlaps_today_for_orders_fees_and_freight(clock,monkeypatch,at):
    from app.operations_models import LogisticsSettlement
    monkeypatch.setattr(home,'now',lambda:at)
    starts,ends=home.boundaries(at,'yesterday')
    with Session.begin() as db:
        for i,m in enumerate(('UK','DE','AE'),1):
            for suffix,stamp,qty in [('older',starts[m]-timedelta(seconds=1),100),
                                     ('first',starts[m],i),('last',ends[m]-timedelta(seconds=1),i),
                                     ('today',ends[m],10*i)]:
                name=m+suffix
                add_order(db,name,m,stamp,qty)
                tx(db,name,'StorageFee',amount=-qty,posted_at=stamp,marketplace=m)
                db.add(LogisticsSettlement(store='DemoStoreA',shipment_id=name,status='settled',settled_at=stamp,
                    settled_by='test',actual_charge_weight=1,actor='test',
                    detail={'total':str(qty),'channel':{'currency':'EUR','country':'GB' if m=='UK' else m}}))
    yesterday=get(period='yesterday');today=get()
    assert yesterday['summary']['units']==12 and today['summary']['units']==60
    assert yesterday['summary']['settlement_profit']=='-12.00'
    assert yesterday['summary']['freight']=='12.00' and today['summary']['freight']=='60.00'
    for i,m in enumerate(('UK','DE','AE'),1):
        y=get(m,period='yesterday');t=get(m)
        assert y['start']==y['end']==str(starts[m].date())
        assert y['summary']['units']==i*2 and t['summary']['units']==i*10
        assert y['date_windows'][0]['end_at']==t['date_windows'][0]['start_at']
    # Explicit calendar dates still include all matching local days, not relative yesterday.
    custom=get(period='custom',start=yesterday['start'],end=today['end'])
    assert custom['summary']['units']>yesterday['summary']['units']
    assert get(period='yesterday')['summary']['units']==12


def test_yesterday_cache_rolls_at_market_midnight(clock,monkeypatch):
    before=datetime(2026,12,9,22,59,59,tzinfo=timezone.utc)
    with Session.begin() as db:
        add_order(db,'de-old-yesterday','DE',before-timedelta(days=1),2)
        add_order(db,'de-new-yesterday','DE',before-timedelta(minutes=1),7)
        add_order(db,'uk-yesterday','UK',before-timedelta(days=1),3)
    monkeypatch.setattr(home,'now',lambda:before)
    assert get(period='yesterday')['summary']['units']==5
    monkeypatch.setattr(home,'now',lambda:before+timedelta(seconds=2))
    assert get(period='yesterday')['summary']['units']==10
    assert get('UK',period='yesterday')['summary']['units']==3
