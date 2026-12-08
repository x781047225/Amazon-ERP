"""Loopback UI fixtures. Imported only by mobile_auth_server, never production."""
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select
from app.db import Session,engine
from app.models import Listing,ListingInventory,Order,Item,AdsEntity,User,now
from app.access_models import Role,UserRole
from app.permissions import ALL
from app.settings import MARKETS
from app.advertising import save_profile,save_entities,IDS
from app.ads_workspace import persist_days
from app import ads_workspace,ads_search_actions
assert engine.url.database=='amazon_erp_mobile_ui_test', 'Never seed a real database'
STORE='MobileTestStore';PID='9999990000000001';ASIN='B0MOBILE01'
with Session.begin() as db:
    role=db.scalar(select(Role).where(Role.name=='Mobile UI test'))
    if not role:role=Role(name='Mobile UI test',permissions=[p for p in ALL if p.split('.')[0] in ('home','orders','listing','advertising')]);db.add(role);db.flush()
    user=db.scalar(select(User).where(User.username=='mobile-test'))
    if not db.get(UserRole,(user.id,role.id)):db.add(UserRole(user_id=user.id,role_id=role.id))
    listing=db.scalar(select(Listing).where(Listing.store==STORE,Listing.sku=='MOBILE-TEST-SKU'))
    if not listing:
        offer={'marketplace_id':MARKETS['UK'],'currency':'GBP','audience':'ALL','our_price':[{'schedule':[{'value_with_tax':8.99}]}]}
        listing=Listing(store=STORE,marketplace='UK',sku='MOBILE-TEST-SKU',asin=ASIN,product_type='TABLECLOTH',title='移动端验收桌布（隔离测试数据）',attributes={'purchasable_offer':[offer]},listing_data={'summaries':[{'marketplaceId':MARKETS['UK'],'asin':ASIN,'itemName':'移动端验收桌布','status':['BUYABLE']}],'issues':[]},fingerprint='f'*64)
        db.add(listing);db.flush()
        db.add(ListingInventory(listing_pk=listing.id,data={'asin':ASIN,'sellerSku':listing.sku,'inventoryDetails':{'fulfillableQuantity':32,'inboundWorkingQuantity':0,'inboundShippedQuantity':60,'inboundReceivingQuantity':5,'reservedQuantity':{'pendingTransshipmentQuantity':2,'fcProcessingQuantity':3}}},synced_at=now()))
    if not db.scalar(select(Order.id).where(Order.store==STORE)):
        for i in range(7):
            stamp=now()-timedelta(days=i,hours=1)
            order=Order(store=STORE,marketplace='UK',order_id='MOBILE-UI-'+str(i),purchased_at=stamp,updated_at=stamp,status='Shipped',amount=17.98,currency='GBP',quantity=2)
            db.add(order);db.flush();db.add(Item(order_pk=order.id,item_id='i'+str(i),sku=listing.sku,asin=ASIN,title=listing.title,quantity=2,amount=17.98,currency='GBP'))
save_profile({'profileId':PID,'countryCode':'UK','currencyCode':'GBP','timezone':'Europe/London','accountInfo':{'type':'seller','name':'Mobile isolated test'}},STORE)
save_entities(PID,'campaign',[{'campaignId':'101','name':'桌布 · 自动探索','state':'ENABLED','targetingType':'AUTO','budget':{'budget':20,'budgetType':'DAILY'}},{'campaignId':'102','name':'桌布 · 手动精准','state':'ENABLED','targetingType':'MANUAL','budget':{'budget':15,'budgetType':'DAILY'}}])
save_entities(PID,'adgroup',[{'campaignId':cid,'adGroupId':gid,'name':'核心投放组','state':'ENABLED','defaultBid':.35} for cid,gid in [('101','201'),('102','202')]])
save_entities(PID,'ad',[{'campaignId':cid,'adGroupId':gid,'adId':aid,'sku':'MOBILE-TEST-SKU','asin':ASIN,'state':'ENABLED'} for cid,gid,aid in [('101','201','301'),('102','202','302')]])
save_entities(PID,'target',[{'campaignId':'101','adGroupId':'201','targetId':'401','state':'ENABLED','bid':.35,'expressionType':'AUTO','expression':[{'type':'ASIN_SUBSTITUTE_RELATED'}]}])
save_entities(PID,'keyword',[{'campaignId':'102','adGroupId':'202','keywordId':'402','state':'ENABLED','bid':.35,'keywordText':'tablecloth','matchType':'EXACT'}])
a=now().date()-timedelta(days=6);b=now().date()
for level in ['campaign','adgroup','ad','target','search','placement']:
    rows=[]
    for i in range(7):
        day=a+timedelta(days=i)
        for cid,gid,aid,kid in [('101','201','301','401'),('102','202','302','402')]:
            rows.append({'date':str(day),'campaignId':cid,'adGroupId':gid,'adId':aid,'keywordId':kid,'keyword':'tablecloth','searchTerm':'sage green tablecloth','placementClassification':'Top of Search on-Amazon','cost':3+i/10,'clicks':10+i,'impressions':300+i*20,'purchases7d':2,'sales7d':17.98})
    persist_days(PID,level,a,b,rows)
class FakeAdsClient:
    """No network methods: writes only produce replies for isolated local handlers."""
    def __init__(self,pid):
        assert pid==PID;self.pid=pid
    def close(self):pass
    def list(self,kind,filters=None):
        with Session() as db:
            rows=[dict(r.data) for r in db.scalars(select(AdsEntity).where(AdsEntity.profile_id==self.pid,AdsEntity.kind==kind))]
        if (filters or {}).get('adGroupIdFilter'):rows=[r for r in rows if r.get('adGroupId') in filters['adGroupIdFilter']['include']]
        return rows
    def update_one(self,kind,payload,create=False):return {IDS[kind]:str(uuid4().int)[:15] if create else payload[IDS[kind]]}
    def request(self,method,path,body,mime):
        assert path=='/sp/targets/bid/recommendations'
        return {'bidRecommendations':[{'theme':'CONVERSION_OPPORTUNITIES','bidRecommendationsForTargetingExpressions':[{'targetingExpression':e,'bidValues':[{'suggestedBid':v} for v in [.25,.35,.5]]} for e in body['targetingExpressions']]}]}
ads_workspace.Client=FakeAdsClient
ads_search_actions.Client=FakeAdsClient
