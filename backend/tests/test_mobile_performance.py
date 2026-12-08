from sqlalchemy import event
from app.db import Session, engine
from app.models import Listing, ListingInventory
from test_mobile_business import client, order, PARAMS
from test_listing import seed, payload
from test_listing_business import priced


def test_sales_summary_and_top_n_keep_totals_without_fee_or_catalog_reads():
    seed(priced())
    order(amount=None)
    order(amount=8, asin='B0OTHER001', sku='OTHER', units=3)
    order(amount=None, asin='B0MISSING1', sku='MISSING', units=1)
    params={**PARAMS,'stores':'DemoStoreA','markets':'DE'}
    full=client.get('/api/mobile/sales',params=params).json()
    statements=[]
    def capture(conn,cursor,statement,*args):statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        slim=client.get('/api/mobile/sales',params={**params,'include_ranking':'false'}).json()
        for metric in ('units','orders','sales'):
            top=client.get('/api/mobile/sales',params={**params,'ranking_limit':1,'ranking_metric':metric}).json()
            assert {k:v for k,v in top.items() if k!='ranking'}=={k:v for k,v in full.items() if k!='ranking'}
            expected=sorted(full['ranking'],key=lambda r:(-float(r[metric]) if r[metric] is not None else float('inf'),r['asin']))[:1]
            assert top['ranking']==expected
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert slim=={k:v for k,v in full.items() if k!='ranking'}
    assert slim['partial'] and slim['estimated_orders']==1
    assert not any('FROM fee_quotes' in s or 'listings.catalog_data' in s for s in statements)
    assert client.get('/api/mobile/sales',params={**params,'ranking_limit':0}).status_code==422
    assert client.get('/api/mobile/sales',params={**params,'ranking_metric':'invalid'}).status_code==422


def test_statistics_batches_images_inventory_and_preserves_scope():
    for n in range(4):
        asin=f'B0PERF000{n}';sku=f'PERF-{n}';pk=seed(payload(sku=sku))
        with Session.begin() as db:
            listing=db.get(Listing,pk);listing.asin=asin;listing.image_url=f'https://example.test/{n}.png'
            db.add(ListingInventory(listing_pk=pk,data={'asin':asin,'inventoryDetails':{'fulfillableQuantity':n+1,'inboundShippedQuantity':n+2}}))
        order(asin=asin,sku=sku,units=n+1)
    counts=[]
    for size in (1,4):
        statements=[]
        def capture(conn,cursor,statement,*args):statements.append(statement)
        event.listen(engine,'before_cursor_execute',capture)
        try:r=client.get('/api/mobile/statistics',params={**PARAMS,'stores':'DemoStoreA','page_size':size})
        finally:event.remove(engine,'before_cursor_execute',capture)
        assert r.status_code==200,r.text
        rows=r.json()['rows'];assert len(rows)==size
        assert rows[0]['image_url']=='https://example.test/3.png'
        assert rows[0]['fba_stock']==4 and rows[0]['fba_inbound']==5
        counts.append(len(statements))
    assert counts[0]==counts[1], 'Query count must not grow with rows'


def test_ad_overview_can_skip_unused_tacos_without_affecting_default(monkeypatch):
    from test_advertising import seed as ad_seed
    from app import ads_tacos
    ad_seed();calls=[]
    monkeypatch.setattr(ads_tacos,'overview',lambda *args:(calls.append(True) or {'test':'tacos'}))
    params={'store':'DemoStoreD','country':'FR','start':'2026-10-24','end':'2026-10-30'}
    response=client.get('/api/advertising/workspace-overview',params={**params,'include_tacos':'false'})
    assert response.status_code==200,response.text
    assert response.json()['tacos']=={} and not calls
    response=client.get('/api/advertising/workspace-overview',params=params)
    assert response.status_code==200,response.text
    assert response.json()['tacos']=={'test':'tacos'} and calls==[True]
