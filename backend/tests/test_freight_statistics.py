from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db import Session
from app.models import LocalProduct, Shipment, ProductLink
from app.operations_models import LogisticsSettlement
from app.shipping_models import ShippingPacking, ShippingTask
from test_mcp_settlements import body as settlement_body, seed
from test_procurement_flow import preview, new_order
from test_procurement import plan, post as purchase
from test_shipping import client, listing, setup, HEAD
from test_shipping_import import body as excel_body, preview as excel_preview, commit


def add_cartons(warehouse, product, shipment, count, weight, store='DemoStoreA'):
    with Session.begin() as db:
        db.get(LocalProduct, product).gross_weight_g = 200
        if not db.scalar(select(Shipment).where(Shipment.store == store, Shipment.shipment_id == shipment)):
            db.add(Shipment(store=store, shipment_id=shipment, destination_country='DE', status='SHIPPED'))
        task = ShippingTask(
            store=store, country='DE', channel='sea', ship_date=date(2026, 12, 1),
            warehouse_id=warehouse, status='packed', actor='test', lock_inventory=False,
            source_refs={'historical_fba_id':shipment},
            items=[{'sku':'FREIGHT-TEST-SKU','product_id':product,'quantity':count + 10}],
        )
        db.add(task)
        db.flush()
        packing = ShippingPacking(
            task_id=task.id, filename='packing.xlsx', digest='test', content=b'', actor='test',
            detail={'boxes':[{'number':1,'weight_kg':weight,
                              'items':[{'sku':'FREIGHT-TEST-SKU','quantity':count}]}]},
        )
        db.add(packing)
        db.flush()
        task.packing_id = packing.id


@pytest.mark.parametrize('kind', ['orders', 'plans'])
def test_dispatch_requires_link_in_selected_store_and_market(kind):
    warehouse, product = setup()
    listing(product, 'DemoStoreB')
    listing(product, country='DE')
    source = new_order(warehouse, product, store='DemoStoreA', quantities={'UK_sea':10})[0] if kind == 'orders' else plan(warehouse, product)
    request = preview(kind, [source])
    response = purchase('/flow/dispatch', request)
    assert response.status_code == 422 and '没有已关联的 SKU' in response.text
    with Session() as db:
        assert db.scalar(select(ShippingTask.id)) is None
    selected = listing(product)
    listing(product, sku='SECOND-TEST-SKU')
    assert purchase('/flow/dispatch', request).status_code == 422
    request['rows'][0]['listing_ids'] = {'UK':selected}
    response = purchase('/flow/dispatch', request)
    assert response.status_code == 200, response.text
    with Session() as db:
        assert db.scalar(select(ShippingTask)).items[0]['listing_id'] == selected


def test_excel_rejects_removed_product_link_after_preview():
    warehouse, product = setup()
    listing_id = listing(product)
    body = excel_body(warehouse)
    preview = excel_preview(body)
    assert preview['can_import']
    with Session.begin() as db:
        db.delete(db.get(ProductLink, listing_id))
    assert commit(body, preview).status_code == 422
    with Session() as db:
        assert db.scalar(select(ShippingTask.id)) is None


def test_actual_freight_uses_packed_weight_and_units_across_views(monkeypatch):
    from app import dashboard_financials
    monkeypatch.setattr(dashboard_financials, 'invalidate_cache', lambda:None)
    warehouse, product = setup()
    listing(product, country='DE', sku='FREIGHT-TEST-SKU')
    with Session.begin() as db:
        db.get(LocalProduct, product).image_path='/api/products/images/freight-test.webp'
    listing(product, country='UK', sku='FREIGHT-UK-TEST')
    channel = seed()
    add_cartons(warehouse, product, 'FBA-TEST', 10, 4)
    add_cartons(warehouse, product, 'FBA-TEST-SECOND', 30, 12)
    add_cartons(warehouse, product, 'FBA-TEST-LEGACY', 10, 4)

    def save(shipment, price, suffix='', **changes):
        payload = settlement_body(channel, shipment_id=shipment, total_override=str(price), **changes)
        payload.pop('request_id')
        response = client.post('/api/logistics/settlements'+suffix, json=payload, headers=HEAD)
        assert response.status_code == 200, response.text
        return response.json()

    first=save('FBA-TEST', 120) # 60 / 10
    save('FBA-TEST-SECOND', 240) # 120 / 30
    with Session.begin() as db:
        assert db.get(LogisticsSettlement,first['id']).detail['freight_basis'][0]['quantity']==10
        db.add(LogisticsSettlement(store='DemoStoreA', shipment_id='FBA-TEST-LEGACY', actor='test',
               detail={'country':'DE','total':'100','channel':{'currency':'CNY'}}))

    def averages(path, key):
        response=client.get(path)
        assert response.status_code==200,response.text
        return response.json()[key]

    stats=averages('/api/logistics/freight-statistics?q=GM-Cup&store=DemoStoreA&country=DE', 'rows')
    assert all(row['image_url']=='/api/products/images/freight-test.webp' for row in stats)
    assert averages('/api/logistics/freight-statistics?store=DemoStoreB','rows')==[]
    assert averages('/api/logistics/freight-statistics?country=UK','rows')==[]
    assert [(r['currency'], Decimal(r['average'])) for r in stats]==[('CNY',Decimal('5')),('EUR',Decimal('4.5'))]
    products=averages('/api/products','rows')
    assert products[0]['actual_freight'][1]['average']=='4.5000'
    listings=averages('/api/listings','listings')
    assert {row['marketplace']:[v['average'] for v in row['actual_freight']] for row in listings}=={'DE':['5.0000','4.5000'],'UK':[]}
    save('FBA-TEST', 80, '/'+str(first['id']), revision=first['revision'])
    assert averages('/api/logistics/freight-statistics','rows')[1]['average']=='4.0000'


def test_carton_weight_respects_grouped_amazon_boxes_and_local_item_count():
    from app.freight_statistics import packing_quantities
    quantities, weight = packing_quantities([
        {'boxId':'BOX-TEST','quantity':2,'weight':{'unit':'POUNDS','value':10},
         'items':[{'msku':'SKU-A','quantity':3}]},
        {'number':2,'quantity':4,'weight_kg':2,'items':[{'sku':'SKU-B','quantity':4}]},
    ])
    assert quantities == {'SKU-A':6,'SKU-B':4}
    assert weight == Decimal('11.07184740')
