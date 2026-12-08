"""ASIN-only ads resolve existing local links without guessing seller identity."""
import pytest
from app.db import Session
from app.models import AdsEntity,AdsProfile,Listing,LocalProduct,ProductLink,StoreInventory
from test_advertising import seed,PID
from test_ads_workspace import query

ASIN='B0TEST0003'
SKU='Linked-SKU'

def listing(db,store='DemoStoreD',market='FR',sku=SKU,asin=ASIN):
 product=LocalProduct(code=f'{store}-{market}-{sku}',name=f'关联商品 {sku}')
 db.add(product);db.flush()
 row=Listing(store=store,marketplace=market,sku=sku,asin=asin,product_type='TEST',attributes={},listing_data={'fnsku':'X-LINK'},fingerprint='x',image_url='https://example.com/product.jpg')
 db.add(row);db.flush();db.add(ProductLink(listing_pk=row.id,product_id=product.id,actor='test'))

def asin_only():
 seed()
 with Session.begin() as db:
  ad=db.get(AdsEntity,(PID,'ad','4'));ad.data={k:v for k,v in ad.data.items() if k!='sku'}
  campaign=db.get(AdsEntity,(PID,'campaign','1'));campaign.data={**campaign.data,'targetingType':'MANUAL'}

def test_asin_only_manual_ad_uses_existing_link_and_stock_without_mutating_ad():
 asin_only()
 with Session.begin() as db:
  listing(db)
  db.add(StoreInventory(store='DemoStoreD',data={'FR':{'synced_at':'2026-12-08T01:00:00Z','rows':[{'sellerSku':SKU,'asin':ASIN,'fnSku':'X-LINK','inventoryDetails':{'fulfillableQuantity':7,'inboundReceivingQuantity':2,'reservedQuantity':{'fcProcessingQuantity':1}}}]}}))
 row=query(level='ad').json()['rows'][0]
 assert row['sku']==SKU and row['product_name']==f'关联商品 {SKU}'
 assert row['image']=='https://example.com/product.jpg' and row['fnsku']=='X-LINK'
 assert row['available']==7 and row['stock_total']==10
 assert row['targeting_type']=='MANUAL'
 for level in ('ad','adgroup','campaign'):
  response=query(level=level,search_type='sku',q=SKU).json()
  assert response['total']==1
 assert query(level='ad',search_type='product_name',q='关联商品').json()['total']==1
 with Session() as db:
  assert 'sku' not in db.get(AdsEntity,(PID,'ad','4')).data

@pytest.mark.parametrize('variant',['other_store','other_market','multiple_skus','explicit_sku','other_asin'])
def test_asin_fallback_never_guesses_an_ambiguous_or_unrelated_listing(variant):
 asin_only()
 with Session.begin() as db:
  if variant=='other_store':listing(db,store='DemoStoreA')
  elif variant=='other_market':listing(db,market='DE')
  elif variant=='other_asin':listing(db,asin='B0OTHER000')
  else:
   listing(db)
   if variant=='multiple_skus':listing(db,sku='Second-SKU')
   if variant=='explicit_sku':
    ad=db.get(AdsEntity,(PID,'ad','4'));ad.data={**ad.data,'sku':'Different-SKU'}
 row=query(level='ad').json()['rows'][0]
 assert row['product_name']=='' and row['image'] is None and row['available'] is None
 assert row['sku']==('Different-SKU' if variant=='explicit_sku' else None)


def test_same_asin_other_stores_and_markets_do_not_conflict_with_local_identity():
 asin_only()
 with Session.begin() as db:
  listing(db)
  listing(db,store='DemoStoreA',sku='Other-Store')
  listing(db,market='DE',sku='Other-Market')
 row=query(level='ad').json()['rows'][0]
 assert row['sku']==SKU and row['product_name']==f'关联商品 {SKU}'


def test_read_display_resolution_does_not_change_inventory_automation():
 from app.ads_workspace import enrich
 asin_only()
 with Session.begin() as db:listing(db)
 with Session() as db:
  profile=db.get(AdsProfile,PID);ad=db.get(AdsEntity,(PID,'ad','4'))
  original=enrich(db,profile,[ad])['4']
  assert original['sku'] is None and original['available'] is None
  assert enrich(db,profile,[ad],resolve_asin_only=True)['4']['sku']==SKU
