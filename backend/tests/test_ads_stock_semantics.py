from types import SimpleNamespace
from datetime import datetime,timezone
import pytest
from app.db import Session
from app.models import AdsProfile,AdsEntity
from app.store_inventory import StoreInventory
from app.ads_workspace import enrich
from app import ads_strategy_worker
from test_advertising import seed,PID,client,save_profile

@pytest.mark.parametrize('processing,expected',[(2,52),(0,50),(None,None),(True,None),(-1,None)])
def test_stock_excludes_shipped_and_transfers_and_missing_is_unknown(processing,expected):
 seed();at=datetime.now(timezone.utc)
 reserved={'pendingTransshipmentQuantity':48}
 if processing is not None:reserved['fcProcessingQuantity']=processing
 with Session.begin() as db:
  profile=db.get(AdsProfile,PID);profile.country='UK'
  db.add(StoreInventory(store=profile.account,status='succeeded',data={'UK':{'synced_at':at.isoformat(),'rows':[{'sellerSku':'FX-Test','asin':'B0TEST0003','fnSku':'FN-DEMO','inventoryDetails':{'fulfillableQuantity':39,'inboundReceivingQuantity':11,'inboundShippedQuantity':289,'reservedQuantity':reserved}}]}}))
 with Session() as db:
  p=db.get(AdsProfile,PID);ad=db.get(AdsEntity,(PID,'ad','4'));stock=enrich(db,p,[ad])['4']
 assert stock['stock_total']==expected
 assert stock['shipped']==289 and stock['inbound']==processing and stock['processing']==processing
 config={'inventory_fields':['available','receiving','inbound'],'threshold':100,'restore_threshold':100}
 t=SimpleNamespace(kind='inventory',config=config,enabled=True,deleted=False)
 b=SimpleNamespace(active=True,original={'value':'ENABLED'})
 if expected is None:
  with pytest.raises(ValueError):ads_strategy_worker.desired(t,b,SimpleNamespace(timezone='Europe/London'),at,stock)
 else:assert ads_strategy_worker.desired(t,b,SimpleNamespace(timezone='Europe/London'),at,stock)[0]=='PAUSED'


def test_profile_types_are_exposed_without_merging_accounts():
 for pid,kind in [('111','seller'),('222','vendor'),('333',None)]:
  save_profile({'profileId':pid,'countryCode':'UK','currencyCode':'GBP','timezone':'Europe/London','accountInfo':{'name':'Demo','type':kind,'id':'private-id'}},'DemoStoreD')
 for url,key in [('/api/advertising/profiles','profiles'),('/api/integration/advertising/profiles','rows')]:
  response=client.get(url);assert response.status_code==200,response.text
  rows=response.json()[key];assert len(rows)==3
  assert {r['account_type'] for r in rows}=={'seller','vendor','unknown'}
  assert all(r['account_name']=='Demo' for r in rows)
  assert 'private-id' not in response.text
