from datetime import date,timedelta
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from fastapi.testclient import TestClient
from app.main import app
from app.db import Session
from app.models import now,Listing,Order,AdsProfile
from app.settings import MARKETS
from app.country_filters import country_codes
from test_listing import seed as listing_seed,payload
client=TestClient(app)

def test_listing_country_union_pagination_and_empty():
 for m in ['UK','DE','FR']:
  d=payload();d['summaries'][0]['marketplaceId']=MARKETS[m];listing_seed(d,market=m)
 r=client.get('/api/listings',params={'marketplace':'GB,DE,DE','page_size':1});assert r.status_code==200,r.text
 assert r.json()['total']==2 and len(r.json()['listings'])==1
 assert client.get('/api/listings?marketplace=').json()['total']==3
 assert client.get('/api/listings?marketplace=UK,broken').status_code==422

def test_order_countries_summary_and_overview():
 from test_orders import seed,order
 for i,m in enumerate(['UK','DE','FR']):
  d=order(f'999-0000000-000000{i}');d['salesChannel']['marketplaceId']=MARKETS[m];seed(data=d)
 r=client.get('/api/orders?marketplace=UK,DE&page_size=1');assert r.status_code==200,r.text
 assert r.json()['total']==2 and r.json()['summary']['units']==4
 assert client.get('/api/order-overview?marketplace=UK,DE').status_code==200
 assert client.get('/api/orders?marketplace=').json()['total']==3

def test_fba_countries_do_not_duplicate_shared_shipments():
 from test_fba import seed,header
 seed(markets=['UK','DE']);seed(header('FRONLY'),markets=['FR'])
 r=client.get('/api/fba/shipments?marketplace=UK,DE');assert r.status_code==200,r.text
 assert r.json()['total']==1 and len(r.json()['shipments'])==1
 assert client.get('/api/fba/shipments?marketplace=').json()['total']==2

def test_shipping_country_counts_and_pagination():
 from test_shipping import setup,post,body
 w,p=setup()
 for m in ['UK','DE']:
  r=post('',body(w,p,country=m,lock_inventory=False));assert r.status_code==200,r.text
 r=client.get('/api/shipping?country=UK,DE&page_size=1');assert r.status_code==200,r.text
 assert r.json()['total']==2 and r.json()['counts']['all']==2 and len(r.json()['rows'])==1
 assert client.get('/api/shipping?country=UK').json()['total']==1

def test_procurement_plan_order_and_export_country_union():
 from test_procurement import setup,plan,create
 w,p=setup()
 for m in ['UK','DE']:create([plan(w,p,country=m)])
 for kind in ['plans','orders']:
  r=client.get('/api/procurement/'+kind+'?country=UK,DE&page_size=1');assert r.status_code==200,r.text
  assert r.json()['total']==2 and len(r.json()['rows'])==1
  assert client.get('/api/procurement/'+kind+'?country=UK').json()['total']==1
  r=client.get('/api/procurement/export',params={'view':kind,'country':'UK,DE'});assert r.status_code==200,r.text

def test_ads_country_union_keeps_currency_groups_and_pagination():
 from app.advertising import save_profile,save_entities
 for m,c in [('UK','GBP'),('DE','EUR'),('FR','EUR')]:
  save_profile({'profileId':m,'countryCode':m,'currencyCode':c,'timezone':'Europe/London','accountInfo':{}},'DemoStoreA')
  save_entities(m,'campaign',[{'campaignId':'1','name':m,'state':'ENABLED','budget':{'budget':5,'budgetType':'DAILY'}}])
 r=client.get('/api/advertising/workspace-overview',params={'store':'DemoStoreA','country':'UK,DE','page_size':1});assert r.status_code==200,r.text
 assert r.json()['total']==2 and len(r.json()['rows'])==1 and r.json()['currencies']==['EUR','GBP']
 assert client.get('/api/advertising/workspace-overview?store=DemoStoreA&country=FR').json()['total']==1

def test_commission_exact_price_currency_promotion_and_missing(monkeypatch):
 from app.listing_metrics import referral_estimate
 from app.order_estimates import quote_key
 from test_listing_income import fee_data
 at=now();row=SimpleNamespace(id=1,store='DemoStoreA',marketplace='DE')
 quote=SimpleNamespace(estimate=fee_data(),status='succeeded',synced_at=at)
 quotes={quote_key(1,'10','EUR'):quote}
 p={'price':'10.00','currency':'EUR','sale_status':'none'}
 assert referral_estimate(row,p,quotes,at)['amount']=='0.88'
 assert referral_estimate(row,{**p,'price':'11'},quotes,at)['amount'] is None
 assert referral_estimate(row,{**p,'currency':'GBP'},quotes,at)['amount'] is None
 assert referral_estimate(row,{**p,'sale_status':'active','sale_price':'8'},quotes,at)['amount'] is None
 assert referral_estimate(row,{**p,'sale_status':'expired','sale_price':'8'},quotes,at)['amount']=='0.88'
 quote.synced_at=at-timedelta(days=2);assert referral_estimate(row,p,quotes,at)['stale']
 quote.estimate['FeeDetailList'][0]['FinalFee']['Amount']=0
 assert referral_estimate(row,p,quotes,at)['amount']=='0.00'
 quote.estimate['FeeDetailList'][0]['FinalFee']['CurrencyCode']='GBP'
 assert referral_estimate(row,p,quotes,at)['amount'] is None


def test_standalone_purchase_routes_match_any_country():
 from test_procurement_flow import setup,new_order
 from app.procurement_models import PurchaseOrder
 w,p=setup()
 for m in ['UK','DE','FR']:
  row,_=new_order(w,p)
  with Session.begin() as db:
   o=db.get(PurchaseOrder,row['id']);o.store='DemoStoreA';o.routes={m+'_air':10}
 r=client.get('/api/procurement/orders?country=UK,DE');assert r.status_code==200,r.text
 assert r.json()['total']==2
 assert client.get('/api/procurement/orders?country=UK').json()['total']==1
