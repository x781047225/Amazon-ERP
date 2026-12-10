"""ERP-only advertising account operation settings, stored with the profile."""
from fastapi import HTTPException
from sqlalchemy import select
from .db import Session
from .models import AccessAudit, AdsChange, AdsProfile
from .ads_strategy_models import AdsStrategyBinding

DISABLED_KEY = '_erp_operations_disabled'


def disabled_ads_profile_ids():
    with Session() as db:
        return frozenset(db.scalars(select(AdsProfile.id).where(
            AdsProfile.data[DISABLED_KEY].as_boolean().is_(True)
        )))


def set_operations_enabled(db, profile_id, enabled, actor, stores):
    profile = db.get(AdsProfile, profile_id, with_for_update=True)
    if not profile or profile.account not in stores:
        raise HTTPException(404, '广告账户不存在')
    before = not profile.data.get(DISABLED_KEY, False)
    if before == enabled:
        return
    if not enabled:
        active = db.scalar(select(AdsStrategyBinding.id).where(
            AdsStrategyBinding.profile_id == profile_id,
            AdsStrategyBinding.active.is_(True)
        ).limit(1))
        if active:
            raise HTTPException(409, '此账户还有启用的广告策略，请先移除策略绑定')
        writing = db.scalar(select(AdsChange.id).where(
            AdsChange.profile_id == profile_id,
            AdsChange.status.in_(['sending', 'unknown'])
        ).limit(1))
        if writing:
            raise HTTPException(409, '此账户有正在提交或待核对的广告修改，请先处理')
    profile.data = {**profile.data, DISABLED_KEY: not enabled}
    db.add(AccessAudit(actor=actor, action='ads_profile_operations_update', target=profile_id,
                       detail={'store':profile.account,'country':profile.country,
                               'before':before,'after':enabled}))
