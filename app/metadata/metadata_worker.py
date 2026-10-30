"""Low-priority persistent candidate jobs; no transaction stays open over HTTP I/O."""
from datetime import timedelta
from io import BytesIO
import logging
import uuid

from flask import abort
from PIL import Image
import sqlalchemy as sa
from werkzeug.exceptions import HTTPException

from szurubooru import db
from szurubooru.model import User
import app.metadata.metadata_apply as metadata_apply
import app.metadata.metadata_automation as metadata_automation
import app.metadata.metadata_backfill as metadata_backfill
import app.metadata.metadata_jobs as metadata_jobs
import app.metadata.metadata_providers as metadata_providers
import app.metadata.metadata_schedule as metadata_schedule
import app.metadata.metadata_settings as metadata_settings
from database.models import Account, MetadataAutomationPolicy, MetadataBackfill, MetadataJob, MetadataJobItem, MetadataProvider, now

log = logging.getLogger(__name__)


class PolicyStopped(Exception):
    pass


def verify_scope(session, work, *, check_window=True):
    job = metadata_jobs.require_job(session, work.job_id, work_requester(session, work.job_id))
    user = session.get(User, job.requester_id)
    account = session.get(Account, job.requester_id)
    if not user or user.rank != User.RANK_ADMINISTRATOR or not account or not account.enabled:
        abort(403, description="发起人已失去管理员权限。")
    item = metadata_jobs.allowed_media(session, work.media_id, job.requester_id)
    setting = None
    if job.policy_owner_id is not None:
        if job.backfill_id:
            backfill = session.get(MetadataBackfill, job.backfill_id, populate_existing=True)
            if not backfill or backfill.status == "cancelled":
                raise PolicyStopped()
            if backfill.status == "paused":
                raise metadata_settings.WaitUntil(now() + timedelta(minutes=1))
        policy = session.get(MetadataAutomationPolicy, job.policy_owner_id, populate_existing=True)
        if policy and policy.paused and metadata_automation.valid(session, policy, allow_paused=True):
            raise metadata_settings.WaitUntil(now() + timedelta(minutes=1))
        if not metadata_automation.valid(session, policy) or job.policy_version != policy.active_version or not metadata_automation.in_scope(session, item, policy):
            raise PolicyStopped()
        if check_window:
            opened, next_at = metadata_schedule.window(metadata_automation.complete_draft(policy.active)["schedule"])
            if not opened:
                raise metadata_settings.WaitUntil(next_at)
        if work.provider != "filename":
            setting = session.get(MetadataProvider, work.provider, populate_existing=True)
            if setting.consent_revision != job.provider_versions.get(work.provider):
                raise PolicyStopped()
            if setting.auth_paused:
                raise metadata_settings.WaitUntil(now() + timedelta(minutes=1))
    elif work.provider != "filename":
        setting = session.get(MetadataProvider, work.provider, populate_existing=True)
        if (not setting or setting.version != job.provider_versions.get(work.provider) or
                not metadata_settings.authorized(setting, item, job.requester_id)):
            abort(409, description="提供者配置或授权范围已变化，请重新预览。")
    return item, setting


def work_requester(session, job_id):
    from database.models import MetadataJob
    job = session.get(MetadataJob, job_id)
    return job.requester_id if job else -1


def run_one():
    session = db.session
    try:
        eligible_job = sa.select(MetadataJob.id).outerjoin(MetadataAutomationPolicy,
            MetadataAutomationPolicy.owner_id == MetadataJob.policy_owner_id).outerjoin(MetadataBackfill,
            MetadataBackfill.id == MetadataJob.backfill_id).where(sa.or_(
            MetadataJob.policy_owner_id.is_(None), sa.and_(MetadataAutomationPolicy.enabled.is_(True),
                MetadataAutomationPolicy.paused.is_(False),
                MetadataAutomationPolicy.active_version == MetadataJob.policy_version)),
            sa.or_(MetadataJob.backfill_id.is_(None),
                   MetadataBackfill.status.in_(("running", "draining"))))
        work = session.scalar(sa.select(MetadataJobItem).where(MetadataJobItem.job_id.in_(eligible_job), sa.or_(
            sa.and_(MetadataJobItem.status == "queued",
                    sa.or_(MetadataJobItem.next_at.is_(None), MetadataJobItem.next_at <= now())),
            sa.and_(MetadataJobItem.status == "running", MetadataJobItem.lease_until < now())
        )).order_by(MetadataJobItem.id).with_for_update(skip_locked=True).limit(1))
        if not work:
            session.rollback()
            if metadata_backfill.dispatch_one(session):
                session.commit()
                return True
            session.rollback()
            return False
        claim = uuid.uuid4().hex
        work.status, work.claim = "running", claim
        work.lease_until = now() + timedelta(minutes=3)
        work.attempts += 1
        metadata_jobs.refresh_job(session, work.job_id)
        work_id, provider = work.id, work.provider
        session.commit()

        reserved = False
        setting = None
        try:
            work = session.get(MetadataJobItem, work_id)
            item, setting = verify_scope(session, work)
            if provider == "filename":
                results = metadata_providers.filename(item)
                session.commit()
            else:
                cached = metadata_jobs.cached(session, item, provider, setting.version)
                if cached is not None:
                    results = cached
                    session.commit()
                else:
                    session.commit()
                    setting = metadata_settings.reserve(session, provider)
                    session.commit()
                    reserved = True
                    work = session.get(MetadataJobItem, work_id)
                    item, setting = verify_scope(session, work)
                    session.commit()
                    image = (metadata_providers.reduced_png(session, item)
                             if provider in ("vision", "saucenao") else None)
                    digest = metadata_providers.original_md5(session, item) if provider == "danbooru" else None
                    secret = metadata_settings.key_for(setting)
                    session.commit()
                    results = metadata_providers.request(provider, setting, key=secret,
                                                         digest=digest, image=image)
            work = session.get(MetadataJobItem, work_id, with_for_update=True, populate_existing=True)
            if work.claim != claim:
                if reserved:
                    metadata_settings.finish(session, provider)
                    session.commit()
                session.rollback()
                return True
            item, setting = verify_scope(session, work, check_window=False)
            job = session.get(MetadataJob, work.job_id)
            candidates = metadata_jobs.store_candidates(session, item.post_id, results,
                                                         policy_version=job.policy_version)
            work.result_count = len(candidates)
            if job.policy_owner_id is not None:
                policy = session.get(MetadataAutomationPolicy, job.policy_owner_id)
                if metadata_automation.complete_draft(policy.active)["reviewMode"] == "rules_auto":
                    for candidate in candidates:
                        if candidate.status == "pending":
                            metadata_apply.apply_automatic(session, job.requester_id, item.post_id, candidate,
                                                            policy.active["autoApply"], job.policy_version)
            if provider != "filename" and reserved:
                metadata_jobs.save_cache(session, item, provider, setting.version, results)
                metadata_settings.finish(session, provider)
            work.status, work.error, work.lease_until, work.next_at = "ready", None, None, None
            metadata_jobs.refresh_job(session, work.job_id)
            metadata_backfill.finish_if_drained(session, work.job_id)
            session.commit()
        except metadata_settings.WaitUntil as wait:
            session.rollback()
            work = session.get(MetadataJobItem, work_id, with_for_update=True)
            if reserved:
                metadata_settings.finish(session, provider)
            if work.claim == claim:
                work.status, work.next_at, work.lease_until = "queued", wait.when, None
                work.attempts -= 1
                metadata_jobs.refresh_job(session, work.job_id)
                metadata_backfill.finish_if_drained(session, work.job_id)
            session.commit()
        except PolicyStopped:
            session.rollback()
            work = session.get(MetadataJobItem, work_id, with_for_update=True)
            if work.claim == claim:
                work.status, work.lease_until = "cancelled", None
                metadata_jobs.refresh_job(session, work.job_id)
                metadata_backfill.finish_if_drained(session, work.job_id)
            if reserved:
                metadata_settings.finish(session, provider)
            session.commit()
        except Exception as error:
            session.rollback()
            # Never persist upstream response bodies, URLs with credentials, or exception text.
            reason = (str(error) if isinstance(error, (metadata_providers.ProviderError, HTTPException))
                      else "元数据查询失败，请稍后重试。")[:300]
            retryable = isinstance(error, metadata_providers.ProviderError) and error.retryable
            retry_after = error.retry_after if isinstance(error, metadata_providers.ProviderError) else None
            auth_failure = isinstance(error, metadata_providers.ProviderError) and error.auth_failure
            work = session.get(MetadataJobItem, work_id, with_for_update=True)
            if reserved:
                if auth_failure:
                    metadata_settings.pause_auth(session, provider)
                else:
                    metadata_settings.finish(session, provider, retry_after=retry_after or
                                             setting.cooldown_seconds if retryable else None)
            if work.claim == claim:
                if retryable and setting and work.attempts <= setting.max_retries:
                    work.status = "queued"
                    work.next_at = now() + timedelta(seconds=retry_after or setting.cooldown_seconds)
                else:
                    work.status = "failed"
                work.error, work.lease_until = reason, None
                metadata_jobs.refresh_job(session, work.job_id)
                metadata_backfill.finish_if_drained(session, work.job_id)
            session.commit()
            if not isinstance(error, (metadata_providers.ProviderError, HTTPException)):
                log.exception("Metadata work failed for item %s", work_id)
        return True
    finally:
        session.remove()


def synthetic_png():
    output = BytesIO()
    Image.new("RGB", (16, 16), (80, 120, 160)).save(output, "PNG")
    return output.getvalue()
