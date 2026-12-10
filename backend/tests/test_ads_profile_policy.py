from datetime import date
from fastapi import HTTPException
import pytest
from app.ads_client import AdsError, Client
from app.advertising import create_job, save_entities, save_profile
from app.db import Session
from app.models import AdsEntity
from test_advertising import client, seed, PID


def test_disable_profile_preserves_history_and_refresh_does_not_reenable():
    seed()
    vendor={'profileId':'test-vendor','countryCode':'FR','currencyCode':'EUR',
            'timezone':'Europe/Paris','accountInfo':{'type':'vendor'}}
    save_profile(vendor,'DemoStoreD')
    save_entities('test-vendor','campaign',[{'campaignId':'9','name':'Old Vendor','state':'PAUSED'}])
    path='/api/settings/ads-accounts/test-vendor'
    header={'X-ERP-Client':'web'}
    response=client.post(path,json={'enabled':False},headers=header)
    assert response.status_code==200,response.text
    assert [p['id'] for p in client.get('/api/advertising/profiles').json()['profiles']]==[PID]
    assert client.get('/api/advertising/entities?profile_id=test-vendor').status_code==404
    assert client.get('/api/advertising/entities?profile_id='+PID).status_code==200
    with pytest.raises(AdsError,match='停用'):
        Client('test-vendor')
    with pytest.raises(HTTPException) as exc:
        create_job('test-vendor',date(2026,11,1),date(2026,11,2))
    assert exc.value.status_code==404
    save_profile(vendor,'DemoStoreD')
    rows=client.get('/api/settings/ads-accounts').json()['rows']
    assert [(p['campaign_count'],p['enabled']) for p in rows if p['id']=='test-vendor']==[(1,False)]
    with Session() as db:
        assert db.get(AdsEntity,('test-vendor','campaign','9')).state=='PAUSED'
    assert client.post(path,json={'enabled':True},headers=header).status_code==200
    assert {p['id'] for p in client.get('/api/advertising/profiles').json()['profiles']}=={PID,'test-vendor'}
