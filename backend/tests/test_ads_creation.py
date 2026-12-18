from copy import deepcopy
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import pytest
from app.db import Session
from app.models import AdsChange,AdsEntity
from app import ads_creation as creation
from app.ads_client import AdsError,AdsUnknown
from test_advertising import seed,PID,client
from test_ads_workspace import HEAD

def body(**kw):
 return {'profile_id':PID,'mode':'campaign','campaign':{'name':'测试新活动','dailyBudget':4,'startDate':datetime.now(ZoneInfo('Europe/Paris')).date().isoformat(),'biddingStrategy':'LEGACY_FOR_SALES','site':'ALL','placementTop':10,'offAmazonStrategy':'MINIMIZE_SPEND','note':'本地备注','portfolioId':None,'endDate':None},'name':'新广告组','default_bid':.2,'products':[{'sku':'FX-Test','asin':'B0TEST0003'}],'targeting':'AUTO','auto_targets':[{'type':k,'enabled':i!=3,'bid':.3 if i==0 else None} for i,k in enumerate(creation.AUTO)],**kw}
def fake(monkeypatch,fail=None,unknown=False,parent_changed=False,missing_auto=False):
 calls=[]
 class Fake:
  def __init__(self,*a):pass
  def close(self):pass
  def options(self,kind):return []
  def list(self,kind,filters=None):
   if kind=='campaign':return [{'campaignId':'1','name':'父活动','state':'PAUSED' if parent_changed else 'ENABLED','targetingType':'AUTO'}]
   if kind=='target':return [] if missing_auto else [{'targetId':str(i+20),'adGroupId':'11','campaignId':'10','expression':[{'type':k}],'expressionType':'AUTO','state':'ENABLED'} for i,k in enumerate(creation.AUTO)]
   return []
  def update_one(self,kind,payload,create=False):
   if kind=='ad':assert payload.get('asin')=='B0TEST0003', 'ASIN cannot be empty'
   calls.append((kind,deepcopy(payload),create))
   if kind==fail:raise (AdsUnknown if unknown else AdsError)('模拟失败')
   eid={'campaign':'10','adgroup':'11','ad':'12','keyword':'13','negative_keyword':'14','negative_target':'15','target':'16'}[kind]
   if create and kind!='campaign':
    offset=sum(1 for k,_,created in calls if created and k==kind)-1
    eid=str(int(eid)+100*offset)
   return {creation.IDS[kind]:payload.get(creation.IDS[kind],eid)}
 monkeypatch.setattr(creation,'Client',Fake)
 return calls

def preview(data=None):return client.post('/api/advertising/create/preview',json=data or body(),headers=HEAD)
def confirm(id):return client.post('/api/advertising/create/confirm',json={'id':id},headers=HEAD)
def status(id):return client.get('/api/advertising/create/status/'+id).json()

def test_preview_read_only_and_complete_auto_flow(monkeypatch):
 seed();calls=fake(monkeypatch);r=preview();assert r.status_code==200,r.text;id=r.json()['id'];assert not calls
 assert preview().json()['id']==id
 assert client.post('/api/advertising/edit/confirm',json={'id':id},headers=HEAD).status_code==404
 assert confirm(id).status_code==200
 r=status(id);assert r['status']=='succeeded',r
 assert len(calls)==9
 assert calls[0][1]['state']=='PAUSED' and calls[1][1]['state']=='PAUSED'
 assert 'portfolioId' not in calls[0][1] and 'endDate' not in calls[0][1]
 targets=[p for k,p,c in calls if k=='target'];assert len(targets)==4 and targets[0]['bid']==.3 and targets[-1]['state']=='PAUSED'
 assert [k for k,p,c in calls[-2:]]==['adgroup','campaign']
 assert calls[-1][1]['state']=='ENABLED'
 ad=next(p for k,p,c in calls if k=='ad');assert ad['asin']=='B0TEST0003' and ad['sku']=='FX-Test'
 assert confirm(id).status_code==409 and preview().status_code==409
 with Session() as db:
  assert db.get(AdsEntity,(PID,'campaign','10')).state=='ENABLED'
  assert db.get(AdsEntity,(PID,'campaign','1')) is not None

def test_manual_targets_negatives_and_paused(monkeypatch):
 seed();calls=fake(monkeypatch)
 b=body(targeting='MANUAL',auto_targets=[],state='PAUSED',keywords=[{'text':'orange bags','match':'PHRASE'}],targets=[{'asin':'B0TEST0003','bid':.4}],negative_keywords=[{'text':'free','match':'NEGATIVE_EXACT'}],negative_asins=['B0TEST0002'])
 id=preview(b).json()['id'];confirm(id);assert status(id)['status']=='succeeded'
 assert all(create for k,p,create in calls)
 target=next(p for k,p,c in calls if k=='target');assert target['expressionType']=='MANUAL' and target['bid']==.4
 assert next(p for k,p,c in calls if k=='keyword')['bid']==.2
 assert next(p for k,p,c in calls if k=='negative_target')['expression']==[{'type':'ASIN_SAME_AS','value':'B0TEST0002'}]
 with Session() as db:assert db.get(AdsEntity,(PID,'adgroup','11')).state=='PAUSED'

@pytest.mark.parametrize('unknown',[False,True])
def test_partial_failure_is_checkpointed_and_not_replayed(monkeypatch,unknown):
 seed();calls=fake(monkeypatch,fail='ad',unknown=unknown);id=preview().json()['id'];confirm(id)
 r=status(id);assert r['status']==('unknown' if unknown else 'failed');assert r['campaign_id']=='10' and r['adgroup_id']=='11';assert len(r['steps'])==6
 assert confirm(id).status_code==409;assert len([x for x in calls if x[0]=='ad'])==1
 assert not any(not cr and k in ['campaign','adgroup'] for k,p,cr in calls)
 with Session() as db:assert db.get(AdsEntity,(PID,'campaign','10')).state=='PAUSED'

def test_existing_campaign_conflict_and_group_only(monkeypatch):
 seed();calls=fake(monkeypatch);b=body(mode='adgroup',campaign={},campaign_id='1');id=preview(b).json()['id']
 fake(monkeypatch,parent_changed=True);confirm(id);assert status(id)['status']=='failed';assert not calls
 b['name']='另一个组';calls=fake(monkeypatch);id=preview(b).json()['id'];confirm(id);assert status(id)['status']=='succeeded';assert not any(k=='campaign' for k,p,c in calls)

def test_missing_auto_targets_stop_paused(monkeypatch):
 seed();calls=fake(monkeypatch,missing_auto=True);id=preview().json()['id'];confirm(id);assert status(id)['status']=='failed';assert len(calls)==2

@pytest.mark.parametrize('change',[{'default_bid':0},{'products':[]},{'products':[{'sku':'x'},{'sku':'x'}]},{'auto_targets':[]},{'negative_asins':['bad']},{'keywords':[{'text':'x','match':'EXACT'}]},{'targeting':'MANUAL','auto_targets':[]},{'name':' '},{'mode':'adgroup','campaign':{},'campaign_id':'1','targeting':'MANUAL','auto_targets':[],'keywords':[{'text':'x','match':'EXACT'}]}])
def test_invalid_payload_no_writes(monkeypatch,change):
 seed();calls=fake(monkeypatch);r=preview(body(**change));assert r.status_code in [409,422],r.text;assert not calls

def test_campaign_validation_expiry_permission(monkeypatch):
 seed();fake(monkeypatch)
 for change in [{'startDate':'2000-01-01'},{'dailyBudget':0},{'name':' '},{'site':'AMAZON_BUSINESS','placementBusiness':20},{'portfolioId':'other'},{'arbitrary':True}]:
  b=body();b['campaign'].update(change);assert preview(b).status_code==422
 id=preview().json()['id']
 with Session.begin() as db:db.get(AdsChange,id).created_at-=timedelta(minutes=16)
 assert confirm(id).status_code==409
 from app import auth
 monkeypatch.setattr(auth,'resolve_session',lambda r:{'username':'limited','is_admin':False,'stores':[]})
 assert preview().status_code==403

def test_business_payload_and_products(monkeypatch):
 seed();calls=fake(monkeypatch);b=body();b['campaign']['site']='AMAZON_BUSINESS';id=preview(b).json()['id'];confirm(id)
 p=calls[0][1];assert p['siteRestrictions']==['AMAZON_BUSINESS'] and 'offAmazonSettings' not in p
 r=client.get('/api/advertising/create/products',params={'profile_id':PID,'q':'FX-Test'});assert r.json()['total']==1
 r=client.post('/api/advertising/create/products/resolve',headers=HEAD,json={'profile_id':PID,'kind':'sku','values':['FX-Test','UNKNOWN']}).json();assert len(r['rows'])==2 and r['rows'][1]['unverified']
 r=client.post('/api/advertising/create/products/resolve',headers=HEAD,json={'profile_id':PID,'kind':'asin','values':['B0TEST0001']}).json();assert not r['rows'] and len(r['unresolved'])==1
 assert client.get('/api/advertising/create/products?profile_id=other').status_code==404


def test_new_keyword_suggestions_are_matched_and_read_only(monkeypatch):
 seed();calls=[]
 class Recommendations:
  def __init__(self,*a):pass
  def close(self):pass
  def request(self,method,path,payload,media):
   calls.append(payload)
   assert method=='POST' and path=='/sp/targets/bid/recommendations'
   assert payload['recommendationType']=='BIDS_FOR_NEW_AD_GROUP'
   rows=[]
   for i,x in enumerate(payload['targetingExpressions']):
    if i==2:continue
    rows.append({'targetingExpression':{**x,'value':x.get('value','').lower()},'bidValues':[{'suggestedBid':v} for v in [.1+i,.2+i,.3+i]]})
   return {'bidRecommendations':[{'theme':'CONVERSION_OPPORTUNITIES','bidRecommendationsForTargetingExpressions':rows}]}
 monkeypatch.setattr(creation,'Client',Recommendations)
 data={'profile_id':PID,'asins':['B0TEST0003'],'strategy':'MANUAL','keywords':[{'text':' Gift  Box ','match':m} for m in ['EXACT','PHRASE','BROAD']]+[{'text':'gift box','match':'EXACT'}]}
 r=client.post('/api/advertising/create/suggestions',json=data,headers=HEAD)
 assert r.status_code==200,r.text
 assert len(calls)==1 and len(calls[0]['targetingExpressions'])==3
 assert [x['type'] for x in calls[0]['targetingExpressions']]==['KEYWORD_EXACT_MATCH','KEYWORD_PHRASE_MATCH','KEYWORD_BROAD_MATCH']
 assert r.json()['keywords'][0]['suggestion']=={'low':.1,'mid':.2,'high':.3}
 assert r.json()['keywords'][1]['suggestion']['mid']==1.2
 assert r.json()['keywords'][2]['suggestion'] is None
 with Session() as db:assert not list(db.query(AdsChange))
 for keywords in [[{'text':' ','match':'EXACT'}],[{'text':'gift','match':'NEGATIVE_EXACT'}],[{'text':'gift','match':'EXACT'}]*101]:
  r=client.post('/api/advertising/create/suggestions',json={**data,'keywords':keywords},headers=HEAD);assert r.status_code==422
 assert len(calls)==1

def test_same_keyword_different_matches_allowed_duplicate_rejected(monkeypatch):
 seed();calls=fake(monkeypatch)
 b=body(targeting='MANUAL',auto_targets=[],keywords=[{'text':'gift box','match':m,'bid':.25} for m in ['EXACT','PHRASE','BROAD']])
 r=preview(b);assert r.status_code==200,r.text
 b['keywords'].append({'text':'GIFT BOX','match':'EXACT','bid':.3})
 assert preview(b).status_code==422
 assert not calls

@pytest.mark.parametrize('asin',['B0TEST0003',''])
def test_product_ad_transport_preserves_identifiers(asin):
 from types import SimpleNamespace
 from app.ads_client import Client
 c=Client.__new__(Client);c.endpoint='https://ads.test';c.profile='test';c.credentials={'client_id':'test'};c.token=lambda:'fake';calls=[]
 def request(method,url,**kw):
  calls.append((method,url,kw))
  return SimpleNamespace(ok=True,status_code=207,json=lambda:{'productAds':{'success':[{'adId':'12'}],'error':[]}})
 c.session=SimpleNamespace(request=request)
 payload={'campaignId':'10','adGroupId':'11','sku':'FX-Test','state':'ENABLED',**({'asin':asin} if asin else {})}
 assert c.update_one('ad',payload,True)['adId']=='12'
 assert len(calls)==1 and calls[0][:2]==('POST','https://ads.test/sp/productAds')
 assert calls[0][2]['json']=={'productAds':[payload]}
 with pytest.raises(AdsError):c.update_one('ad',{'adId':'12','asin':'B0TEST0003'})


def test_options_refresh_new_campaign_and_sort_by_creation(monkeypatch):
 seed();calls=[]
 class Reader:
  def __init__(self,*args):pass
  def close(self):pass
  def list(self,kind):
   calls.append(kind)
   if kind=='campaign':return [
    {'campaignId':'older','name':'AAA older','state':'ENABLED','targetingType':'MANUAL','extendedData':{'creationDateTime':'2026-10-01T00:00:00Z'}},
    {'campaignId':'new','name':'圣诞-毛绒玩具 （手动）','state':'PAUSED','targetingType':'MANUAL','extendedData':{'creationDateTime':'2026-11-27T00:00:00Z'}},
    {'campaignId':'archived','name':'archived','state':'ARCHIVED','targetingType':'MANUAL'}]
   return [{'campaignId':'new','adGroupId':'new-group','name':'new group','state':'ENABLED','defaultBid':.2,'extendedData':{'creationDateTime':'2026-11-27T00:00:01Z'}}]
 monkeypatch.setattr(creation,'Client',Reader)
 before=client.get('/api/advertising/create/options',params={'profile_id':PID}).json()
 assert not calls and 'new' not in [r['id'] for r in before['campaigns']]
 result=client.get('/api/advertising/create/options',params={'profile_id':PID,'refresh':True}).json()
 assert calls==['campaign','adgroup'] and not result['warnings']
 assert [r['id'] for r in result['campaigns']][:2]==['new','older']
 assert 'archived' not in [r['id'] for r in result['campaigns']]
 assert result['campaigns'][0]['targeting']=='MANUAL'
 assert any(r['id']=='new-group' and r['campaign_id']=='new' for r in result['groups'])


def test_options_refresh_failure_keeps_cache_and_checks_access(monkeypatch):
 seed();calls=[]
 class Reader:
  def __init__(self,*args):calls.append('client')
  def close(self):calls.append('closed')
  def list(self,kind):raise AdsError('unavailable')
 monkeypatch.setattr(creation,'Client',Reader)
 assert client.get('/api/advertising/create/options',params={'profile_id':'other','refresh':True}).status_code==404
 assert not calls
 before=client.get('/api/advertising/create/options',params={'profile_id':PID}).json()
 result=client.get('/api/advertising/create/options',params={'profile_id':PID,'refresh':True}).json()
 assert result['campaigns']==before['campaigns'] and result['groups']==before['groups']
 assert len(result['warnings'])==2 and calls==['client','closed']


def test_options_use_checkpoint_creation_date_not_sync_date():
 seed()
 with Session.begin() as db:
  for eid in ['local','unknown']:
   db.add(AdsEntity(profile_id=PID,kind='campaign',entity_id=eid,campaign_id=eid,name=eid,state='ENABLED',data={'targetingType':'MANUAL'}))
  db.add(AdsChange(id='created',profile_id=PID,kind='create_campaign',entity_id='local',actor='test',status='succeeded',before={'steps':[{'kind':'campaign','id':'local'}]},changes={},created_at=datetime(2026,11,27,tzinfo=ZoneInfo('UTC'))))
 result=client.get('/api/advertising/create/options',params={'profile_id':PID}).json()
 assert result['campaigns'][0]['id']=='local'
 assert result['campaigns'][0]['created_at'].startswith('2026-11-27')
 assert next(r for r in result['campaigns'] if r['id']=='unknown')['created_at'] is None

def test_copy_campaign_manual_groups_and_site_guard(monkeypatch):
 from app.advertising import save_entities,save_profile
 seed();calls=fake(monkeypatch)
 save_entities(PID,'campaign',[{'campaignId':'1','name':'橙色袋','state':'ENABLED','targetingType':'MANUAL','budget':{'budget':5},'dynamicBidding':{'strategy':'MANUAL'}}])
 save_entities(PID,'keyword',[dict(campaignId='1',adGroupId='3',keywordId='7',state='ENABLED',keywordText='bag',matchType='EXACT',bid=.4)])
 save_entities(PID,'negative_target',[dict(campaignId='1',adGroupId='3',targetId='8',state='ENABLED',expression=[{'type':'ASIN_SAME_AS','value':'B0TEST0004'}])])
 source=dict(profile_id=PID,campaign_id='1')
 draft=client.get('/api/advertising/create/copy',params=source).json()
 assert draft['campaign']['name']=='橙色袋（副本）' and draft['campaign']['dailyBudget']==5
 g=draft['groups'][0]
 assert g['keywords']==[dict(text='bag',match='EXACT',bid=.4)] and g['negative_asins']==['B0TEST0004']
 data=dict(**g,profile_id=PID,mode='campaign',copy_source=source,campaign=draft['campaign'],targeting='MANUAL',state='PAUSED',extra_groups=[{**g,'name':'第二组','paused':True}])
 save_profile(dict(profileId='222',countryCode='DE',currencyCode='EUR',timezone='Europe/Berlin'),'DemoStoreD')
 assert preview({**data,'profile_id':'222'}).status_code==422
 assert preview({**data,'products':[dict(sku='unknown')]}).status_code==422
 r=preview(data);assert r.status_code==200,r.text
 assert not calls
 confirm(r.json()['id'])
 assert status(r.json()['id'])['status']=='succeeded'
 assert [d['name'] for k,d,c in calls if k=='adgroup' and c]==['橙色广告组','第二组']
 assert len([1 for k,d,c in calls if k=='campaign'])==1 and calls[0][1]['state']=='PAUSED'
 assert [k for k,d,c in calls if not c]==['adgroup']

def test_copy_auto_other_site(monkeypatch):
 from app.advertising import save_entities,save_profile
 seed();calls=fake(monkeypatch)
 save_entities(PID,'campaign',[dict(campaignId='1',name='自动',state='ENABLED',targetingType='AUTO',budget={'budget':2})])
 save_entities(PID,'target',[dict(campaignId='1',adGroupId='3',targetId='7',state='ENABLED',expression=[{'type':next(iter(creation.AUTO))}],bid=.35)])
 save_profile(dict(profileId='222',countryCode='DE',currencyCode='EUR',timezone='Europe/Berlin'),'DemoStoreD')
 # The destination has not synced this SKU yet.
 source=dict(profile_id=PID,campaign_id='1')
 draft=client.get('/api/advertising/create/copy',params=source).json()
 g=draft['groups'][0]
 assert g['auto_targets'][0]['bid']==.35 and not g['auto_targets'][1]['enabled']
 r=preview(dict(**g,profile_id='222',mode='campaign',copy_source=source,campaign=draft['campaign'],targeting='AUTO',state='PAUSED'))
 assert r.status_code==200,r.text
 assert not calls

@pytest.mark.parametrize('targeting',['AUTO','MANUAL'])
def test_group_to_campaign_isolated_and_locked(monkeypatch,targeting):
 from app.advertising import save_entities,save_profile
 seed();calls=fake(monkeypatch)
 save_entities(PID,'campaign',[dict(campaignId='1',name='原活动',state='ENABLED',targetingType=targeting,budget={'budget':5},dynamicBidding={'strategy':'MANUAL'})])
 for kind,fields in [('adgroup',{}),('ad',{}),('keyword' if targeting=='MANUAL' else 'target',
      dict(keywordText='bag',matchType='EXACT') if targeting=='MANUAL' else dict(expression=[{'type':next(iter(creation.AUTO))}]))]:
  rows=[]
  for gid in ('3','4'):
   r=dict(campaignId='1',adGroupId=gid,state='ENABLED',**fields)
   r[creation.IDS[kind]]=gid
   if kind=='adgroup':r.update(name='广告组'+gid,defaultBid=.3)
   elif kind=='ad':r.update(sku='FX-Test' if gid=='3' else 'Other',asin='B0TEST0003')
   else:r.update(bid=.35 if gid=='3' else .55)
   rows.append(r)
  save_entities(PID,kind,rows)
 source=dict(profile_id=PID,campaign_id='1',adgroup_id='3')
 url='/api/advertising/create/copy'
 assert client.get(url,params={**source,'adgroup_id':'missing'}).status_code==404
 draft=client.get(url,params=source).json()
 assert draft['campaign']['name']=='广告组3（副本）' and draft['campaign']['dailyBudget']==5
 g,=draft['groups']
 assert g['name']=='广告组3' and [r['sku'] for r in g['products']]==['FX-Test']
 assert [r['bid'] for r in g['keywords']+g['auto_targets'] if r['bid']]==[.35]
 data=dict(**g,profile_id=PID,mode='campaign',copy_source=source,campaign=draft['campaign'],targeting=targeting,state='PAUSED')
 for pid,country in [('222','FR'),('333','DE')]:
  save_profile(dict(profileId=pid,countryCode=country,currencyCode='EUR',timezone='Europe/Paris'),'DemoStoreD')
  denied=preview({**data,'profile_id':pid})
  assert denied.status_code==422 and '原店铺' in denied.text
 assert preview({**data,'extra_groups':[{**g,'name':'别的组'}]}).status_code==422
 r=preview(data);assert r.status_code==200,r.text
 assert not calls
 confirm(r.json()['id'])
 assert status(r.json()['id'])['status']=='succeeded'
 assert [(k,d['name']) for k,d,c in calls if c and k in ('campaign','adgroup')]==[('campaign','广告组3（副本）'),('adgroup','广告组3')]
 assert all(d.get('campaignId')!='1' and d.get('adGroupId')!='3' for k,d,c in calls)

def test_batch_copy_groups_one_campaign(monkeypatch):
 from app.advertising import save_entities
 seed();calls=fake(monkeypatch)
 campaigns=[dict(campaignId=i,name='活动'+i,targetingType='MANUAL',state='ENABLED',budget={'budget':int(i)+2},dynamicBidding={'strategy':'MANUAL'}) for i in ('1','2')]
 save_entities(PID,'campaign',campaigns)
 parents=[dict(campaignId='2',adGroupId='g'+i,state='ENABLED') for i in ('1','2')]
 groups=[dict(**r,name='广告组',defaultBid=.3) for r in parents]
 save_entities(PID,'adgroup',groups)
 save_entities(PID,'ad',[dict(**r,adId='a'+r['adGroupId'],sku='FX-Test',asin='B0TEST0003') for r in parents])
 save_entities(PID,'keyword',[dict(**r,keywordId='k'+r['adGroupId'],keywordText='word'+r['adGroupId'][-1],matchType='EXACT',bid=.2) for r in parents])
 source=dict(profile_id=PID,campaign_id='2',adgroup_id='g2',extra_adgroup_ids=['g1'])
 def copy_groups(**changes):
  return client.post('/api/advertising/create/copy-groups',headers=HEAD,json={**source,**changes})
 assert copy_groups(extra_adgroup_ids=['g2']).status_code==422
 assert copy_groups(extra_adgroup_ids=['unknown']).status_code==404
 draft=copy_groups().json()
 assert draft['campaign']['dailyBudget']==4
 first,second=draft['groups']
 assert [g['name'] for g in draft['groups']]==['广告组','广告组（2）']
 assert [g['keywords'][0]['text'] for g in draft['groups']]==['word2','word1']
 data=dict(**first,profile_id=PID,mode='campaign',copy_source=source,campaign=draft['campaign'],targeting='MANUAL',state='PAUSED',extra_groups=[second])
 # Even two manual campaigns in the same profile cannot be combined.
 save_entities(PID,'adgroup',[{**groups[0],'campaignId':'1'},groups[1]])
 for response in (copy_groups(),preview(data)):
  assert response.status_code==422 and '同一个广告活动' in response.text
 save_entities(PID,'adgroup',groups)
 r=preview(data);assert r.status_code==200,r.text
 assert not calls
 confirm(r.json()['id'])
 assert status(r.json()['id'])['status']=='succeeded'
 assert sum(k=='campaign' and c for k,d,c in calls)==1
 assert [d['campaignId'] for k,d,c in calls if k=='adgroup' and c]==['10','10']
 assert [(d['adGroupId'],d['keywordText']) for k,d,c in calls if k=='keyword']==[('11','word2'),('111','word1')]
 assert [d['adGroupId'] for k,d,c in calls if k=='ad']==['11','111']


def test_vendor_copy_asin_only(monkeypatch):
 from app.advertising import save_entities,save_profile
 seed();calls=fake(monkeypatch)
 save_profile(dict(profileId=PID,countryCode='FR',currencyCode='EUR',timezone='Europe/Paris',accountInfo={'type':'vendor'}),'DemoStoreD')
 save_entities(PID,'campaign',[dict(campaignId='1',name='自动',state='ENABLED',targetingType='AUTO',dynamicBidding={'strategy':'MANUAL'},budget={'budget':2})])
 save_entities(PID,'target',[dict(campaignId='1',adGroupId='3',targetId='7',state='ENABLED',expression=[{'type':next(iter(creation.AUTO))}],bid=.35)])
 save_entities(PID,'ad',[dict(adId=str(i),campaignId='1',adGroupId='3',asin='B0TEST000'+str(i-1),state='ENABLED') for i in range(4,8)])
 source=dict(profile_id=PID,campaign_id='1')
 draft=client.get('/api/advertising/create/copy',params=source).json()
 g=draft['groups'][0]
 assert not draft['warnings'] and len(g['products'])==4
 data=dict(**g,profile_id=PID,mode='campaign',copy_source=source,campaign=draft['campaign'],targeting='AUTO',state='PAUSED')
 assert preview({**data,'products':[dict(sku='',asin='B0TEST9999')]}).status_code==422
 r=preview(data)
 assert r.status_code==200,r.text
 assert r.json()['plan']['products']==g['products']
 save_profile(dict(profileId='222',countryCode='DE',currencyCode='EUR',timezone='Europe/Berlin',accountInfo={'type':'vendor'}),'DemoStoreD')
 assert preview({**data,'profile_id':'222'}).json()['plan']['products']==g['products']
 save_profile(dict(profileId='333',countryCode='DE',currencyCode='EUR',timezone='Europe/Berlin',accountInfo={'type':'seller'}),'DemoStoreD')
 seller={**data,'profile_id':'333','products':[g['products'][0]]}
 assert preview(seller).status_code==422
 save_entities('333','ad',[dict(adId='33',campaignId='20',adGroupId='30',sku='DE-SKU',asin='B0TEST0003',state='ENABLED')])
 assert preview(seller).json()['plan']['products']==[dict(sku='DE-SKU',asin='B0TEST0003')]
 r=preview({**data,'products':[dict(sku='',asin='B0TEST0003')]})
 confirm(r.json()['id'])
 assert [d.get('asin') for k,d,_ in calls if k=='ad' and 'sku' not in d]==['B0TEST0003']
