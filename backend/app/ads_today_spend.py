"""Today's cached spend and a deduplicated campaign-only report request."""
import math
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo
from sqlalchemy import select,text
from .db import Session
from .models import AdsDay,AdsSync,now


def spend_fields(db,profile,at=None):
    today=(at or now()).astimezone(ZoneInfo(profile.timezone)).date()
    report=db.get(AdsDay,(profile.id,'campaign',today));costs={}
    for row in report.rows if report else []:
        try:value=float(row['cost'])
        except (KeyError,ValueError,TypeError):continue
        if math.isfinite(value) and value>=0:
            cid=str(row.get('campaignId',''));costs[cid]=costs.get(cid,0)+value
    def fields(cid):
        return {'today_spend':costs.get(str(cid)),'spend_date':str(today),
                'spend_updated_at':report.fetched_at if report and str(cid) in costs else None,
                'spend_status':'available' if str(cid) in costs else 'unavailable' if report else 'missing'}
    return fields


def ensure_today_report(profile,at=None):
    at=at or now();today=at.astimezone(ZoneInfo(profile.timezone)).date()
    with Session.begin() as db:
        # Same lock as all other report creation; no duplicate profile jobs.
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':'ads:'+profile.id})
        report=db.get(AdsDay,(profile.id,'campaign',today))
        if report and at-report.fetched_at<timedelta(minutes=15):return 'available'
        active=db.scalar(select(AdsSync).where(AdsSync.profile_id==profile.id,AdsSync.status.in_(['queued','running','waiting'])).limit(1))
        if active:return 'updating'
        recent=db.scalar(select(AdsSync).where(AdsSync.profile_id==profile.id,AdsSync.start_date==today,AdsSync.end_date==today,AdsSync.data['mobile_today_spend'].as_boolean()==True).order_by(AdsSync.created_at.desc()).limit(1))
        if recent and at-recent.created_at<timedelta(minutes=5):return 'failed' if recent.status=='failed' else 'updating'
        db.add(AdsSync(id=str(uuid4()),profile_id=profile.id,start_date=today,end_date=today,status='queued',phase='reports',
            data={'daily':True,'mobile_today_spend':True,'plans':[{'level':'campaign','start':str(today),'end':str(today)}]},created_at=at,updated_at=at))
    # The existing report dispatcher picks this durable job up. Never block cards on Amazon reports.
    return 'updating'
