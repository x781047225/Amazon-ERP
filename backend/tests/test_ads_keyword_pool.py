from datetime import date, timedelta
from test_advertising import client, seed, PID
from app.ads_workspace import persist_days
from app.ads_keyword_pool import refresh_pool
from app.tasks import celery

DAY = date(2026,10,1)
BASE = dict(campaignId='1', adGroupId='3')
AD = dict(**BASE, advertisedSku='FX-Test', advertisedAsin='B0TEST0003', clicks=2)
TERM = dict(**BASE, searchTerm=' Red  BAG ', purchases7d=1, sales7d=10, cost=2)


def save(level, rows, day=DAY):
    persist_days(PID,level,day,day,[dict(row,date=str(day)) for row in rows])


def pool(**params):
    result=client.get('/api/advertising/keyword-pool',params=params)
    assert result.status_code==200,result.text
    return result.json()['rows']


def test_weekly_updates_and_corrected_reports():
    seed()
    assert celery.conf.beat_schedule['ads_keyword_pool']['task']=='erp.ads_keyword_pool'
    save('ad',[AD])
    save('search',[TERM,dict(TERM,searchTerm='unused',purchases7d=0)])
    assert refresh_pool()==1 and refresh_pool()==0
    assert pool()[0]['terms']==[dict(term='red bag',cost=2,acos=20)]
    tomorrow=DAY+timedelta(days=1)
    save('ad',[AD],tomorrow)
    save('search',[dict(TERM,searchTerm='red bag',purchases7d=0,sales7d=0,cost=3)],tomorrow)
    save('search',[dict(TERM,cost=1),dict(TERM,searchTerm='blue',sales7d=0)])
    assert refresh_pool()==2
    row,=pool(store='DemoStoreD',country='FR',campaign_id='1',adgroup_id='3')
    assert row['sku']=='FX-Test' and row['asin']=='B0TEST0003'
    assert row['terms']==[dict(term='red bag',cost=4,acos=40),dict(term='blue',cost=2,acos=None)]
    assert not pool(store='DemoStoreA') and not pool(campaign_id='other')
    save('search',[])
    assert refresh_pool()==1 and not pool()


def test_ambiguous_group_never_duplicates_cost():
    seed()
    save('search',[TERM])
    save('ad',[AD,dict(AD,advertisedSku='another')])
    refresh_pool()
    row,=pool()
    assert row['sources']==[dict(campaign_id='1',adgroup_id='3',campaign='橙色袋',adgroup='橙色广告组')]
    assert not row['sku'] and '未归属' in row['name'] and row['terms'][0]['cost']==2
    save('ad',[AD,dict(AD,advertisedSku='another',clicks=0)])
    refresh_pool()
    assert pool()[0]['sku']=='FX-Test'


def test_pool_migration_and_scope(monkeypatch):
    from importlib import import_module
    from alembic.operations import Operations
    from alembic.migration import MigrationContext
    from app.db import engine
    from app import auth
    migration=import_module('migrations.versions.0081_ads_keyword_days')
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
            migration.upgrade()
    seed()
    save('search',[TERM])
    refresh_pool()
    assert pool(profile_id=PID)
    actor={'id':4,'username':'limited','is_admin':False,'stores':['DemoStoreA'],'default_store':'DemoStoreA','permissions':['advertising.view','advertising.search.view']}
    monkeypatch.setattr(auth,'resolve_session',lambda r:actor)
    assert not pool(profile_id=PID)
    actor['permissions']=['advertising.view']
    assert client.get('/api/advertising/keyword-pool').status_code==403


def test_multiple_sources_keep_one_product_and_one_term():
    seed()
    other = dict(campaignId='2',adGroupId='99')
    save('search',[TERM,dict(TERM,**other)])
    save('ad',[AD,dict(AD,**other)])
    refresh_pool()
    row,=pool()
    assert row['terms']==[dict(term='red bag',cost=4,acos=20)]
    assert [(s['campaign'],s['adgroup']) for s in row['sources']]==[('橙色袋','橙色广告组'),('其它','99')]
    assert pool(campaign_id='2')[0]['sources']==row['sources'][1:]
