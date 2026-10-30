"""Bounded administrator previews, persistent work items, and candidate storage."""
from datetime import timedelta
from hashlib import sha256
import json
import uuid

from flask import abort
import sqlalchemy as sa

from szurubooru.model import User
import app.albums.albums as albums
import app.media.media as media
import app.metadata.metadata_providers as metadata_providers
import app.metadata.metadata_settings as metadata_settings
from database.models import Account, Album, Media, MetadataCache, MetadataCandidate, MetadataJob, MetadataJobItem, MetadataPreview, MetadataRejection, ArtworkMetadata, now

ALL_PROVIDERS = ("filename", *metadata_settings.PROVIDERS)
DATA_CATEGORIES = {"filename": [], "danbooru": ["原件 MD5"],
                   "saucenao": ["缩小 PNG 图片"], "vision": ["缩小 PNG 图片"]}
DESTINATIONS = {"filename": "本机", "danbooru": "danbooru.donmai.us",
                "saucenao": "saucenao.com", "vision": "管理员配置的视觉模型接入点"}


def uid():
    return uuid.uuid4().hex


def allowed_media(session, media_id, admin_id):
    item = media.authorized_media(session, media_id, admin_id, write=True)
    if item.status != "ready":
        abort(409, description="只能分析已处理完成的图片。")
    return item


def preview(session, admin_id, data):
    if set(data) != {"scope", "providers"} or not isinstance(data["scope"], dict):
        abort(400, description="请选择单张图片或相册范围。")
    providers = data["providers"]
    if (not isinstance(providers, list) or not providers or len(providers) > len(ALL_PROVIDERS) or
            any(name not in ALL_PROVIDERS for name in providers) or len(set(providers)) != len(providers)):
        abort(400, description="元数据提供者无效。")
    scope = data["scope"]
    if set(scope) == {"mediaIds"}:
        ids = scope["mediaIds"]
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 20 or
                any(type(value) is not int or value <= 0 for value in ids) or len(set(ids)) != len(ids)):
            abort(400, description="一次最多选择 20 张不重复的图片。")
    elif set(scope) == {"albumId", "limit"}:
        album_id, limit = scope["albumId"], scope["limit"]
        if type(album_id) is not int or album_id <= 0 or type(limit) is not int or not 1 <= limit <= 20:
            abort(400, description="相册范围无效。")
        albums.require_album(session, album_id, admin_id, write=True)
        ids = list(session.scalars(sa.select(Media.post_id).where(
            Media.album_id == album_id, Media.status == "ready").order_by(Media.post_id.desc()).limit(limit)))
        if not ids:
            abort(409, description="此相册没有可处理的图片。")
    else:
        abort(400, description="只支持单张或相册直属图片范围。")
    items = [allowed_media(session, media_id, admin_id) for media_id in ids]
    versions = {"filename": 1}
    for provider in providers:
        if provider == "filename":
            continue
        setting = session.get(metadata_settings.MetadataProvider, provider)
        if not setting or any(not metadata_settings.authorized(setting, item, admin_id) for item in items):
            abort(409, description=f"{provider} 未启用、未配置或未授权所选图片范围。")
        versions[provider] = setting.version
    record = MetadataPreview(id=uid(), requester_id=admin_id, media_ids=ids,
                             providers=providers, provider_versions=versions,
                             expires_at=now() + timedelta(minutes=10))
    session.add(record)
    session.flush()
    return {"previewId": record.id, "expiresAt": record.expires_at.isoformat(),
            "mediaIds": ids, "excluded": [], "counts": {"selected": len(ids), "eligible": len(ids)},
            "transmissions": [{"provider": name, "destination": DESTINATIONS[name] if name != "vision" else
                               session.get(metadata_settings.MetadataProvider, name).base_url,
                               "dataCategories": DATA_CATEGORIES[name], "mediaCount": len(ids)}
                              for name in providers]}


def serialize_job(session, job):
    items = list(session.scalars(sa.select(MetadataJobItem).where(MetadataJobItem.job_id == job.id)))
    completed = sum(item.status == "ready" for item in items)
    failed = sum(item.status == "failed" for item in items)
    next_at = min((item.next_at for item in items if item.status == "queued" and item.next_at), default=None)
    return {"id": job.id, "status": job.status, "providers": job.providers, "mediaIds": job.media_ids,
            "total": len(items), "completed": completed, "failed": failed,
            "error": next((item.error for item in items if item.error), None),
            "nextAllowedAt": next_at.isoformat() if next_at else None,
            "createdAt": job.created_at.isoformat(), "updatedAt": job.updated_at.isoformat()}


def require_job(session, job_id, admin_id):
    job = session.get(MetadataJob, job_id)
    if not job or job.requester_id != admin_id:
        abort(404, description="找不到元数据任务。")
    return job


def create(session, admin_id, data):
    if set(data) != {"previewId", "confirm"} or data["confirm"] is not True or not isinstance(data["previewId"], str):
        abort(400, description="请先预览范围并明确确认。")
    preview = session.get(MetadataPreview, data["previewId"], with_for_update=True)
    if not preview or preview.requester_id != admin_id or preview.expires_at <= now():
        abort(409, description="预览已过期，请重新选择范围。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78127, :id)"), {"id": admin_id})
    for media_id in preview.media_ids:
        item = allowed_media(session, media_id, admin_id)
        for provider in preview.providers:
            if provider != "filename":
                setting = session.get(metadata_settings.MetadataProvider, provider)
                if not setting or setting.version != preview.provider_versions.get(provider) or not metadata_settings.authorized(
                        setting, item, admin_id):
                    abort(409, description="提供者或授权范围已变化，请重新预览。")
    pairs = [(media_id, provider) for media_id in preview.media_ids for provider in preview.providers]
    active = session.execute(sa.select(MetadataJobItem.media_id, MetadataJobItem.provider, MetadataJobItem.job_id)
                             .where(MetadataJobItem.status.in_(("queued", "running")),
                                    MetadataJobItem.media_id.in_(preview.media_ids),
                                    MetadataJobItem.provider.in_(preview.providers))).all()
    existing = {(media_id, provider): job_id for media_id, provider, job_id in active
                if session.get(MetadataJob, job_id).provider_versions.get(provider) ==
                   preview.provider_versions.get(provider)}
    missing = [pair for pair in pairs if pair not in existing]
    if not missing:
        return {"jobId": next(iter(existing.values())), "status": "queued", "deduplicated": True}
    job = MetadataJob(id=uid(), requester_id=admin_id, media_ids=preview.media_ids,
                      providers=preview.providers, provider_versions=preview.provider_versions,
                      status="queued")
    session.add(job)
    session.flush()
    session.add_all(MetadataJobItem(job_id=job.id, media_id=media_id, provider=provider)
                    for media_id, provider in missing)
    session.flush()
    return {"jobId": job.id, "status": "queued", "deduplicated": False}


def list_jobs(session, admin_id, limit):
    jobs = list(session.scalars(sa.select(MetadataJob).where(MetadataJob.requester_id == admin_id)
                                .order_by(MetadataJob.created_at.desc()).limit(limit)))
    return {"items": [serialize_job(session, job) for job in jobs]}


def cancel(session, job):
    if job.status not in ("queued", "running"):
        abort(409, description="任务已结束，不能取消排队。")
    session.execute(sa.update(MetadataJobItem).where(MetadataJobItem.job_id == job.id,
                                                     MetadataJobItem.status == "queued").values(status="cancelled"))
    refresh_job(session, job.id)
    return serialize_job(session, job)


def retry(session, job, data):
    if data != {"confirm": True} or job.status not in ("failed", "partial"):
        abort(409, description="只可明确重试失败任务。")
    if job.policy_owner_id is not None:
        import app.metadata.metadata_automation as metadata_automation
        from database.models import MetadataAutomationPolicy, MetadataBackfill
        policy = session.get(MetadataAutomationPolicy, job.policy_owner_id)
        if not metadata_automation.valid(session, policy) or job.policy_version != policy.active_version:
            abort(409, description="自动策略已暂停或失效，请重新确认。")
        if job.backfill_id:
            backfill = session.get(MetadataBackfill, job.backfill_id)
            if not backfill or backfill.status == "cancelled":
                abort(409, description="历史补齐已取消，不能重试。")
        for media_id in job.media_ids:
            item = allowed_media(session, media_id, job.requester_id)
            if not metadata_automation.in_scope(session, item, policy):
                abort(409, description="图片已不在自动策略范围。")
        if job.provider_versions != metadata_automation.revisions(session, job.providers):
            abort(409, description="提供者配置已改变，请重新确认策略。")
    else:
        for media_id in job.media_ids:
            item = allowed_media(session, media_id, job.requester_id)
            for provider in job.providers:
                if provider != "filename":
                    setting = session.get(metadata_settings.MetadataProvider, provider)
                    if (not setting or setting.version != job.provider_versions.get(provider) or
                            not metadata_settings.authorized(setting, item, job.requester_id)):
                        abort(409, description="配置或图片范围已变化，请重新预览。")
    session.execute(sa.update(MetadataJobItem).where(MetadataJobItem.job_id == job.id,
                                                     MetadataJobItem.status == "failed")
                    .values(status="queued", attempts=0, next_at=None, error=None))
    refresh_job(session, job.id)
    return serialize_job(session, job)


def refresh_job(session, job_id):
    session.flush()
    job = session.get(MetadataJob, job_id)
    statuses = list(session.scalars(sa.select(MetadataJobItem.status).where(MetadataJobItem.job_id == job_id)))
    if any(state == "running" for state in statuses):
        job.status = "running"
    elif any(state == "queued" for state in statuses):
        job.status = "queued"
    elif all(state == "cancelled" for state in statuses):
        job.status = "cancelled"
    elif all(state == "ready" for state in statuses):
        job.status = "ready"
    elif any(state == "ready" for state in statuses):
        job.status = "partial"
    else:
        job.status = "failed"
    job.updated_at = now()


def candidates(session, media_id, admin_id):
    media_item = allowed_media(session, media_id, admin_id)
    record = session.get(ArtworkMetadata, media_id)
    current = {"version": record.version if record else 0,
               "title": record.title if record else None,
               "creatorName": record.creator_name if record else None,
               "sourceProvider": record.source_provider if record else None,
               "sourceId": record.source_id if record else None,
               "sourceUrl": record.source_url if record else None}
    rows = session.scalars(sa.select(MetadataCandidate).where(MetadataCandidate.media_id == media_id)
                           .order_by(MetadataCandidate.retrieved_at.desc()).limit(100))
    return {"mediaName": media_item.filename, "current": current,
            "items": [serialize_candidate(item) for item in rows]}


def serialize_candidate(item):
    return {"id": item.id, "provider": item.provider, "matchedBy": item.matched_by,
            "score": item.score, **item.values, "fieldProvenance": item.provenance,
            "retrievedAt": item.retrieved_at.isoformat(), "status": item.status}


def fingerprint(result):
    material = {"provider": result["provider"], "matchedBy": result["matchedBy"],
                "values": result["values"]}
    return sha256(json.dumps(material, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def store_candidates(session, media_id, results, policy_version=None):
    stored = []
    for result in results:
        digest = fingerprint(result)
        rejected = session.get(MetadataRejection, (media_id, result["provider"], digest))
        candidate = MetadataCandidate(id=uid(), media_id=media_id, provider=result["provider"],
                                      matched_by=result["matchedBy"], score=result["score"],
                                      values=result["values"], provenance=result["provenance"],
                                      automation_policy_version=policy_version,
                                      fingerprint=digest, status="rejected" if rejected else "pending")
        session.add(candidate)
        stored.append(candidate)
    session.flush()
    return stored


def cache_key(media, provider, provider_version):
    return sha256(f"{media.album.owner_id}:{media.storage_key}:{provider}:{provider_version}".encode()).hexdigest()


def cached(session, media, provider, version):
    record = session.get(MetadataCache, cache_key(media, provider, version))
    return record.payload if record and record.expires_at > now() else None


def save_cache(session, media, provider, version, results):
    key = cache_key(media, provider, version)
    record = session.get(MetadataCache, key)
    if not record:
        record = MetadataCache(key=key, provider=provider, owner_id=media.album.owner_id, payload=[])
        session.add(record)
    record.payload = results
    record.expires_at = now() + timedelta(days=7 if results else 1)
