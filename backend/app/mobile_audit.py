"""Persistent mobile request provenance; never store credentials or request bodies.

HTTP acceptance is separate from completion of an asynchronous business task.
The client header classifies the UI, and does not grant any permission.
"""
from fastapi import HTTPException
from sqlalchemy import select, func
from .db import Session
from .models import AccessAudit, now


def is_mobile(request, principal=None):
    return request.headers.get('x-erp-client') == 'mobile' and not (principal or {}).get('token_id')


def detail_for(p, method, path):
    return {'source': 'mobile', 'source_label': '移动端', 'user_id': p['id'],
            'method': method, 'path': path, 'status': 'started'}


def login_record(db, p):
    detail = detail_for(p, 'POST', '/api/auth/login')
    detail.update(status=200, finished_at=now().isoformat())
    db.add(AccessAudit(actor=p['username'], action='mobile_login', target=str(p['id']), detail=detail))


def begin(p, request):
    with Session.begin() as db:
        row = AccessAudit(actor=p['username'], action='mobile_write', target=str(p['id']),
                          detail=detail_for(p, request.method, request.url.path))
        db.add(row)
        db.flush()
        return row.id


def finish(pk, status):
    with Session.begin() as db:
        row = db.get(AccessAudit, pk)
        row.detail = {**row.detail, 'status': status, 'finished_at': now().isoformat()}


def history(p, page, page_size):
    from .models import AdsChange, ListingEvent, ListingSubmission
    if not p or p.get('token_id'):
        raise HTTPException(401, '请登录后查看移动端操作记录')
    filters = [AccessAudit.detail['source'].astext == 'mobile', AccessAudit.detail['user_id'].astext == str(p['id'])]
    with Session() as db:
        total = db.scalar(select(func.count()).select_from(AccessAudit).where(*filters))
        rows = list(db.scalars(select(AccessAudit).where(*filters).order_by(AccessAudit.id.desc()).offset((page-1)*page_size).limit(page_size)))
        ids=[str(r.id) for r in rows];jobs={i:[] for i in ids}
        for a in db.scalars(select(AdsChange).where(AdsChange.before['_mobile_audit_id'].astext.in_(ids))):
            jobs[str(a.before['_mobile_audit_id'])].append({'id':a.id,'kind':a.kind,'name':a.before.get('_name','广告操作'),'status':a.status,'message':a.error,'changes':a.changes,'before':{k:v for k,v in a.before.items() if not k.startswith('_')}})
        for e in db.scalars(select(ListingEvent).where(ListingEvent.detail['mobile_audit_id'].astext.in_(ids))):
            sub=db.get(ListingSubmission,e.detail.get('submission_id')) if e.detail.get('submission_id') else None
            jobs[str(e.detail['mobile_audit_id'])].append({'id':sub.id if sub else str(e.id),'kind':e.action,'name':'商品修改','status':sub.status if sub else e.detail.get('status','saved'),'message':sub.message if sub else None,'changes':e.detail.get('after',{}),'before':e.detail.get('before',{})})
        return {'total':total,'rows':[dict(id=r.id,actor=r.actor,action=r.action,source='mobile',source_label='移动端',detail=r.detail,created_at=r.created_at,jobs=jobs[str(r.id)]) for r in rows]}

# Capture provenance at the request boundary before background tasks lose context.
from sqlalchemy import event
from sqlalchemy.orm import Session as OrmSession
@event.listens_for(OrmSession, 'before_flush')
def stamp_ad_changes(db, context, instances):
    from .auth import principal
    from .models import AdsChange
    p=principal.get() or {}
    if p.get('client_source')!='mobile': return
    for row in db.new:
        if isinstance(row, AdsChange):
            row.before={**(row.before or {}),'_source':'mobile','_source_label':'移动端','_mobile_user_id':p['id'],'_mobile_audit_id':p.get('mobile_audit_id')}
