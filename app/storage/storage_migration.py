"""Confirmed, per-media storage copies with verified bytes and atomic location switch."""
import hashlib
import shutil
import tempfile
from config.paths import temp_dir
import uuid
from datetime import timedelta
from pathlib import Path

import sqlalchemy as sa
from flask import abort
from werkzeug.exceptions import HTTPException

from szurubooru import config, db
from szurubooru.model import Post
import app.storage.storage as storage
from database.maintenance_models import StorageMigrationItem, StorageMigrationJob, StorageMigrationPreview
from database.models import Media, StorageLocation, now


def _locations(session, source_id, target_id, lock=False):
    if type(source_id) is not int or type(target_id) is not int or source_id <= 0 or target_id <= 0 or source_id == target_id:
        abort(400, description="请选择不同的来源与目标存储位置。")
    query = sa.select(StorageLocation).where(
        StorageLocation.id.in_((source_id, target_id))).order_by(StorageLocation.id)
    if lock:
        query = query.with_for_update()
    rows = list(session.scalars(query))
    mapping = {row.id: row for row in rows}
    source, target = mapping.get(source_id), mapping.get(target_id)
    if not source or not target:
        abort(404, description="找不到存储位置。")
    if not target.enabled or (target.kind == "s3" and not target.last_tested_at):
        abort(409, description="目标位置须启用且通过连接测试。")
    if source.kind == target.kind == "local":
        abort(400, description="两个本机位置使用同一文件目录，无需迁移。")
    if source.kind == target.kind == "s3" and (
            source.endpoint_url, source.bucket, source.prefix) == (
            target.endpoint_url, target.bucket, target.prefix):
        abort(400, description="两个 S3 位置指向同一对象路径。")
    return source, target


def preview(session, admin_id, data):
    if (not isinstance(data, dict) or set(data) != {"sourceId", "targetId", "limit"} or
            type(data["limit"]) is not int or not 1 <= data["limit"] <= 500):
        abort(400, description="请指定位置和 1–500 张迁移范围。")
    source, target = _locations(session, data["sourceId"], data["targetId"])
    eligible = sa.select(Media.post_id, sa.func.coalesce(Post.file_size, 0)).join(
        Post, Post.post_id == Media.post_id).where(
        Media.storage_location_id == source.id, Media.status.in_(("ready", "failed", "trashed")))
    rows = session.execute(eligible.order_by(Media.post_id).limit(data["limit"])).all()
    ids = [media_id for media_id, _ in rows]
    size = sum(bytes_ for _, bytes_ in rows)
    total = session.scalar(sa.select(sa.func.count()).select_from(eligible.subquery()))
    used = storage.usage_by_location(session).get(target.id, (0, 0))[1]
    if target.capacity_bytes is not None and used + size > target.capacity_bytes:
        abort(409, description="目标位置容量不足。")
    token = uuid.uuid4().hex
    expires = now() + timedelta(minutes=10)
    session.add(StorageMigrationPreview(id=token, created_by=admin_id, source_id=source.id,
        target_id=target.id, source_version=source.version, target_version=target.version,
        media_ids=ids, bytes_total=size, expires_at=expires))
    session.flush()
    return {"previewId": token, "expiresAt": expires.isoformat(), "sourceId": source.id,
            "targetId": target.id, "mediaCount": len(ids), "bytes": size,
            "remaining": total - len(ids), "sampleIds": ids[:20]}


def apply(session, admin_id, data):
    if (not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or
            not isinstance(data["previewId"], str) or len(data["previewId"]) != 32 or
            data["confirm"] is not True):
        abort(400, description="请确认存储迁移预览。")
    row = session.get(StorageMigrationPreview, data["previewId"], with_for_update=True)
    if not row or row.created_by != admin_id or row.expires_at <= now():
        abort(409, description="存储迁移预览已失效。")
    source, target = _locations(session, row.source_id, row.target_id, lock=True)
    if source.version != row.source_version or target.version != row.target_version:
        abort(409, description="存储位置已改变，请重新预览。")
    current = session.execute(sa.select(Media.post_id, sa.func.coalesce(Post.file_size, 0)).join(
        Post, Post.post_id == Media.post_id).where(
        Media.post_id.in_(row.media_ids), Media.storage_location_id == source.id,
        Media.status.in_(("ready", "failed", "trashed"))).order_by(Media.post_id)).all()
    if [media_id for media_id, _ in current] != row.media_ids or sum(size for _, size in current) != row.bytes_total:
        abort(409, description="迁移范围已改变，请重新预览。")
    used = storage.usage_by_location(session).get(target.id, (0, 0))[1]
    if target.capacity_bytes is not None and used + row.bytes_total > target.capacity_bytes:
        abort(409, description="目标位置容量不足，请重新预览。")
    job = StorageMigrationJob(id=uuid.uuid4().hex, created_by=admin_id, source_id=source.id,
        target_id=target.id, source_version=source.version, target_version=target.version,
        status="running" if current else "completed", total_count=len(current), bytes_total=row.bytes_total)
    session.add(job)
    session.flush()
    session.add_all(StorageMigrationItem(job_id=job.id, media_id=media_id) for media_id, _ in current)
    session.delete(row)
    session.flush()
    return detail(session, job.id)


def detail(session, job_id):
    job = session.get(StorageMigrationJob, job_id)
    if not job:
        abort(404, description="找不到存储迁移作业。")
    counts = dict(session.execute(sa.select(StorageMigrationItem.status, sa.func.count()).where(
        StorageMigrationItem.job_id == job_id).group_by(StorageMigrationItem.status)).all())
    errors = session.execute(sa.select(StorageMigrationItem.media_id, StorageMigrationItem.error).where(
        StorageMigrationItem.job_id == job_id, StorageMigrationItem.status == "failed"
    ).order_by(StorageMigrationItem.media_id).limit(20)).all()
    return {"id": job.id, "status": job.status, "sourceId": job.source_id, "targetId": job.target_id,
            "total": job.total_count, "bytes": job.bytes_total, "completed": counts.get("completed", 0),
            "failed": counts.get("failed", 0),
            "pending": counts.get("pending", 0) + counts.get("processing", 0),
            "errors": [{"mediaId": media_id, "message": error} for media_id, error in errors],
            "createdAt": job.created_at.isoformat()}


def list_jobs(session, after, limit):
    query = sa.select(StorageMigrationJob)
    if after:
        anchor = session.get(StorageMigrationJob, after)
        if not anchor:
            abort(400, description="迁移作业分页游标无效。")
        query = query.where(sa.tuple_(StorageMigrationJob.created_at, StorageMigrationJob.id) <
                            (anchor.created_at, anchor.id))
    rows = list(session.scalars(query.order_by(
        StorageMigrationJob.created_at.desc(), StorageMigrationJob.id.desc()).limit(limit + 1)))
    page = rows[:limit]
    return {"items": [detail(session, job.id) for job in page],
            "next": page[-1].id if len(rows) > limit else None}


def cancel(session, job_id, data):
    if not isinstance(data, dict) or data != {"confirm": True}:
        abort(400, description="请确认取消存储迁移。")
    job = session.get(StorageMigrationJob, job_id, with_for_update=True)
    if not job:
        abort(404, description="找不到存储迁移作业。")
    if job.status == "running":
        job.status, job.updated_at = "cancelled", now()
        session.execute(sa.update(StorageMigrationItem).where(
            StorageMigrationItem.job_id == job_id, StorageMigrationItem.status == "pending")
            .values(status="cancelled"))
        session.flush()
    return detail(session, job_id)


def _hash(path):
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _sha1(path):
    digest = hashlib.sha1()
    with open(path, "rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _local_path(root, category, identifier, name=None):
    from app.storage import keys
    return (keys.original_path(root, identifier) if category == "original" else
            keys.variant_path(root, identifier, name))


def _fetch(location, category, identifier, name, root, temp):
    if location["kind"] == "local":
        path = _local_path(root, category, identifier, name)
        if not path.is_file():
            raise OSError("source object missing")
        return path
    response = storage.get_object(location, category, identifier, name)
    path = Path(temp) / f"{category}-{name or 'original'}"
    body = response["Body"]
    try:
        with path.open("wb") as handle:
            shutil.copyfileobj(body, handle)
    finally:
        body.close()
    return path


def _remote_hash(location, category, identifier, name):
    response = storage.get_object(location, category, identifier, name)
    digest, size = hashlib.sha256(), 0
    body = response["Body"]
    try:
        while chunk := body.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    finally:
        body.close()
    return digest.hexdigest(), size


def _put_verified(location, category, identifier, name, source_path, root):
    expected = _hash(source_path)
    if location["kind"] == "local":
        destination = _local_path(root, category, identifier, name)
        if destination.exists():
            if _hash(destination) != expected:
                raise OSError("target object conflicts with different bytes")
            return None
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".migration-" + uuid.uuid4().hex)
        try:
            shutil.copyfile(source_path, temporary)
            if _hash(temporary) != expected:
                raise OSError("target verification failed")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        return ("local", destination, category, identifier, name)
    try:
        existing = _remote_hash(location, category, identifier, name)
    except HTTPException as error:
        if error.code != 404:
            raise
    else:
        if existing != expected:
            raise OSError("target object conflicts with different bytes")
        return None
    storage.put_file(location, category, identifier, source_path, name=name,
                     mime="application/octet-stream" if category == "original" else "image/webp")
    if _remote_hash(location, category, identifier, name) != expected:
        raise OSError("target verification failed")
    return ("s3", None, category, identifier, name)


def _finish(session, job):
    session.flush()
    remaining = session.scalar(sa.select(sa.func.count()).select_from(StorageMigrationItem).where(
        StorageMigrationItem.job_id == job.id,
        StorageMigrationItem.status.in_(("pending", "processing"))))
    if not remaining and job.status != "cancelled":
        failed = session.scalar(sa.select(sa.func.count()).select_from(StorageMigrationItem).where(
            StorageMigrationItem.job_id == job.id, StorageMigrationItem.status == "failed"))
        job.status = "partial" if failed else "completed"
    job.updated_at = now()


def run_one(root=None):
    session = db.session
    root = root or config.config["data_dir"]
    try:
        item = session.scalar(sa.select(StorageMigrationItem).join(StorageMigrationJob).where(
            StorageMigrationJob.status == "running",
            sa.or_(StorageMigrationItem.status == "pending", sa.and_(
                StorageMigrationItem.status == "processing", StorageMigrationItem.lease_until < now()))
        ).order_by(StorageMigrationItem.media_id).with_for_update(of=StorageMigrationItem, skip_locked=True).limit(1))
        if item is None:
            session.rollback()
            return False
        job = session.get(StorageMigrationJob, item.job_id, with_for_update=True)
        media = session.get(Media, item.media_id)
        if not media or media.storage_location_id != job.source_id or media.status not in ("ready", "failed", "trashed"):
            item.status, item.error = "failed", "图片位置或状态已改变。"
            _finish(session, job)
            session.commit()
            return True
        try:
            source, target = _locations(session, job.source_id, job.target_id)
        except HTTPException:
            item.status, item.error = "failed", "存储位置不再可用。"
            _finish(session, job)
            session.commit()
            return True
        if source.version != job.source_version or target.version != job.target_version:
            item.status, item.error = "failed", "存储位置设置已改变。"
            _finish(session, job)
            session.commit()
            return True
        source_location, target_location = storage.snapshot(source), storage.snapshot(target)
        claim = uuid.uuid4().hex
        item.status, item.claim, item.lease_until = "processing", claim, now() + timedelta(minutes=5)
        job_id = job.id
        media_id, storage_key, variant_key, old_status = media.post_id, media.storage_key, media.variant_key, media.status
        animation_ready = media.animation_status == "ready"
        post = session.get(Post, media_id)
        expected_size, expected_sha1 = post.file_size, post.checksum
        session.commit()
        error = None
        with tempfile.TemporaryDirectory(dir=temp_dir()) as temp:
            try:
                originals = [("original", storage_key, None)]
                variants = [("variant", variant_key, name) for name in ("thumb", "preview")] if variant_key else []
                if animation_ready:
                    variants.append(("variant", variant_key, "animation"))
                if old_status == "ready" and not variants:
                    raise OSError("ready media lacks variants")
                for category, identifier, name in originals + variants:
                    path = _fetch(source_location, category, identifier, name, root, temp)
                    if category == "original":
                        digest = _sha1(path)
                        if (expected_size is not None and path.stat().st_size != expected_size) or (
                                expected_sha1 and digest != expected_sha1):
                            raise OSError("source checksum mismatch")
                    _put_verified(target_location, category, identifier, name, path, root)
            except Exception:
                session.rollback()
                error = "来源读取、目标复制或校验失败；位置未切换。"
        item = session.get(StorageMigrationItem, (job_id, media_id), with_for_update=True, populate_existing=True)
        job = session.get(StorageMigrationJob, job_id, with_for_update=True, populate_existing=True)
        switched = False
        if item.claim == claim:
            if not error and job.status == "running":
                try:
                    source, target = _locations(session, job.source_id, job.target_id, lock=True)
                except HTTPException:
                    error = "存储位置不再可用；未切换。"
                else:
                    if source.version == job.source_version and target.version == job.target_version:
                        used = storage.usage_by_location(session).get(target.id, (0, 0))[1]
                        if target.capacity_bytes is None or used + (expected_size or 0) <= target.capacity_bytes:
                            result = session.execute(sa.update(Media).where(
                                Media.post_id == media_id, Media.storage_location_id == source.id,
                                Media.status == old_status, Media.variant_key == variant_key
                            ).values(storage_location_id=target.id))
                            switched = bool(result.rowcount)
                if not switched:
                    error = error or "位置、容量或图片状态已改变；未切换。"
            item.status = "completed" if switched else "cancelled" if job.status == "cancelled" else "failed"
            item.error, item.claim, item.lease_until = error, None, None
            _finish(session, job)
        session.commit()
        # Concurrent jobs may have written or already committed the same object key.
        # Retain unreferenced copies for explicit cleanup instead of risking a live reference.
        return True
    finally:
        session.remove()
