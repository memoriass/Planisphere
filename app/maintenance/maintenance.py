"""Preview-confirmed failed-job retry and variant rebuild jobs."""
import shutil
import uuid
from datetime import timedelta
from pathlib import Path

import sqlalchemy as sa
from flask import abort

from szurubooru import config, db
import app.storage.storage as storage
import app.settings.upload_settings as upload_settings
import app.settings.watermark as watermark
from app.media import variants as variant_renderer
from app.storage import keys
from database.maintenance_models import MaintenanceItem, MaintenanceJob, MaintenancePreview
from database.models import Album, Media, now


def failed_media(session, after, limit):
    query = sa.select(Media, Album.owner_id).join(Album).where(Media.status == "failed")
    if after is not None:
        query = query.where(Media.post_id < after)
    rows = session.execute(query.order_by(Media.post_id.desc()).limit(limit + 1)).all()
    page = rows[:limit]
    return {"items": [{"id": item.post_id, "name": item.filename, "albumId": item.album_id,
                       "ownerId": owner_id, "attempts": item.attempts,
                       "error": item.error} for item, owner_id in page],
            "next": page[-1][0].post_id if len(rows) > limit else None}


def _ids(data):
    if (not isinstance(data, dict) or set(data) != {"mediaIds"} or
            not isinstance(data["mediaIds"], list) or not 1 <= len(data["mediaIds"]) <= 100 or
            any(type(value) is not int or value <= 0 for value in data["mediaIds"]) or
            len(set(data["mediaIds"])) != len(data["mediaIds"])):
        abort(400, description="请提供 1–100 个不重复的媒体编号。")
    return data["mediaIds"]


def retry_preview(session, admin_id, data):
    ids = _ids(data)
    eligible = list(session.scalars(sa.select(Media.post_id).where(
        Media.post_id.in_(ids), Media.status == "failed").order_by(Media.post_id)))
    return _preview(session, admin_id, "retry", eligible, {},
                    {"eligibleIds": eligible, "skippedIds": sorted(set(ids) - set(eligible))})


def rebuild_preview(session, admin_id, data):
    if (not isinstance(data, dict) or set(data) != {"albumId", "limit"} or
            type(data["albumId"]) is not int or data["albumId"] <= 0 or
            type(data["limit"]) is not int or not 1 <= data["limit"] <= 500):
        abort(400, description="请指定相簿及 1–500 张图片。")
    album = session.get(Album, data["albumId"])
    if not album:
        abort(404, description="找不到相簿。")
    ids = list(session.scalars(sa.select(Media.post_id).where(
        Media.album_id == album.id, Media.status == "ready"
    ).order_by(Media.post_id).limit(data["limit"])))
    upload_policy = upload_settings.get(session)
    watermark_policy = watermark.get(session)
    snapshot = {"uploadVersion": upload_policy.version, "watermarkVersion": watermark_policy.version,
                "thumbnailEdge": upload_policy.thumbnail_edge, "previewEdge": upload_policy.preview_edge,
                "webpQuality": upload_policy.webp_quality, "watermark": watermark.values(watermark_policy)}
    return _preview(session, admin_id, "rebuild", ids, snapshot,
                    {"albumId": album.id, "mediaIds": ids, "count": len(ids)})


def _preview(session, admin_id, kind, ids, snapshot, result):
    token = uuid.uuid4().hex
    expires = now() + timedelta(minutes=10)
    session.add(MaintenancePreview(id=token, created_by=admin_id, kind=kind,
                                   media_ids=ids, snapshot=snapshot, expires_at=expires))
    session.flush()
    return {"previewId": token, "expiresAt": expires.isoformat(), **result}


def apply(session, admin_id, kind, data):
    if (not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or
            not isinstance(data["previewId"], str) or len(data["previewId"]) != 32 or
            data["confirm"] is not True):
        abort(400, description="请确认维护作业预览。")
    preview = session.get(MaintenancePreview, data["previewId"], with_for_update=True)
    if not preview or preview.created_by != admin_id or preview.kind != kind or preview.expires_at <= now():
        abort(409, description="维护作业预览已失效。")
    if kind == "rebuild" and (upload_settings.get(session).version != preview.snapshot["uploadVersion"] or
                              watermark.get(session).version != preview.snapshot["watermarkVersion"]):
        abort(409, description="衍生图设置已改变，请重新预览。")
    expected = "failed" if kind == "retry" else "ready"
    ids = list(session.scalars(sa.select(Media.post_id).where(
        Media.post_id.in_(preview.media_ids), Media.status == expected).order_by(Media.post_id)))
    if ids != preview.media_ids:
        abort(409, description="图片状态已改变，请重新预览。")
    job = MaintenanceJob(id=uuid.uuid4().hex, created_by=admin_id, kind=kind,
                         status="running" if ids else "completed", total_count=len(ids), snapshot=preview.snapshot)
    session.add(job)
    session.flush()
    session.add_all(MaintenanceItem(job_id=job.id, media_id=media_id) for media_id in ids)
    if kind == "retry" and ids:
        session.execute(sa.update(Media).where(Media.post_id.in_(ids), Media.status == "failed")
                        .values(status="pending", error=None))
    session.delete(preview)
    session.flush()
    return detail(session, job.id)


def detail(session, job_id):
    job = session.get(MaintenanceJob, job_id)
    if not job:
        abort(404, description="找不到维护作业。")
    counts = dict(session.execute(sa.select(MaintenanceItem.status, sa.func.count()).where(
        MaintenanceItem.job_id == job_id).group_by(MaintenanceItem.status)).all())
    failures = session.execute(sa.select(MaintenanceItem.media_id, MaintenanceItem.error).where(
        MaintenanceItem.job_id == job_id, MaintenanceItem.status == "failed"
    ).order_by(MaintenanceItem.media_id).limit(20)).all()
    return {"id": job.id, "kind": job.kind, "status": job.status, "total": job.total_count,
            "completed": counts.get("completed", 0), "failed": counts.get("failed", 0),
            "pending": counts.get("pending", 0) + counts.get("processing", 0),
            "errors": [{"mediaId": media_id, "message": error} for media_id, error in failures],
            "createdAt": job.created_at.isoformat()}


def list_jobs(session, after, limit):
    query = sa.select(MaintenanceJob)
    if after:
        anchor = session.get(MaintenanceJob, after)
        if not anchor:
            abort(400, description="维护作业分页游标无效。")
        query = query.where(sa.tuple_(MaintenanceJob.created_at, MaintenanceJob.id) <
                            (anchor.created_at, anchor.id))
    rows = list(session.scalars(query.order_by(
        MaintenanceJob.created_at.desc(), MaintenanceJob.id.desc()).limit(limit + 1)))
    page = rows[:limit]
    return {"items": [detail(session, row.id) for row in page],
            "next": page[-1].id if len(rows) > limit else None}


def cancel(session, job_id, data):
    if not isinstance(data, dict) or data != {"confirm": True}:
        abort(400, description="请确认取消维护作业。")
    job = session.get(MaintenanceJob, job_id, with_for_update=True)
    if not job:
        abort(404, description="找不到维护作业。")
    if job.kind != "rebuild":
        abort(409, description="已重排队的缩略图任务不能取消。")
    if job.status == "running":
        job.status, job.updated_at = "cancelled", now()
        session.execute(sa.update(MaintenanceItem).where(
            MaintenanceItem.job_id == job_id, MaintenanceItem.status == "pending")
            .values(status="cancelled"))
        session.flush()
    return detail(session, job_id)


def _finish(session, job):
    session.flush()
    remaining = session.scalar(sa.select(sa.func.count()).select_from(MaintenanceItem).where(
        MaintenanceItem.job_id == job.id, MaintenanceItem.status.in_(("pending", "processing"))))
    if not remaining and job.status != "cancelled":
        failed = session.scalar(sa.select(sa.func.count()).select_from(MaintenanceItem).where(
            MaintenanceItem.job_id == job.id, MaintenanceItem.status == "failed"))
        job.status = "partial" if failed else "completed"
    job.updated_at = now()


def mark_retry_result(session, media_id, success):
    rows = session.execute(sa.select(MaintenanceItem, MaintenanceJob).join(MaintenanceJob).where(
        MaintenanceItem.media_id == media_id, MaintenanceItem.status == "pending",
        MaintenanceJob.kind == "retry", MaintenanceJob.status == "running"
    ).with_for_update(of=MaintenanceItem)).all()
    for item, job in rows:
        item.status, item.error = ("completed", None) if success else (
            "failed", "缩略图处理失败；可查看媒体状态并重新预览。")
        _finish(session, job)


def _cleanup(folder, root):
    target = folder.resolve()
    parent = (Path(root) / "variants").resolve()
    if parent in target.parents and target.exists():
        shutil.rmtree(target)


def run_rebuild(root=None):
    session = db.session
    root = root or config.config["data_dir"]
    try:
        item = session.scalar(sa.select(MaintenanceItem).join(MaintenanceJob).where(
            MaintenanceJob.kind == "rebuild", MaintenanceJob.status == "running",
            sa.or_(MaintenanceItem.status == "pending", sa.and_(
                MaintenanceItem.status == "processing", MaintenanceItem.lease_until < now()))
        ).order_by(MaintenanceItem.media_id).with_for_update(of=MaintenanceItem, skip_locked=True).limit(1))
        if item is None:
            session.rollback()
            return False
        job = session.get(MaintenanceJob, item.job_id, with_for_update=True)
        media = session.get(Media, item.media_id)
        if not media or media.status != "ready":
            item.status, item.error = "failed", "图片不再处于可重建状态。"
            _finish(session, job)
            session.commit()
            return True
        claim = uuid.uuid4().hex
        item.status, item.claim, item.lease_until = "processing", claim, now() + timedelta(minutes=5)
        location = storage.media_location(session, media)
        media_id, storage_key, old_variant, old_location_id = (
            media.post_id, media.storage_key, media.variant_key, media.storage_location_id)
        snapshot = job.snapshot
        session.commit()
        variant_key = keys.new_variant_prefix(media_id, claim)
        folder = Path(root) / variant_key
        folder.mkdir(parents=True)
        remote = []
        error = None
        try:
            path = keys.original_path(root, storage_key)
            if location["kind"] == "s3":
                path = folder / "source"
                response = storage.get_object(location, "original", storage_key)
                body = response["Body"]
                try:
                    with path.open("wb") as handle:
                        shutil.copyfileobj(body, handle)
                finally:
                    body.close()
            analysis, animation_status, animation_error, names = variant_renderer.render(
                path, folder, snapshot["thumbnailEdge"], snapshot["previewEdge"],
                snapshot["webpQuality"], snapshot["watermark"])
            if location["kind"] == "s3":
                for variant in names:
                    storage.put_file(location, "variant", variant_key, folder / f"{variant}.webp", name=variant)
                    remote.append(variant)
        except Exception:
            session.rollback()
            error = "原图读取或衍生图生成失败。"
        item = session.get(MaintenanceItem, (job.id, media_id), with_for_update=True, populate_existing=True)
        job = session.get(MaintenanceJob, job.id, with_for_update=True, populate_existing=True)
        committed = False
        if item.claim == claim:
            if not error and job.status == "running":
                result = session.execute(sa.update(Media).where(
                    Media.post_id == media_id, Media.status == "ready", Media.variant_key == old_variant,
                    Media.storage_location_id == old_location_id
                ).values(variant_key=variant_key, variant_watermark_version=snapshot["watermarkVersion"],
                         animation_status=animation_status, animation_error=animation_error,
                         has_alpha=analysis["has_alpha"], animated=analysis["animated"]))
                if result.rowcount:
                    item.status = "completed"
                    committed = True
                else:
                    item.status, item.error = "failed", "图片位置或衍生图已改变，请重新预览。"
            else:
                item.status = "cancelled" if job.status == "cancelled" else "failed"
                item.error = error
            item.claim, item.lease_until = None, None
            _finish(session, job)
        session.commit()
        if location["kind"] == "s3" or not committed:
            _cleanup(folder, root)
        if not committed:
            for variant in remote:
                storage.delete_object(location, "variant", variant_key, variant)
        return True
    finally:
        session.remove()
