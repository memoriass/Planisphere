"""Owner-confirmed analysis of existing originals; never changes or deletes files."""
import logging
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
import app.storage.storage as storage
import app.media.transparency as transparency
from app.albums import albums
from database.library_models import AlphaBackfillItem, AlphaBackfillJob, AlphaBackfillPreview
from database.models import Album, Media, now

log = logging.getLogger(__name__)


def _scope(session, owner_id, album_id):
    conditions = [Album.owner_id == owner_id, Media.status == 'ready']
    if album_id is not None:
        albums.require_album(session, album_id, owner_id, write=True)
        descendants = sa.select(Album.id).where(Album.id == album_id, Album.owner_id == owner_id).cte(recursive=True)
        child = sa.orm.aliased(Album)
        descendants = descendants.union_all(sa.select(child.id).where(
            child.parent_id == descendants.c.id, child.owner_id == owner_id))
        conditions.append(Media.album_id.in_(sa.select(descendants.c.id)))
    return conditions


def _in_scope(session, job, media):
    if not media or media.album.owner_id != job.owner_id:
        return False
    if job.scope_album_id is None:
        return True
    try:
        return any(row['id'] == job.scope_album_id
                   for row in albums.require_album(session, media.album_id, job.owner_id, write=True))
    except HTTPException:
        return False


def preview(session, owner_id, data):
    allowed = {'limit', 'albumId', 'mediaId', 'after', 'includeUnknown', 'includeFailed'}
    if (not isinstance(data, dict) or set(data) - allowed or type(data.get('limit')) is not int
            or not 1 <= data['limit'] <= 500):
        abort(400, description="请指定 1 至 500 张待检测图片。")
    album_id, media_id, after = data.get('albumId'), data.get('mediaId'), data.get('after')
    include_unknown, include_failed = data.get('includeUnknown', False), data.get('includeFailed', False)
    if ((album_id is not None and (type(album_id) is not int or album_id < 1))
            or (media_id is not None and (type(media_id) is not int or media_id < 1))
            or (after is not None and (type(after) is not int or after < 1))
            or type(include_unknown) is not bool or type(include_failed) is not bool):
        abort(400, description='回填范围、游标或重试选项无效。')
    scope = _scope(session, owner_id, album_id)
    states = ['unprocessed'] + (['unknown'] if include_unknown else []) + (['failed'] if include_failed else [])
    scoped = sa.select(Media.post_id).join(Album).where(*scope)
    conditions = [Media.alpha_state.in_(states), Media.has_alpha.is_(None)]
    if media_id is not None:
        conditions.append(Media.post_id == media_id)
    if after is not None:
        conditions.append(Media.post_id > after)
    eligible = scoped.where(*conditions)
    ids = list(session.scalars(eligible.order_by(Media.post_id).limit(data["limit"])))
    remaining = session.scalar(sa.select(sa.func.count()).select_from(eligible.subquery())) - len(ids)
    counts = dict(session.execute(sa.select(Media.alpha_state, sa.func.count()).join(Album)
                                  .where(*scope).group_by(Media.alpha_state)).all())
    scope_counts = {'known': counts.get('known', 0), 'unprocessed': counts.get('unprocessed', 0),
                    'unknown': counts.get('unknown', 0), 'failed': counts.get('failed', 0)}
    token = uuid.uuid4().hex
    expires = now() + timedelta(minutes=10)
    next_after = ids[-1] if ids and remaining else None
    session.add(AlphaBackfillPreview(id=token, owner_id=owner_id, media_ids=ids, expires_at=expires,
                                     scope_album_id=album_id, states=states, after_id=after,
                                     next_after=next_after, batch_limit=data['limit'],
                                     target_media_id=media_id, scope_counts=scope_counts))
    session.flush()
    return {"previewId": token, "expiresAt": expires.isoformat(), "mediaCount": len(ids),
            "mediaIds": ids, "remainingUnknown": remaining, 'nextAfter': next_after,
            'scopeCounts': scope_counts, 'albumId': album_id, 'mediaId': media_id, 'after': after,
            'includeUnknown': include_unknown, 'includeFailed': include_failed}


def apply(session, owner_id, data):
    if (not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or
            not isinstance(data["previewId"], str) or len(data["previewId"]) != 32 or
            data["confirm"] is not True):
        abort(400, description="请确认透明属性回填预览。")
    row = session.get(AlphaBackfillPreview, data["previewId"], with_for_update=True)
    if not row or row.owner_id != owner_id or row.expires_at < now():
        abort(409, description="回填预览已失效，请重新预览。")
    scope = _scope(session, owner_id, row.scope_album_id)
    ids = list(session.scalars(sa.select(Media.post_id).join(Album).where(
        *scope, Media.has_alpha.is_(None), Media.alpha_state.in_(row.states or ['unprocessed']),
        Media.post_id.in_(row.media_ids)).order_by(Media.post_id)))
    job = AlphaBackfillJob(id=uuid.uuid4().hex, owner_id=owner_id,
                           status="queued" if ids else "completed", total_count=len(ids),
                           scope_album_id=row.scope_album_id, states=row.states,
                           after_id=row.after_id, next_after=row.next_after, batch_limit=row.batch_limit,
                           target_media_id=row.target_media_id, scope_counts=row.scope_counts)
    session.add(job)
    session.flush()
    session.add_all(AlphaBackfillItem(job_id=job.id, media_id=media_id) for media_id in ids)
    session.delete(row)
    session.flush()
    return {"jobId": job.id, **describe(session, job)}


def describe(session, job):
    counts = dict(session.execute(sa.select(AlphaBackfillItem.status, sa.func.count()).where(
        AlphaBackfillItem.job_id == job.id).group_by(AlphaBackfillItem.status)).all())
    return {"id": job.id, "status": job.status, "total": job.total_count,
            "completed": counts.get("completed", 0), "failed": counts.get("failed", 0),
            "unknown": counts.get("unknown", 0),
            "cancelled": counts.get("cancelled", 0),
            "pending": counts.get("pending", 0) + counts.get("processing", 0),
            'albumId': job.scope_album_id, 'after': job.after_id, 'nextAfter': job.next_after,
            'mediaId': job.target_media_id, 'scopeCountsAtPreview': job.scope_counts,
            'batchLimit': job.batch_limit, 'includeUnknown': 'unknown' in (job.states or []),
            'includeFailed': 'failed' in (job.states or []),
            "createdAt": job.created_at.isoformat()}


def jobs(session, owner_id, after=None, limit=30):
    query = sa.select(AlphaBackfillJob).where(AlphaBackfillJob.owner_id == owner_id)
    if after is not None:
        anchor = session.get(AlphaBackfillJob, after)
        if not anchor or anchor.owner_id != owner_id:
            abort(400, description="回填任务分页游标无效。")
        query = query.where(sa.tuple_(AlphaBackfillJob.created_at, AlphaBackfillJob.id) <
                            (anchor.created_at, anchor.id))
    rows = list(session.scalars(query.order_by(
        AlphaBackfillJob.created_at.desc(), AlphaBackfillJob.id.desc()).limit(limit + 1)))
    page = rows[:limit]
    return {"items": [describe(session, row) for row in page],
            "next": page[-1].id if len(rows) > limit else None}


def detail(session, owner_id, job_id):
    job = session.get(AlphaBackfillJob, job_id)
    if not job or job.owner_id != owner_id:
        abort(404, description="找不到回填任务。")
    failures = session.execute(sa.select(AlphaBackfillItem.media_id, AlphaBackfillItem.error).where(
        AlphaBackfillItem.job_id == job.id, AlphaBackfillItem.status.in_(("failed", "unknown"))
    ).order_by(AlphaBackfillItem.media_id).limit(20)).all()
    return {**describe(session, job), "errors": [
        {"mediaId": media_id, "message": error} for media_id, error in failures]}


def items(session, owner_id, job_id, after, limit, status=None):
    job = session.get(AlphaBackfillJob, job_id)
    if not job or job.owner_id != owner_id:
        abort(404, description='找不到回填任务。')
    if status and status not in ('pending', 'processing', 'completed', 'unknown', 'failed', 'cancelled'):
        abort(400, description='回填项目状态无效。')
    query = sa.select(AlphaBackfillItem).where(
        AlphaBackfillItem.job_id == job_id, AlphaBackfillItem.media_id > after)
    if status:
        query = query.where(AlphaBackfillItem.status == status)
    rows = list(session.scalars(query.order_by(AlphaBackfillItem.media_id).limit(limit + 1)))
    more, rows = len(rows) > limit, rows[:limit]
    return {'items': [{'mediaId': row.media_id, 'status': row.status, 'error': row.error} for row in rows],
            'next': rows[-1].media_id if more else None}


def cancel(session, owner_id, job_id, data):
    if not isinstance(data, dict) or data != {"confirm": True}:
        abort(400, description="请确认取消回填。")
    job = session.get(AlphaBackfillJob, job_id, with_for_update=True)
    if not job or job.owner_id != owner_id:
        abort(404, description="找不到回填任务。")
    if job.status in ("queued", "running"):
        job.status, job.updated_at = "cancelled", now()
        session.execute(sa.update(AlphaBackfillItem).where(
            AlphaBackfillItem.job_id == job.id, AlphaBackfillItem.status == "pending"
        ).values(status="cancelled"))
        session.flush()
    return describe(session, job)


def resume(session, owner_id, job_id, data):
    if data != {'confirm': True}:
        abort(400, description='请确认继续回填。')
    job = session.get(AlphaBackfillJob, job_id, with_for_update=True)
    if not job or job.owner_id != owner_id:
        abort(404, description='找不到回填任务。')
    if job.status != 'cancelled':
        abort(409, description='只有已取消的回填任务可以继续。')
    scope = _scope(session, owner_id, job.scope_album_id)
    eligible = sa.select(Media.post_id).join(Album).where(
        *scope, Media.has_alpha.is_(None), Media.alpha_state.in_(job.states or ['unprocessed']))
    session.execute(sa.update(AlphaBackfillItem).where(
        AlphaBackfillItem.job_id == job.id, AlphaBackfillItem.status == 'cancelled',
        AlphaBackfillItem.media_id.in_(eligible)).values(status='pending', error=None, claim=None, lease_until=None))
    job.status, job.updated_at = 'queued', now()
    session.flush()
    _finish(session, job)
    return describe(session, job)


def run_one(root=None):
    """Claim one row, inspect the original outside a transaction, then commit if still owned."""
    session = db.session
    try:
        item = session.scalar(sa.select(AlphaBackfillItem).join(AlphaBackfillJob).where(
            AlphaBackfillJob.status.in_(("queued", "running")),
            sa.or_(AlphaBackfillItem.status == "pending", sa.and_(
                AlphaBackfillItem.status == "processing", AlphaBackfillItem.lease_until < now()))
        ).order_by(AlphaBackfillItem.media_id).with_for_update(of=AlphaBackfillItem, skip_locked=True).limit(1))
        if item is None:
            session.rollback()
            return False
        job = session.get(AlphaBackfillJob, item.job_id, with_for_update=True)
        media = session.get(Media, item.media_id)
        if not media or media.status != "ready" or media.has_alpha is not None or not _in_scope(session, job, media):
            item.status, item.error = "cancelled", "图片状态或确认的相册范围已改变。"
            _finish(session, job)
            session.commit()
            return True
        claim = uuid.uuid4().hex
        item.status, item.claim, item.lease_until = "processing", claim, now() + timedelta(minutes=5)
        job.status, job.updated_at = "running", now()
        location = storage.media_location(session, media)
        key = media.storage_key
        session.commit()
        try:
            if location["kind"] == "s3":
                with tempfile.TemporaryDirectory(dir=temp_dir()) as folder:
                    path = Path(folder) / "original"
                    response = storage.get_object(location, "original", key)
                    body = response["Body"]
                    try:
                        with path.open("wb") as handle:
                            shutil.copyfileobj(body, handle)
                    finally:
                        body.close()
                    analysis = transparency.analyze_file(path)
            else:
                from app.storage.keys import original_path
                path = original_path(root or config.config["data_dir"], key)
                analysis = transparency.analyze_file(path)
            error = None
        except Exception:
            log.exception("Alpha backfill failed for media %s", media.post_id)
            analysis, error = None, "原图读取或分析失败。"
        item = session.get(AlphaBackfillItem, (job.id, media.post_id), with_for_update=True, populate_existing=True)
        job = session.get(AlphaBackfillJob, job.id, with_for_update=True, populate_existing=True)
        if item.claim == claim:
            albums.lock_owner(session, job.owner_id)
            session.refresh(media)
            if job.status == "cancelled":
                item.status, item.error = 'cancelled', None
            elif not _in_scope(session, job, media):
                item.status, item.error = 'cancelled', '图片已移出确认的相册范围。'
            elif analysis:
                result = session.execute(sa.update(Media).where(
                    Media.post_id == media.post_id, Media.status == "ready", Media.has_alpha.is_(None),
                    Media.album_id.in_(sa.select(Album.id).where(Album.owner_id == job.owner_id))
                ).values(**analysis))
                item.status = ('unknown' if analysis['alpha_state'] == 'unknown' else 'completed') if result.rowcount else 'cancelled'
                item.error = analysis['alpha_error'] if item.status == 'unknown' else None
            else:
                session.execute(sa.update(Media).where(
                    Media.post_id == media.post_id, Media.status == 'ready', Media.has_alpha.is_(None),
                    Media.album_id.in_(sa.select(Album.id).where(Album.owner_id == job.owner_id))
                ).values(alpha_state='failed', alpha_error=error))
                item.status, item.error = 'failed', error
            item.claim, item.lease_until = None, None
            _finish(session, job)
        session.commit()
        return True
    finally:
        session.remove()


def _finish(session, job):
    session.flush()
    remaining = session.scalar(sa.select(sa.func.count()).select_from(AlphaBackfillItem).where(
        AlphaBackfillItem.job_id == job.id, AlphaBackfillItem.status.in_(("pending", "processing"))))
    if not remaining and job.status != "cancelled":
        failed = session.scalar(sa.select(sa.func.count()).select_from(AlphaBackfillItem).where(
            AlphaBackfillItem.job_id == job.id, AlphaBackfillItem.status.in_(("failed", "unknown", "cancelled"))))
        job.status = "partial" if failed else "completed"
    job.updated_at = now()
