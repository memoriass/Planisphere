"""Snapshot-bounded historical local tagging with a persistent cursor."""
from datetime import timedelta
import uuid

from flask import abort
import sqlalchemy as sa

import app.albums.albums as albums
import app.metadata.local_tag_policy as local_tag_policy
import app.metadata.local_tagger as local_tagger
import app.metadata.metadata_schedule as metadata_schedule
import app.metadata.metadata_scope as metadata_scope
from database.models import LocalTagBackfill, LocalTagJob, LocalTagPreview, Media, now


def scope_sql(scope, *, count=False):
    branch, _ = metadata_scope.branch(scope)
    selected = ("count(*) FILTER (WHERE m.status = 'ready' AND m.ready_at <= :snapshot_at), "
                "coalesce(max(m.post_id),0)" if count else "m.post_id")
    tail = "" if count else (" AND m.status = 'ready' AND m.ready_at <= :snapshot_at "
                             "AND m.post_id > :cursor AND m.post_id <= :max_id ORDER BY m.post_id LIMIT 20")
    return sa.text(f"{branch}SELECT {selected} FROM gallery_media m JOIN gallery_album a ON a.id=m.album_id "
                   f"WHERE a.owner_id=:owner AND m.album_id IN (SELECT id FROM branch){tail}")


def scope_params(scope, owner_id):
    _, params = metadata_scope.branch(scope)
    return {"owner": owner_id, **params}


def summary(session, task):
    counts = dict(session.execute(sa.select(LocalTagJob.status, sa.func.count()).join(
        Media, Media.post_id == LocalTagJob.media_id).where(
        LocalTagJob.owner_id == task.owner_id, LocalTagJob.policy_version == task.policy_version,
        LocalTagJob.media_id <= task.snapshot_max_id, Media.ready_at <= task.snapshot_at)
        .group_by(LocalTagJob.status)).all())
    return {"id": task.id, "status": task.status, "cursor": task.cursor,
            "total": task.total, "queued": task.queued,
            "completed": counts.get("ready", 0), "failed": counts.get("failed", 0)}


def preview(session, owner_id, data):
    policy = local_tag_policy.policy_for(session, owner_id)
    if (not isinstance(data, dict) or set(data) != {"version"} or
            data["version"] != policy.version or not local_tag_policy.valid(session, policy)):
        abort(409, description="请先启用当前本地打标策略。")
    snapshot_at = now()
    ready, max_id = session.execute(scope_sql(policy.active["scope"], count=True),
        {**scope_params(policy.active["scope"], owner_id), "snapshot_at": snapshot_at}).one()
    item = LocalTagPreview(id=uuid.uuid4().hex, owner_id=owner_id, kind="backfill",
        policy_version=policy.version, model_revision=local_tagger.MODEL_REVISION,
        snapshot_max_id=max_id, snapshot_at=snapshot_at, ready_count=ready,
        expires_at=now() + timedelta(minutes=10))
    session.add(item)
    session.flush()
    return {"previewId": item.id, "expiresAt": item.expires_at.isoformat(),
            "readyCount": ready, "snapshotMaxMediaId": max_id,
            "scope": policy.active["scope"], "modelRevision": local_tagger.MODEL_REVISION}


def create(session, owner_id, data):
    policy, item = local_tag_policy.require_preview(session, owner_id, data, "backfill")
    if not local_tag_policy.valid(session, policy):
        abort(409, description="本地打标策略已暂停或失效。")
    albums.lock_owner(session, owner_id)
    active = session.scalar(sa.select(LocalTagBackfill.id).where(
        LocalTagBackfill.owner_id == owner_id,
        LocalTagBackfill.status.in_(("running", "paused", "draining"))).limit(1))
    if active:
        abort(409, description="已有运行中的本地打标历史任务。")
    task = LocalTagBackfill(id=uuid.uuid4().hex, owner_id=owner_id,
        policy_version=policy.active_version, snapshot_max_id=item.snapshot_max_id,
        snapshot_at=item.snapshot_at, total=item.ready_count)
    session.add(task)
    session.delete(item)
    session.flush()
    return summary(session, task)


def latest(session, owner_id):
    item = session.scalar(sa.select(LocalTagBackfill).where(
        LocalTagBackfill.owner_id == owner_id).order_by(LocalTagBackfill.created_at.desc()).limit(1))
    return summary(session, item) if item else None


def control(session, owner_id, task_id, action):
    item = session.get(LocalTagBackfill, task_id, with_for_update=True)
    if not item or item.owner_id != owner_id:
        abort(404, description="找不到本地打标历史任务。")
    if action == "pause" and item.status in ("running", "draining"):
        item.status = "paused"
    elif action == "resume" and item.status == "paused":
        policy = local_tag_policy.policy_for(session, owner_id)
        if item.policy_version != policy.active_version or not local_tag_policy.valid(session, policy):
            abort(409, description="打标策略已失效，请重新确认。")
        item.status = "draining" if item.dispatch_done else "running"
    elif action == "cancel" and item.status in ("running", "paused", "draining"):
        item.status = "cancelled"
        session.execute(sa.update(LocalTagJob).where(LocalTagJob.backfill_id == item.id,
            LocalTagJob.status == "queued").values(status="cancelled", updated_at=now()))
    else:
        abort(409, description="此历史任务目前不能执行该操作。")
    item.updated_at = now()
    session.flush()
    return summary(session, item)


def finish_if_drained(session, job):
    session.flush()  # Gallery sessions disable autoflush; include this job's terminal status.
    tasks = session.scalars(sa.select(LocalTagBackfill).where(
        LocalTagBackfill.owner_id == job.owner_id,
        LocalTagBackfill.policy_version == job.policy_version,
        LocalTagBackfill.snapshot_max_id >= job.media_id,
        LocalTagBackfill.status == "draining").with_for_update()).all()
    for task in tasks:
        if session.scalar(sa.select(Media.ready_at).where(Media.post_id == job.media_id)) > task.snapshot_at:
            continue
        pending = session.scalar(sa.select(LocalTagJob.id).join(Media, Media.post_id == LocalTagJob.media_id).where(
            LocalTagJob.owner_id == task.owner_id, LocalTagJob.policy_version == task.policy_version,
            LocalTagJob.media_id <= task.snapshot_max_id, Media.ready_at <= task.snapshot_at,
            LocalTagJob.status.in_(("queued", "running"))).limit(1))
        if pending is None:
            task.status, task.updated_at = "completed", now()


def dispatch_one(session):
    item = session.scalar(sa.select(LocalTagBackfill).where(
        LocalTagBackfill.status == "running",
        sa.or_(LocalTagBackfill.next_at.is_(None), LocalTagBackfill.next_at <= now()))
        .order_by(LocalTagBackfill.created_at).with_for_update(skip_locked=True).limit(1))
    if not item:
        return False
    albums.lock_owner(session, item.owner_id)
    policy = session.get(local_tag_policy.LocalTagPolicy, item.owner_id)
    if not local_tag_policy.valid(session, policy) or item.policy_version != policy.active_version:
        item.next_at, item.updated_at = now() + timedelta(minutes=1), now()
        return True
    opened, next_at = metadata_schedule.window(policy.active["schedule"])
    if not opened:
        item.next_at, item.updated_at = next_at, now()
        return True
    item.next_at = None
    ids = session.scalars(scope_sql(policy.active["scope"]), {
        **scope_params(policy.active["scope"], item.owner_id), "cursor": item.cursor,
        "max_id": item.snapshot_max_id, "snapshot_at": item.snapshot_at}).all()
    for media_id in ids:
        if local_tag_policy.enqueue(session, session.get(Media, media_id), policy, backfill_id=item.id):
            item.queued += 1
        item.cursor = media_id
    if len(ids) < 20 or item.cursor >= item.snapshot_max_id:
        item.dispatch_done = True
        item.status = "draining"
        pending = session.scalar(sa.select(LocalTagJob.id).join(Media, Media.post_id == LocalTagJob.media_id).where(
            LocalTagJob.owner_id == item.owner_id, LocalTagJob.policy_version == item.policy_version,
            LocalTagJob.media_id <= item.snapshot_max_id, Media.ready_at <= item.snapshot_at,
            LocalTagJob.status.in_(("queued", "running"))).limit(1))
        if pending is None:
            item.status = "completed"
    item.updated_at = now()
    return True
