import pytest
from app.db import Session
from app.models import AdsEntity
from app.advertising import save_entities
from app.ads_workspace import product_target_asin
from test_advertising import seed,PID,client
from test_ads_workspace import query

@pytest.mark.parametrize('expression,expected',[
 ([{'type':'ASIN_SAME_AS','value':'b0demo9001'}],'B0DEMO9001'),
 ([{'type':'ASIN_EXPANDED_FROM','value':'B0DEMO9002'}],'B0DEMO9002'),
 ([{'type':'ASIN_SAME_AS','value':'123456789X'}],'123456789X'),
 ([{'type':'ASIN_CATEGORY_SAME_AS','value':'3229445031'}],None),
 ([{'type':'QUERY_HIGH_REL_MATCHES'}],None),
 ([{'type':'ASIN_SAME_AS','value':'bad'}],None),
 ([{'type':'ASIN_SAME_AS','value':'B0DEMO9001'},{'type':'ASIN_SAME_AS','value':'B0DEMO9002'}],None),
])
def test_only_explicit_product_expressions_become_asin(expression,expected):
 assert product_target_asin({'expression':expression})==expected

def test_product_target_workspace_returns_target_not_advertised_asin():
 seed()
 with Session.begin() as db:
  c=db.get(AdsEntity,(PID,'campaign','1'));c.data={**c.data,'targetingType':'MANUAL'}
 save_entities(PID,'target',[{'targetId':str(i),'campaignId':'1','adGroupId':'3','state':'ENABLED','expressionType':'MANUAL','expression':[{'type':kind,'value':value}]} for i,kind,value in [('11','ASIN_SAME_AS','b0demo9001'),('12','ASIN_CATEGORY_SAME_AS','3229445031')]])
 rows={r['id']:r for r in query(level='target',campaign_id='1',adgroup_id='3').json()['rows']}
 assert rows['11']['asin']=='B0DEMO9001' and rows['11']['profile_id']==PID and rows['11']['country']=='FR'
 assert rows['12']['asin'] is None
 assert query(level='target',entity_filter='product').json()['total']==2

def test_product_image_available_to_target_reader_only_with_store_scope(monkeypatch):
 seed()
 from app import auth,listing_amazon
 from app.settings import MARKETS
 calls=[]
 def catalog(store,market,asin):
  calls.append((store,market,asin));return {'images':[{'marketplaceId':MARKETS['FR'],'images':[{'variant':'MAIN','link':'https://example.com/demo.jpg'}]}]}
 monkeypatch.setattr(listing_amazon,'catalog',catalog)
 actor={'id':5,'username':'target-reader','is_admin':False,'stores':['DemoStoreD'],'permissions':['advertising.view','advertising.target.view']}
 monkeypatch.setattr(auth,'resolve_session',lambda r:actor)
 params={'profile_id':PID,'asin':'B0DEMO9001'}
 response=client.get('/api/advertising/search-actions/product-image',params=params)
 assert response.status_code==200,response.text
 assert response.json()['image']=='https://example.com/demo.jpg'
 assert calls==[('DemoStoreD','FR','B0DEMO9001')]
 actor['stores']=['DemoStoreA']
 assert client.get('/api/advertising/search-actions/product-image',params=params).status_code==404
 actor['stores']=['DemoStoreD'];actor['permissions']=['advertising.view','advertising.ad.view']
 assert client.get('/api/advertising/search-actions/product-image',params=params).status_code==403
 assert len(calls)==1
