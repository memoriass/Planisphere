"""Cursor-based historical dispatch and bounded operations lists."""
from datetime import timedelta

from flask import abort
import sqlalchemy as sa

import app.albums.albums as albums
import app.metadata.metadata_automation as automation
import app.metadata.metadata_jobs as metadata_jobs
import app.metadata.metadata_schedule as metadata_schedule
import app.metadata.metadata_scope as metadata_scope
from database.models import Media, MetadataAutomationPreview, MetadataBackfill, MetadataCandidate, MetadataJob, MetadataJobItem, now


def scope_sql(scope, *, count=False):
    branch, _ = metadata_scope.branch(scope)
    selected = ("count(*), count(*) FILTER (WHERE m.status = 'ready' AND m.ready_at <= :snapshot_at), coalesce(max(m.post_id),0)" if count
                else "m.post_id")
    tail = "" if count else (" AND m.status = 'ready' AND m.ready_at <= :snapshot_at "
                             "AND m.post_id > :cursor AND m.post_id <= :max_id ORDER BY m.post_id LIMIT 20")
    return sa.text(f"{branch}SELECT {selected} FROM gallery_media m JOIN gallery_album a ON a.id = m.album_id "
                   f"WHERE a.owner_id = :owner AND m.album_id IN (SELECT id FROM branch){tail}")


def scope_params(scope, owner_id):
    _, params = metadata_scope.branch(scope)
    return {"owner": owner_id, **params}


def summary(session, task):
    counts = session.execute(sa.text("""
        WITH per_media AS (
          SELECT i.media_id, bool_and(i.status = 'ready') AS complete,
                 bool_or(i.status = 'failed') AS failed,
                 bool_and(i.status IN ('ready','failed','cancelled')) AS terminal,
                 coalesce(sum(i.result_count),0) = 0 AS empty
          FROM gallery_metadata_job_item i JOIN gallery_metadata_job j ON j.id = i.job_id
          JOIN gallery_metadata_automation_run r ON r.job_id = j.id
          JOIN gallery_media m ON m.post_id = r.media_id
          WHERE r.owner_id = :owner AND r.policy_version = :version AND r.media_id <= :max_id
            AND m.ready_at <= :snapshot_at
          GROUP BY i.media_id
        ) SELECT count(*) FILTER (WHERE complete),
                 count(*) FILTER (WHERE terminal AND failed),
                 count(*) FILTER (WHERE complete AND empty) FROM per_media
    """), {"owner": task.owner_id, "version": task.policy_version,
            "max_id": task.snapshot_max_id, "snapshot_at": task.snapshot_at}).one()
    return {"id": task.id, "status": task.status, "cursor": task.cursor, "total": task.total,
            "queued": task.queued, "completed": counts[0] or 0,
            "failed": counts[1] or 0, "empty": counts[2] or 0}


def preview(session, owner_id, data):
    policy = automation.policy_for(session, owner_id)
    if set(data) != {"version"} or data["version"] != policy.version or not automation.valid(session, policy):
        abort(409, description="请先启用当前自动策略。")
    scope = policy.active["scope"]
    snapshot_at = now()
    matched, ready, max_id = session.execute(scope_sql(scope, count=True),
        {**scope_params(scope, owner_id), "snapshot_at": snapshot_at}).one()
    item = MetadataAutomationPreview(id=metadata_jobs.uid(), owner_id=owner_id, kind="backfill",
        policy_version=policy.version, provider_revisions=policy.active_provider_revisions,
        snapshot_max_id=max_id, snapshot_at=snapshot_at, matched_count=matched, ready_count=ready,
        expires_at=now() + timedelta(minutes=10))
    session.add(item)
    session.flush()
    return {"previewId": item.id, "expiresAt": item.expires_at.isoformat(), "scope": scope,
            "matchedCount": matched, "readyCount": ready, "snapshotMaxMediaId": max_id,
            "transmissions": automation.transmission(session, policy.active["providers"]),
            "automaticWrites": [key for key, value in policy.active["autoApply"].items() if value]}


def create(session, owner_id, data):
    policy, preview = automation.require_preview(session, owner_id, data, "backfill")
    if not automation.valid(session, policy):
        abort(409, description="自动策略已暂停或失效。")
    albums.lock_owner(session, owner_id)
    active = session.scalar(sa.select(MetadataBackfill).where(MetadataBackfill.owner_id == owner_id,
        MetadataBackfill.policy_version == policy.active_version,
        MetadataBackfill.status.in_(("running", "paused", "draining"))).limit(1))
    if active:
        abort(409, description="此策略已有运行中的历史补齐。")
    task = MetadataBackfill(id=metadata_jobs.uid(), owner_id=owner_id,
        policy_version=policy.active_version, snapshot_max_id=preview.snapshot_max_id,
        snapshot_at=preview.snapshot_at, total=preview.ready_count)
    session.add(task)
    session.delete(preview)
    session.flush()
    return summary(session, task)


def latest(session, owner_id):
    task = session.scalar(sa.select(MetadataBackfill).where(MetadataBackfill.owner_id == owner_id)
        .order_by(MetadataBackfill.created_at.desc()).limit(1))
    return summary(session, task) if task else None


def control(session, owner_id, task_id, action):
    task = session.get(MetadataBackfill, task_id, with_for_update=True)
    if not task or task.owner_id != owner_id:
        abort(404, description="找不到历史补齐任务。")
    if action == "pause" and task.status in ("running", "draining"):
        task.status = "paused"
    elif action == "resume" and task.status == "paused":
        policy = automation.policy_for(session, owner_id)
        if task.policy_version != policy.active_version or not automation.valid(session, policy):
            abort(409, description="策略已失效，请重新确认。")
        task.status = "draining" if task.dispatch_done else "running"
    elif action == "cancel" and task.status in ("running", "paused", "draining"):
        task.status = "cancelled"
        jobs = sa.select(MetadataJob.id).where(MetadataJob.backfill_id == task.id)
        session.execute(sa.update(MetadataJobItem).where(MetadataJobItem.job_id.in_(jobs),
            MetadataJobItem.status == "queued").values(status="cancelled"))
        session.execute(sa.update(MetadataJob).where(MetadataJob.backfill_id == task.id,
            MetadataJob.status == "queued").values(status="cancelled", updated_at=now()))
    else:
        abort(409, description="此任务目前不能执行该操作。")
    task.updated_at = now()
    session.flush()
    return summary(session, task)


def dispatch_one(session):
    task = session.scalar(sa.select(MetadataBackfill).where(MetadataBackfill.status == "running",
        sa.or_(MetadataBackfill.next_at.is_(None), MetadataBackfill.next_at <= now()))
        .order_by(MetadataBackfill.created_at).with_for_update(skip_locked=True).limit(1))
    if not task:
        return False
    albums.lock_owner(session, task.owner_id)
    policy = session.get(automation.MetadataAutomationPolicy, task.owner_id)
    if not automation.valid(session, policy) or task.policy_version != policy.active_version:
        task.status = "paused"
        task.updated_at = now()
        return True
    opened, next_at = metadata_schedule.window(automation.complete_draft(policy.active)["schedule"])
    if not opened:
        task.next_at, task.updated_at = next_at, now()
        return True
    task.next_at = None
    scope = policy.active["scope"]
    ids = session.scalars(scope_sql(scope), {**scope_params(scope, task.owner_id),
        "cursor": task.cursor, "max_id": task.snapshot_max_id,
        "snapshot_at": task.snapshot_at}).all()
    for media_id in ids:
        media = session.get(Media, media_id)
        if automation.enqueue(session, media, policy, backfill_id=task.id):
            task.queued += 1
        task.cursor = media_id
    if len(ids) < 20 or task.cursor >= task.snapshot_max_id:
        task.dispatch_done = True
        task.status = "draining" if task.queued else "completed"
    task.updated_at = now()
    return True


def finish_if_drained(session, job_id):
    from database.models import MetadataAutomationRun
    run = session.scalar(sa.select(MetadataAutomationRun).where(MetadataAutomationRun.job_id == job_id).limit(1))
    if not run:
        return
    task = session.scalar(sa.select(MetadataBackfill).join(Media, Media.post_id == run.media_id).where(
        MetadataBackfill.owner_id == run.owner_id,
        MetadataBackfill.policy_version == run.policy_version,
        MetadataBackfill.snapshot_max_id >= run.media_id,
        Media.ready_at <= MetadataBackfill.snapshot_at,
        MetadataBackfill.status == "draining").with_for_update().limit(1))
    if not task:
        return
    jobs = sa.select(MetadataAutomationRun.job_id).join(Media,
        Media.post_id == MetadataAutomationRun.media_id).where(
        MetadataAutomationRun.owner_id == task.owner_id,
        MetadataAutomationRun.policy_version == task.policy_version,
        MetadataAutomationRun.media_id <= task.snapshot_max_id,
        Media.ready_at <= task.snapshot_at)
    pending = session.scalar(sa.select(MetadataJobItem.id).where(MetadataJobItem.job_id.in_(jobs),
        MetadataJobItem.status.in_(("queued", "running"))).limit(1))
    if pending is None:
        task.status, task.updated_at = "completed", now()


def activity(session, owner_id, state, after, limit):
    if state not in ("review", "failed", "empty", "recent") or after < 0 or not 1 <= limit <= 50:
        abort(400, description="活动筛选或分页无效。")
    policy = session.get(automation.MetadataAutomationPolicy, owner_id)
    if not policy or not policy.active:
        return {"items": [], "next": None}
    branch, scope_binds = metadata_scope.branch(policy.active["scope"])
    condition = ""
    if state == "failed":
        condition = " AND i.status = 'failed'"
    elif state == "empty":
        condition = " AND i.status = 'ready' AND i.result_count = 0"
    elif state == "review":
        condition = """ AND i.status = 'ready' AND i.result_count > 0 AND EXISTS (
          SELECT 1 FROM gallery_metadata_candidate c WHERE c.media_id = i.media_id
          AND c.provider = i.provider AND c.automation_policy_version = j.policy_version
          AND c.status = 'pending')"""
    rows = session.execute(sa.text(f"""{branch}
      SELECT i.id, i.media_id, m.filename, j.id AS job_id, i.provider, i.status,
             i.error, i.result_count, j.created_at
      FROM gallery_metadata_job_item i JOIN gallery_metadata_job j ON j.id = i.job_id
      JOIN gallery_media m ON m.post_id = i.media_id
      JOIN gallery_album a ON a.id = m.album_id
      WHERE j.policy_owner_id = :owner AND a.owner_id = :owner AND i.id > :after
      AND m.album_id IN (SELECT id FROM branch){condition}
      ORDER BY i.id LIMIT :limit
    """), {"owner": owner_id, **scope_binds, "after": after, "limit": limit + 1}).mappings().all()
    page = rows[:limit]
    return {"items": [{"id": row["id"], "mediaId": row["media_id"], "mediaName": row["filename"],
        "jobId": row["job_id"], "provider": row["provider"], "status": row["status"],
        "error": row["error"], "candidateCount": row["result_count"],
        "createdAt": row["created_at"].isoformat()}
        for row in page], "next": page[-1]["id"] if len(rows) > limit else None}
