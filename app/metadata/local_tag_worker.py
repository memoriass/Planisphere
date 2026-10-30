"""Single bounded local ONNX inference lane, independent of metadata jobs."""
from datetime import timedelta
import logging
from time import monotonic
import uuid

import sqlalchemy as sa
from szurubooru import db
from szurubooru.model import User

import app.metadata.local_tag_backfill as local_tag_backfill
import app.metadata.local_tag_policy as local_tag_policy
import app.metadata.local_tag_review as local_tag_review
import app.metadata.local_tagger as local_tagger
import app.metadata.metadata_schedule as metadata_schedule
from database.models import Account, LocalTagBackfill, LocalTagJob, LocalTagPolicy, Media, now

log = logging.getLogger(__name__)


class StopTask(Exception):
    pass


class WaitTask(Exception):
    def __init__(self, when):
        self.when = when


def verify(session, job, *, check_window=True):
    user = session.get(User, job.owner_id)
    account = session.get(Account, job.owner_id)
    policy = session.get(LocalTagPolicy, job.owner_id, populate_existing=True)
    media = session.get(Media, job.media_id, populate_existing=True)
    if (not user or user.rank != User.RANK_ADMINISTRATOR or not account or not account.enabled or
            not local_tag_policy.valid(session, policy, allow_paused=True) or
            job.policy_version != policy.active_version or job.model_revision != local_tagger.MODEL_REVISION or
            not local_tag_policy.in_scope(session, media, policy)):
        raise StopTask()
    if job.backfill_id:
        backfill = session.get(LocalTagBackfill, job.backfill_id, populate_existing=True)
        if not backfill or backfill.status == "cancelled":
            raise StopTask()
        if backfill.status == "paused":
            raise WaitTask(now() + timedelta(minutes=1))
    if policy.paused:
        raise WaitTask(now() + timedelta(minutes=1))
    if check_window:
        opened, next_at = metadata_schedule.window(policy.active["schedule"])
        if not opened:
            raise WaitTask(next_at)
    return media, policy


def run_one():
    session = db.session
    try:
        session.execute(sa.text("SELECT pg_advisory_xact_lock(78141, 0)"))
        busy = session.scalar(sa.select(LocalTagJob.id).where(
            LocalTagJob.status == "running", LocalTagJob.lease_until > now()).limit(1))
        if busy:
            session.rollback()
            return False
        job = session.scalar(sa.select(LocalTagJob).where(sa.or_(
            sa.and_(LocalTagJob.status == "queued",
                    sa.or_(LocalTagJob.next_at.is_(None), LocalTagJob.next_at <= now())),
            sa.and_(LocalTagJob.status == "running", LocalTagJob.lease_until <= now())))
            .order_by(LocalTagJob.created_at, LocalTagJob.id)
            .with_for_update(skip_locked=True).limit(1))
        if not job:
            session.rollback()
            if local_tag_backfill.dispatch_one(session):
                session.commit()
                return True
            session.rollback()
            return False
        claim = uuid.uuid4().hex
        job.status, job.claim, job.lease_until = "running", claim, now() + timedelta(minutes=5)
        job.attempts, job.updated_at = job.attempts + 1, now()
        job_id = job.id
        session.commit()
        started = monotonic()
        try:
            job = session.get(LocalTagJob, job_id)
            media, policy = verify(session, job)
            rules = policy.active.copy()
            session.commit()
            predictions = local_tagger.infer(session, media, rules)
            session.rollback()
            job = session.get(LocalTagJob, job_id, with_for_update=True, populate_existing=True)
            if job.claim != claim:
                session.rollback()
                return True
            _, policy = verify(session, job, check_window=False)
            candidates = local_tag_review.store(session, job, predictions,
                automatic=policy.active["reviewMode"] == "auto_general")
            job.status, job.lease_until, job.error, job.next_at = "ready", None, None, None
            job.candidate_count, job.duration_ms = len(candidates), round((monotonic() - started) * 1000)
            job.updated_at = now()
            local_tag_backfill.finish_if_drained(session, job)
            session.commit()
        except WaitTask as wait:
            session.rollback()
            job = session.get(LocalTagJob, job_id, with_for_update=True)
            if job.claim == claim:
                job.status, job.next_at, job.lease_until = "queued", wait.when, None
                job.attempts, job.updated_at = max(0, job.attempts - 1), now()
            session.commit()
        except StopTask:
            session.rollback()
            job = session.get(LocalTagJob, job_id, with_for_update=True)
            if job.claim == claim:
                job.status, job.lease_until, job.updated_at = "cancelled", None, now()
                local_tag_backfill.finish_if_drained(session, job)
            session.commit()
        except Exception as error:
            session.rollback()
            log.error("Local tagging failed for job %s: %s", job_id, type(error).__name__)
            job = session.get(LocalTagJob, job_id, with_for_update=True)
            if job.claim == claim:
                job.status, job.lease_until = "failed", None
                job.error = f"本地模型处理失败：{type(error).__name__}"[:300]
                job.duration_ms, job.updated_at = round((monotonic() - started) * 1000), now()
                local_tag_backfill.finish_if_drained(session, job)
            session.commit()
        return True
    finally:
        session.remove()
