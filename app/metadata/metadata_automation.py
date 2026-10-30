"""One confirmed metadata policy per administrator, with bounded persistent dispatch."""
from datetime import timedelta
import secrets

from flask import abort
import sqlalchemy as sa
from werkzeug.exceptions import HTTPException

import app.metadata.metadata_jobs as metadata_jobs
import app.metadata.metadata_runtime as metadata_runtime
import app.metadata.metadata_schedule as metadata_schedule
import app.metadata.metadata_scope as metadata_scope
import app.metadata.metadata_settings as metadata_settings
from database.models import Album, Media, MetadataAutomationPolicy, MetadataAutomationPreview, MetadataAutomationRun, MetadataBackfill, MetadataCandidate, MetadataJob, MetadataJobItem, MetadataProvider, now


def default_draft():
    return {"scope": {"albums": []},
            "providers": ["filename"], "processNewUploads": True,
            "autoApply": {"filenameFields": True, "exactMd5Source": True, "visionTags": True},
            "reviewMode": "rules_auto", "schedule": metadata_schedule.default_schedule(),
            "readyDelaySeconds": 0, "readyJitterSeconds": 0}


def complete_draft(draft):
    if not isinstance(draft, dict):
        abort(400, description="自动策略格式无效。")
    if set(draft) - set(default_draft()) or not {"scope", "providers", "processNewUploads", "autoApply"}.issubset(draft):
        abort(400, description="自动策略格式无效。")
    return {**default_draft(), **draft, "scope": metadata_scope.normalize(draft["scope"])}


def policy_for(session, owner_id):
    policy = session.get(MetadataAutomationPolicy, owner_id)
    if not policy:
        policy = MetadataAutomationPolicy(owner_id=owner_id, draft=default_draft())
        session.add(policy)
        session.flush()
    return policy


def validate_draft(session, owner_id, draft):
    draft = complete_draft(draft)
    scope, providers, writes = draft["scope"], draft["providers"], draft["autoApply"]
    if (not isinstance(providers, list) or not providers or len(providers) > len(metadata_jobs.ALL_PROVIDERS) or
            any(name not in metadata_jobs.ALL_PROVIDERS for name in providers) or len(set(providers)) != len(providers) or
            type(draft["processNewUploads"]) is not bool or not isinstance(writes, dict) or
            set(writes) != {"filenameFields", "exactMd5Source", "visionTags"} or
            any(type(value) is not bool for value in writes.values()) or
            draft["reviewMode"] not in ("all_manual", "rules_auto") or
            any(type(draft[key]) is not int or not 0 <= draft[key] <= maximum for key, maximum in
                (("readyDelaySeconds", 86400), ("readyJitterSeconds", 3600)))):
        abort(400, description="自动策略范围或写入规则无效。")
    draft["scope"] = metadata_scope.validate(session, owner_id, scope)
    metadata_schedule.validate(draft["schedule"])
    return draft


def revisions(session, providers, *, require_ready=False):
    result = {"filename": 1}
    for name in providers:
        if name == "filename":
            continue
        setting = session.get(MetadataProvider, name, populate_existing=True)
        if not setting or require_ready and not metadata_settings.available_for_automation(setting):
            abort(409, description=f"{name} 尚未启用或配置，无法启用自动策略。")
        result[name] = setting.consent_revision
    return result


def valid(session, policy, *, allow_paused=False):
    if (not policy or not policy.enabled or policy.paused and not allow_paused or
            not policy.active or policy.active_version != policy.version):
        return False
    try:
        validate_draft(session, policy.owner_id, policy.active)
        if revisions(session, policy.active["providers"]) != policy.active_provider_revisions:
            return False
        return all(name == "filename" or (setting := session.get(MetadataProvider, name)) and
                   setting.enabled and (name != "vision" or setting.base_url and setting.model) and
                   (name != "saucenao" or setting.api_key_cipher)
                   for name in policy.active["providers"])
    except HTTPException:
        return False


def in_scope(session, media, policy):
    return metadata_scope.contains(session, media, policy.owner_id, policy.active["scope"])


def revoke_pending(session, owner_id):
    jobs = sa.select(MetadataJob.id).where(MetadataJob.policy_owner_id == owner_id)
    session.execute(sa.update(MetadataJobItem).where(MetadataJobItem.job_id.in_(jobs),
        MetadataJobItem.status == "queued").values(status="cancelled"))
    session.execute(sa.text("""
        UPDATE gallery_metadata_job j SET status = CASE
          WHEN EXISTS (SELECT 1 FROM gallery_metadata_job_item i WHERE i.job_id = j.id AND i.status = 'running') THEN 'running'
          WHEN EXISTS (SELECT 1 FROM gallery_metadata_job_item i WHERE i.job_id = j.id AND i.status = 'ready') THEN 'partial'
          ELSE 'cancelled' END, updated_at = now()
        WHERE j.policy_owner_id = :owner AND j.status IN ('queued','running')
    """), {"owner": owner_id})
    session.execute(sa.update(MetadataBackfill).where(MetadataBackfill.owner_id == owner_id,
        MetadataBackfill.status.in_(("running", "paused", "draining"))).values(status="cancelled", updated_at=now()))


def save(session, owner_id, data):
    policy = policy_for(session, owner_id)
    if set(data) != {"version", "draft"} or type(data["version"]) is not int or data["version"] != policy.version:
        abort(409, description="策略版本已改变，请重新加载。")
    draft = validate_draft(session, owner_id, data["draft"])
    if complete_draft(policy.draft) != draft:
        policy.draft = draft
        policy.version += 1
        policy.enabled = False
        revoke_pending(session, owner_id)
    session.flush()
    return serialize(session, policy)


def serialize(session, policy):
    needs = bool(policy.active and (policy.active_version != policy.version or
                 revisions(session, policy.active["providers"]) != policy.active_provider_revisions))
    jobs = sa.select(MetadataJob.id).where(MetadataJob.policy_owner_id == policy.owner_id)
    counts = dict(session.execute(sa.select(MetadataJobItem.status, sa.func.count()).where(
        MetadataJobItem.job_id.in_(jobs)).group_by(MetadataJobItem.status)).all())
    review = session.scalar(sa.select(sa.func.count()).select_from(MetadataCandidate).where(
        MetadataCandidate.status == "pending",
        sa.exists(sa.select(MetadataJobItem.id).join(MetadataJob, MetadataJob.id == MetadataJobItem.job_id)
            .where(MetadataJob.policy_owner_id == policy.owner_id,
                   MetadataJob.policy_version == MetadataCandidate.automation_policy_version,
                   MetadataJobItem.media_id == MetadataCandidate.media_id,
                   MetadataJobItem.provider == MetadataCandidate.provider))))
    empty = session.scalar(sa.select(sa.func.count()).select_from(MetadataJobItem).where(
        MetadataJobItem.job_id.in_(jobs), MetadataJobItem.status == "ready",
        MetadataJobItem.result_count == 0))
    backfill = session.scalar(sa.select(MetadataBackfill).where(MetadataBackfill.owner_id == policy.owner_id)
                              .order_by(MetadataBackfill.created_at.desc()).limit(1))
    active = complete_draft(policy.active) if policy.active else None
    return {"version": policy.version, "enabled": policy.enabled, "paused": policy.paused,
            "activeVersion": policy.active_version, "needsConfirmation": needs,
            "draft": complete_draft(policy.draft), "active": ({**active,
                "providerConsentRevisions": policy.active_provider_revisions,
                "activatedAt": policy.activated_at.isoformat()} if active else None),
            "runtime": metadata_runtime.status(session, policy, active),
            "summary": {**{key: counts.get(key, 0) for key in ("queued", "running", "failed", "ready")},
                "review": review or 0, "empty": empty or 0,
                "backfillStatus": backfill.status if backfill else None}}


def transmission(session, providers):
    return [{"provider": name,
             "destination": session.get(MetadataProvider, name).base_url if name == "vision" else metadata_jobs.DESTINATIONS[name],
             "dataCategories": metadata_jobs.DATA_CATEGORIES[name]} for name in providers]


def preview_activation(session, owner_id, data):
    policy = policy_for(session, owner_id)
    if set(data) != {"version"} or data["version"] != policy.version:
        abort(409, description="策略版本已改变，请重新预览。")
    draft = validate_draft(session, owner_id, policy.draft)
    if not draft["scope"]["albums"]:
        abort(400, description="请先选择本人相册。")
    versions = revisions(session, draft["providers"], require_ready=True)
    preview = MetadataAutomationPreview(id=metadata_jobs.uid(), owner_id=owner_id, kind="activate",
        policy_version=policy.version, provider_revisions=versions,
        expires_at=now() + timedelta(minutes=10))
    session.add(preview)
    session.flush()
    return {"previewId": preview.id, "expiresAt": preview.expires_at.isoformat(),
            "scope": draft["scope"], "transmissions": transmission(session, draft["providers"]),
            "automaticWrites": [key for key, value in draft["autoApply"].items()
                                if value and draft["reviewMode"] == "rules_auto"],
            "newUploads": draft["processNewUploads"]}


def require_preview(session, owner_id, data, kind):
    if set(data) != {"previewId", "confirm"} or data["confirm"] is not True:
        abort(400, description="请先预览并明确确认。")
    preview = session.get(MetadataAutomationPreview, data["previewId"], with_for_update=True)
    policy = policy_for(session, owner_id)
    if (not preview or preview.owner_id != owner_id or preview.kind != kind or
            preview.expires_at <= now() or preview.policy_version != policy.version or
            revisions(session, policy.draft["providers"], require_ready=True) != preview.provider_revisions):
        abort(409, description="策略或提供者已改变，请重新预览。")
    validate_draft(session, owner_id, policy.draft)
    return policy, preview


def activate(session, owner_id, data):
    policy, preview = require_preview(session, owner_id, data, "activate")
    if (policy.active and policy.active_version == policy.version and
            policy.active_provider_revisions != preview.provider_revisions):
        revoke_pending(session, owner_id)
        policy.version += 1
    policy.enabled, policy.paused = True, False
    policy.active_version, policy.active = policy.version, validate_draft(session, owner_id, policy.draft)
    policy.active_provider_revisions, policy.activated_at = preview.provider_revisions, now()
    session.delete(preview)
    session.flush()
    return serialize(session, policy)


def enqueue(session, media, policy, backfill_id=None):
    if not valid(session, policy, allow_paused=True) or not in_scope(session, media, policy):
        return False
    existing = session.scalar(sa.select(MetadataAutomationRun.id).where(
        MetadataAutomationRun.owner_id == policy.owner_id, MetadataAutomationRun.media_id == media.post_id,
        MetadataAutomationRun.policy_version == policy.active_version))
    if existing:
        return False
    job = MetadataJob(id=metadata_jobs.uid(), requester_id=policy.owner_id, media_ids=[media.post_id],
        providers=policy.active["providers"], provider_versions=policy.active_provider_revisions,
        policy_owner_id=policy.owner_id, policy_version=policy.active_version, backfill_id=backfill_id)
    session.add(job)
    session.flush()
    delay = (policy.active.get("readyDelaySeconds", 0) +
             secrets.randbelow(policy.active.get("readyJitterSeconds", 0) + 1)) if backfill_id is None else 0
    next_at = media.ready_at + timedelta(seconds=delay) if delay and media.ready_at else None
    session.add_all(MetadataJobItem(job_id=job.id, media_id=media.post_id, provider=name, next_at=next_at)
                    for name in policy.active["providers"])
    session.add(MetadataAutomationRun(owner_id=policy.owner_id, media_id=media.post_id,
        policy_version=policy.active_version, job_id=job.id, backfill_id=backfill_id))
    session.flush()
    return True


def enqueue_ready(session, media_id):
    media = session.get(Media, media_id, populate_existing=True)
    owner_id = session.scalar(sa.select(Album.owner_id).where(Album.id == media.album_id))
    policy = session.get(MetadataAutomationPolicy, owner_id)
    if (policy and policy.active and policy.active["processNewUploads"] and
            policy.activated_at and media.created_at >= policy.activated_at):
        enqueue(session, media, policy)
