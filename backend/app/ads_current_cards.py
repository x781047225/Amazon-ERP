"""Small, read-only refresh for the campaigns visible on a mobile screen."""
import hashlib
import json
from datetime import datetime
from pydantic import BaseModel,Field
from sqlalchemy import select
from .advertising import router,profile_checked
from .ads_client import Client
from .ads_live import save_campaigns
from .ads_serving import delivery
from .amazon import redis
from .db import Session,engine
from .models import AdsEntity,now
from .ads_today_spend import spend_fields,ensure_today_report
from .task_delivery import RELEASE
from uuid import uuid4

class CurrentCampaigns(BaseModel):
    profile_id:str
    campaign_ids:list[str]=Field(min_length=1,max_length=50)
    force:bool=False

def snapshot(profile_id,ids):
    with Session() as db:
        profile=profile_checked(db,profile_id)
        fields=spend_fields(db,profile,now())
        rows=[]
        for e in db.scalars(select(AdsEntity).where(AdsEntity.profile_id==profile_id,AdsEntity.kind=='campaign',AdsEntity.entity_id.in_(ids))):
            rows.append({'id':e.entity_id,'profile_id':profile_id,'state':e.state,'state_updated_at':e.synced_at,
                         'budget':(e.data.get('budget') or {}).get('budget'),**delivery(e),
                         **fields(e.entity_id)})
        return rows

@router.post('/campaign-current')
def current_campaigns(body:CurrentCampaigns):
    # Authorize before accessing cache or Amazon. This endpoint only reads Amazon.
    with Session() as db:profile=profile_checked(db,body.profile_id)
    spend_status=ensure_today_report(profile,now())
    ids=sorted(set(body.campaign_ids))
    key='erp:ads-cards:'+engine.url.database+':'+body.profile_id+':'+hashlib.sha256(json.dumps(ids).encode()).hexdigest()[:32]
    checked=redis.get(key);status='succeeded';message=''
    if not checked or (now()-datetime.fromisoformat(checked)).total_seconds()>=(15 if body.force else 60):
        token=str(uuid4());active=key+':active'
        if redis.set(active,token,nx=True,ex=600):
            c=None
            try:
                started=now();c=Client(body.profile_id,fast_read=True)
                result=c.list('campaign',{'campaignIdFilter':{'include':ids}})
                # Never refresh other campaigns even if an upstream response is broad.
                save_campaigns(body.profile_id,[r for r in result if str(r.get('campaignId')) in ids],started)
                if set(str(r.get('campaignId')) for r in result)>=set(ids):
                    checked=now().isoformat();redis.set(key,checked,ex=120)
                else:
                    status='failed';message='部分活动状态暂未读取，显示上次读取结果'
            except Exception:
                status='failed';message='当前状态暂未更新，显示上次读取结果'
            finally:
                if c:c.close()
                redis.eval(RELEASE,1,active,token)
        else:status='running'
    rows=snapshot(body.profile_id,ids)
    for row in rows:
        if spend_status!='available':row['spend_status']=spend_status
    return {'status':status,'checked_at':checked,'message':message,'rows':rows}
