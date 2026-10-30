"""Independent confirmed local-tagging policy and ready-event dispatch."""
from datetime import timedelta
import secrets
import uuid

from flask import abort
import sqlalchemy as sa
from werkzeug.exceptions import HTTPException

import app.metadata.metadata_schedule as metadata_schedule
import app.metadata.metadata_scope as metadata_scope
import app.metadata.local_tagger as local_tagger
from database.models import Album, LocalTagBackfill, LocalTagCandidate, LocalTagJob, LocalTagPolicy, LocalTagPreview, Media, now


def default_draft():
    return {"scope": {"albums": []}, "generalThreshold": 0.35,
            "characterThreshold": 0.85, "maxTags": 30, "reviewMode": "all_manual",
            "processNewUploads": True, "schedule": metadata_schedule.default_schedule(),
            "readyDelaySeconds": 0, "readyJitterSeconds": 0}


def policy_for(session, owner_id):
    item = session.get(LocalTagPolicy, owner_id)
    if not item:
        item = LocalTagPolicy(owner_id=owner_id, draft=default_draft())
        session.add(item)
        session.flush()
    return item


def validate(session, owner_id, draft):
    if not isinstance(draft, dict) or set(draft) != set(default_draft()):
        abort(400, description="请提供完整的本地打标策略。")
    if (any(type(draft[key]) not in (int, float) or not 0.01 <= draft[key] <= 0.99
            for key in ("generalThreshold", "characterThreshold")) or
            type(draft["maxTags"]) is not int or not 1 <= draft["maxTags"] <= 100 or
            draft["reviewMode"] not in ("all_manual", "auto_general") or
            type(draft["processNewUploads"]) is not bool or
            any(type(draft[key]) is not int or not 0 <= draft[key] <= maximum
                for key, maximum in (("readyDelaySeconds", 86400), ("readyJitterSeconds", 3600)))):
        abort(400, description="打标阈值、数量、审核或延迟无效。")
    scope = metadata_scope.validate(session, owner_id, draft["scope"])
    metadata_schedule.validate(draft["schedule"])
    return {**draft, "scope": scope}


def valid(session, policy, *, allow_paused=False):
    if (not policy or not policy.enabled or policy.paused and not allow_paused or
            not policy.active or policy.active_version != policy.version):
        return False
    try:
        validate(session, policy.owner_id, policy.active)
        return True
    except HTTPException:
        return False


def in_scope(session, media, policy):
    return metadata_scope.contains(session, media, policy.owner_id, policy.active["scope"])


def revoke_pending(session, owner_id):
    session.execute(sa.update(LocalTagJob).where(LocalTagJob.owner_id == owner_id,
        LocalTagJob.status == "queued").values(status="cancelled", updated_at=now()))
    from database.models import LocalTagBackfill
    session.execute(sa.update(LocalTagBackfill).where(LocalTagBackfill.owner_id == owner_id,
        LocalTagBackfill.status.in_(("running", "paused", "draining"))).values(
            status="cancelled", updated_at=now()))


def serialize(session, policy):
    counts = dict(session.execute(sa.select(LocalTagJob.status, sa.func.count()).where(
        LocalTagJob.owner_id == policy.owner_id).group_by(LocalTagJob.status)).all())
    review = session.scalar(sa.select(sa.func.count()).select_from(LocalTagCandidate).join(
        LocalTagJob, LocalTagJob.id == LocalTagCandidate.job_id).where(
        LocalTagJob.owner_id == policy.owner_id, LocalTagCandidate.status == "pending"))
    schedule = (policy.active or policy.draft)["schedule"]
    moment = now()
    opened, next_window = metadata_schedule.window(schedule, moment)
    queued = session.execute(sa.select(sa.func.min(LocalTagJob.next_at),
        sa.func.bool_or(LocalTagJob.next_at.is_(None))).where(
        LocalTagJob.owner_id == policy.owner_id,
        LocalTagJob.policy_version == policy.active_version,
        LocalTagJob.status == "queued")).one()
    earliest = moment if queued[1] else max(moment, queued[0]) if queued[0] else None
    if earliest is None:
        backfill = session.scalar(sa.select(LocalTagBackfill).where(
            LocalTagBackfill.owner_id == policy.owner_id,
            LocalTagBackfill.policy_version == policy.active_version,
            LocalTagBackfill.status == "running").limit(1))
        earliest = max(moment, backfill.next_at) if backfill and backfill.next_at else moment if backfill else None
    next_run = metadata_schedule.next_execution(schedule, earliest, moment) if earliest else None
    waiting = ("paused" if policy.paused else "outside_window" if not opened else
               "ready_delay" if earliest and earliest > moment else None)
    return {"version": policy.version, "enabled": policy.enabled, "paused": policy.paused,
            "activeVersion": policy.active_version,
            "needsConfirmation": bool(policy.active and policy.active_version != policy.version),
            "draft": policy.draft, "active": policy.active,
            "model": local_tagger.status(),
            "runtime": {"timezone": schedule["timezone"],
                        "nextWindowAt": None if opened else next_window.isoformat(),
                        "nextRunAt": next_run.isoformat() if next_run else None,
                        "waitingReason": waiting},
            "summary": {**{key: counts.get(key, 0) for key in ("queued", "running", "ready", "failed")},
                        "review": review or 0}}


def save(session, owner_id, data):
    policy = policy_for(session, owner_id)
    if (not isinstance(data, dict) or set(data) != {"version", "draft"} or
            type(data["version"]) is not int or data["version"] != policy.version):
        abort(409, description="打标策略版本已改变，请重新加载。")
    draft = validate(session, owner_id, data["draft"])
    if draft != policy.draft:
        policy.draft, policy.version, policy.enabled = draft, policy.version + 1, False
        revoke_pending(session, owner_id)
    session.flush()
    return serialize(session, policy)


def activation_preview(session, owner_id, data):
    policy = policy_for(session, owner_id)
    if (not isinstance(data, dict) or set(data) != {"version"} or
            type(data["version"]) is not int or data["version"] != policy.version):
        abort(409, description="打标策略版本已改变，请重新预览。")
    draft = validate(session, owner_id, policy.draft)
    if not draft["scope"]["albums"]:
        abort(400, description="请先选择本人相册。")
    if local_tagger.status()["status"] != "ready":
        abort(409, description="本地 WD 模型未就绪，请检查缓存与文件校验。")
    preview = LocalTagPreview(id=uuid.uuid4().hex, owner_id=owner_id, kind="activate",
        policy_version=policy.version, model_revision=local_tagger.MODEL_REVISION,
        expires_at=now() + timedelta(minutes=10))
    session.add(preview)
    session.flush()
    return {"previewId": preview.id, "expiresAt": preview.expires_at.isoformat(),
            "scope": draft["scope"], "automaticWrites": ["general"] if draft["reviewMode"] == "auto_general" else [],
            "newUploads": draft["processNewUploads"], "modelRevision": local_tagger.MODEL_REVISION}


def require_preview(session, owner_id, data, kind):
    if (not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or
            data["confirm"] is not True or not isinstance(data["previewId"], str)):
        abort(400, description="请先预览并明确确认。")
    preview = session.get(LocalTagPreview, data["previewId"], with_for_update=True)
    policy = policy_for(session, owner_id)
    if (not preview or preview.owner_id != owner_id or preview.kind != kind or
            preview.policy_version != policy.version or preview.expires_at <= now() or
            preview.model_revision != local_tagger.MODEL_REVISION):
        abort(409, description="打标预览已过期，请重新确认。")
    validate(session, owner_id, policy.draft)
    if local_tagger.status()["status"] != "ready":
        abort(409, description="本地 WD 模型未就绪。")
    return policy, preview


def activate(session, owner_id, data):
    policy, preview = require_preview(session, owner_id, data, "activate")
    policy.enabled, policy.paused = True, False
    policy.active_version, policy.active, policy.activated_at = policy.version, policy.draft, now()
    session.delete(preview)
    session.flush()
    return serialize(session, policy)


def control(session, owner_id, action):
    policy = policy_for(session, owner_id)
    if action == "pause" and policy.enabled and not policy.paused:
        policy.paused = True
    elif action == "resume" and policy.paused and valid(session, policy, allow_paused=True):
        policy.paused = False
    else:
        abort(409, description="打标策略目前不能执行此操作。")
    session.flush()
    return serialize(session, policy)


def enqueue(session, media, policy, *, backfill_id=None):
    if not valid(session, policy, allow_paused=True) or not in_scope(session, media, policy):
        return False
    existing = session.scalar(sa.select(LocalTagJob.id).where(
        LocalTagJob.owner_id == policy.owner_id, LocalTagJob.media_id == media.post_id,
        LocalTagJob.policy_version == policy.active_version,
        LocalTagJob.model_revision == local_tagger.MODEL_REVISION))
    if existing:
        return False
    delay = (policy.active["readyDelaySeconds"] +
             secrets.randbelow(policy.active["readyJitterSeconds"] + 1)) if backfill_id is None else 0
    job = LocalTagJob(id=uuid.uuid4().hex, owner_id=policy.owner_id, media_id=media.post_id,
        policy_version=policy.active_version, model_revision=local_tagger.MODEL_REVISION,
        backfill_id=backfill_id,
        next_at=media.ready_at + timedelta(seconds=delay) if delay and media.ready_at else None)
    session.add(job)
    session.flush()
    return True


def enqueue_ready(session, media_id):
    media = session.get(Media, media_id, populate_existing=True)
    owner_id = session.scalar(sa.select(Album.owner_id).where(Album.id == media.album_id))
    policy = session.get(LocalTagPolicy, owner_id)
    if (policy and policy.active and policy.active["processNewUploads"] and
            policy.activated_at and media.created_at >= policy.activated_at):
        enqueue(session, media, policy)
