from decimal import Decimal

from app import auth
from app.db import Session
from app.operations_models import LogisticsSettlement
from conftest import business_reader
from test_shipping import client


def test_filters_date_sort_and_currency_totals_across_pages(monkeypatch):
    with Session.begin() as db:
        for store, shipment, country, day, currency, total, boxes in [
            ('DemoStoreA', 'FBA-TEST-LATE', 'UK', '2026-12-09', 'EUR', '90.25', 3),
            ('DemoStoreA', 'FBA-TEST-EARLY', 'GB', '2026-12-01', 'EUR', '12.75', 2),
            ('DemoStoreA', 'FBA-TEST-MIDDLE', '', '2026-12-08', 'GBP', '35.00', 1),
            ('DemoStoreA', 'FBA-TEST-DE', 'DE', '2026-12-02', 'EUR', '500', 6),
            ('DemoStoreB', 'FBA-TEST-FOREIGN', 'UK', '2026-12-03', 'EUR', '999', 1),
        ]:
            db.add(LogisticsSettlement(
                store=store, shipment_id=shipment, actor='test',
                detail={'country':country,'date':day,'total':total,'boxes':boxes,
                        'charge_weight':'2.125','miscellaneous':'-1.25',
                        'channel':{'name':'Test forwarder','country':'UK','currency':currency}},
            ))
    def search(**query):
        response=client.get('/api/logistics/settlements',params=query)
        assert response.status_code==200,response.text
        return response.json()

    filters={'store':'DemoStoreA','country':'UK','q':'forwarder','page_size':1}
    asc=search(**filters,sort_order='asc')
    desc=search(**filters,sort_order='desc')
    second=search(**filters,sort_order='desc',page=2)
    assert [d['rows'][0]['shipment_id'] for d in (asc,desc,second)]==[
        'FBA-TEST-EARLY','FBA-TEST-LATE','FBA-TEST-MIDDLE']
    assert asc['total']==desc['total']==second['total']==3
    assert asc['summary']==desc['summary']==second['summary']
    assert asc['summary']['boxes']=='6'
    assert asc['summary']['actual_charge_weight'] is None
    assert Decimal(asc['summary']['charge_weight'])==Decimal('6.375')
    assert {g['currency']:Decimal(g['total']) for g in asc['summary']['amounts']}=={
        'EUR':Decimal('103.00'),'GBP':Decimal('35.00')}
    assert Decimal(asc['summary']['amounts'][0]['miscellaneous'])==Decimal('-2.50')
    assert search(country='US')['summary']['amounts']==[]

    monkeypatch.setattr(auth,'resolve_session',lambda _:{**business_reader(),
                        'id':7,'username':'restricted','is_admin':False,'stores':['DemoStoreA']})
    assert search(country='GB')['total']==3
    assert client.get('/api/logistics/settlements?store=DemoStoreB').status_code==403
