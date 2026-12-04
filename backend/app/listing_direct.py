"""Direct template-scoped edits with durable receipts, no preview or automatic retry."""
import copy
from uuid import UUID
from types import SimpleNamespace
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from pydantic import BaseModel,Field,ConfigDict
from .db import Session
from .models import Listing,ListingSubmission,ListingEvent,now
from .listing_editor import compile_changes,EditError,EditConflict
from .listing_audit import record
from . import listing_submit as workflow,listing_amazon
from .listing_write import patch_listing,PatchRejected
from .amazon import redis,AmazonError

class DirectEdit(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:UUID
    expected_version:int=Field(ge=1)
    changes:dict[str,list[dict]]=Field(min_length=1,max_length=500)


def receipt(log_id):
    with Session() as db:
        s=db.get(ListingSubmission,str(log_id))
        row=db.get(Listing,s.listing_pk) if s else None
        if not row or s.kind!='attributes_direct':raise HTTPException(404,'执行日志不存在或无店铺权限')
        event=db.scalar(select(ListingEvent).where(ListingEvent.listing_pk==row.id,ListingEvent.detail['submission_id'].astext==s.id).order_by(ListingEvent.id).limit(1))
        detail=event.detail if event else {}
        return {**workflow.result(s),'log_id':s.id,'request_id':s.id,'store':row.store,'marketplace':row.marketplace,'sku':row.sku,'asin':row.asin,
                'actor':detail.get('actor'),'source':detail.get('source'),'fields':detail.get('fields',[]),
                'amazon_submission_id':(s.response or {}).get('submissionId'),
                'readback_confirmed':s.status=='verified','retry_safe':False,
                'readback_checked_at':(s.response or {}).get('readback_checked_at'),
                'readback_status':(s.response or {}).get('readback_status','not_checked'),
                'status_description':{'checking':'请求已记录，正在核对数据，尚未进入提交阶段','submitting':'已进入提交阶段，等待结果；中断时不得重复提交','accepted':'亚马逊已受理，尚未回读确认','verified':'已回读确认请求属性一致，不代表前台已完成传播','failed':'提交前检查失败，未执行亚马逊修改','rejected':'亚马逊拒绝修改','unknown':'无法确认提交结果，须回读核对，未自动重试'}.get(s.status,s.status)}


def replay(existing,pk,request_hash):
    with Session() as db:
        event=db.scalar(select(ListingEvent).where(ListingEvent.listing_pk==pk,ListingEvent.detail['submission_id'].astext==existing.id).limit(1))
        owner=workflow.preview_owner()
        if existing.listing_pk!=pk or existing.kind!='attributes_direct' or not event or event.detail.get('request_hash')!=request_hash or event.detail.get('user_id')!=(owner or {}).get('user_id'):
            raise EditConflict('请求编号已被使用；同一请求重试必须保持商品、版本和属性参数一致。')
    return receipt(existing.id)


def update(pk,body):
    row,_=workflow.context(pk)  # store-scoped, before creating or replaying a receipt
    sid=str(body.request_id);request_hash=workflow.digest({'listing_pk':pk,**body.model_dump(mode='json')})
    with Session() as db:
        existing=db.get(ListingSubmission,sid)
        if existing:return replay(existing,pk,request_hash)
    # Claim the unique ID before any remote call, including local validation failures.
    try:
        with Session.begin() as db:
            db.add(ListingSubmission(id=sid,listing_pk=pk,kind='attributes_direct',status='checking',product_type=row.product_type,
                                    before=workflow.selected_attrs(row.attributes,body.changes),proposed=copy.deepcopy(body.changes),patches=[],message='请求已记录，正在核对商品与属性。'))
            record(db,pk,'amazon_submit',{'submission_id':sid,'request_hash':request_hash,'fields':list(body.changes),'status':'checking','direct':True})
    except IntegrityError:
        with Session() as db:
            existing=db.get(ListingSubmission,sid)
            if existing:return replay(existing,pk,request_hash)
        raise EditConflict('请求编号已被使用。') from None
    lock=None;locked=False;attempted=False
    try:
        lock=redis.lock('erp:listing:write:'+str(pk),timeout=600,blocking_timeout=0,thread_local=False)
        locked=lock.acquire(blocking=False)
        if not locked:raise EditConflict('此商品有提交或核对正在进行；本次未提交。')
        row,tpl=workflow.context(pk)
        if body.expected_version!=row.version:raise EditConflict('商品快照版本已变化，请读取最新详情后重新编辑。')
        with Session() as db:
            if db.scalar(select(ListingSubmission.id).where(ListingSubmission.listing_pk==pk,ListingSubmission.id!=sid,ListingSubmission.status.in_(['queued','submitting','checking']))):
                raise EditConflict('此商品有其他执行请求尚未结束，请先查询原日志。')
        template=workflow.preview_template(row,tpl)
        # Local validation is not Amazon VALIDATION_PREVIEW and sends no PATCH.
        compile_changes(row,template,body.changes)
        latest=listing_amazon.listing(row.store,row.marketplace,row.sku);workflow.identity(row,latest)
        if workflow.selected_attrs(row.attributes,body.changes)!=workflow.selected_attrs(latest['attributes'],body.changes):
            raise EditConflict('待修改属性已被外部修改，请先读取最新信息。')
        fresh=SimpleNamespace(marketplace=row.marketplace,attributes=latest['attributes'],listing_data=latest,template_error=None)
        proposed,_,_,warnings=compile_changes(fresh,template,body.changes)
        final,patches=workflow.attribute_patches(row,template,latest['attributes'],proposed)
        with Session.begin() as db:
            s=db.get(ListingSubmission,sid);s.before=workflow.selected_attrs(latest['attributes'],final);s.proposed=final;s.patches=patches
            s.status='submitting';s.checked_at=now();s.message='正在提交亚马逊，尚未收到结果。';s.response={'local_warnings':warnings}
        attempted=True  # Persist before dispatch: a crash never permits another PATCH.
        response=patch_listing(row.store,row.marketplace,row.sku,row.product_type,patches,preview=False,validated_attributes=set(proposed))
        with Session.begin() as db:
            s=db.get(ListingSubmission,sid);s.response={**response,'local_warnings':warnings};s.checked_at=now()
            s.status='accepted' if response['status']=='ACCEPTED' else 'rejected'
            s.message='亚马逊已受理，尚未回读确认。' if s.status=='accepted' else '亚马逊未接受修改，请查看 issues。'
    except Exception as exc:
        status='rejected' if attempted and isinstance(exc,PatchRejected) else 'unknown' if attempted else 'failed'
        message=str(exc) if isinstance(exc,(EditError,EditConflict,AmazonError)) else ('执行结果不确定，请查询日志并回读核对；没有自动重试。' if attempted else '提交前检查未完成，未执行亚马逊修改。')
        with Session.begin() as db:
            s=db.get(ListingSubmission,sid);s.status=status;s.message=message;s.checked_at=now()
    finally:
        if locked:
            try:lock.release()
            except Exception:pass
    return receipt(sid)


def verify(log_id):
    current=receipt(log_id)
    if current['status'] in ('accepted','unknown','submitting'):
        try:workflow.verify(current['listing_pk'],str(log_id))
        except (EditError,EditConflict,AmazonError) as exc:
            # Keep the original execution result and persist why this check failed.
            with Session.begin() as db:
                s=db.get(ListingSubmission,str(log_id))
                s.message='本次核对未完成：'+str(exc)
                s.response={**(s.response or {}),'readback_error':str(exc),'readback_request_at':now().isoformat()}
    return receipt(log_id)
