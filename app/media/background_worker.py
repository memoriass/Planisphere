"""One local CPU inference at a time with claim recovery and expiry cleanup."""
import logging
import os
import re
import time
import uuid
from datetime import timedelta
import sqlalchemy as sa
from PIL import Image
from szurubooru import db
from database.models import BackgroundRemovalJob, now
from app.media import background_model, background_removal as service
from app.metadata.metadata_providers import original_stream

log = logging.getLogger(__name__)
_last_sweep = 0.0
_sweep_iterator = None


def sweep_old_files(session):
    global _last_sweep, _sweep_iterator
    if _last_sweep and time.monotonic() - _last_sweep < 300:
        return False
    _last_sweep = time.monotonic()
    folder = service.output_path('0' * 32).parent
    if not folder.is_dir():
        return True
    try:
        if _sweep_iterator is None:
            _sweep_iterator = os.scandir(folder)
        for _ in range(100):
            entry = next(_sweep_iterator, None)
            if entry is None:
                _sweep_iterator.close()
                _sweep_iterator = None
                break
            if not re.fullmatch(r'[0-9a-f]{32}(?:\.[0-9a-f]{32}\.tmp|\.png)', entry.name):
                continue
            try:
                if not entry.is_file(follow_symlinks=False) or entry.stat(follow_symlinks=False).st_mtime >= time.time() - service.TTL.total_seconds():
                    continue
                job = session.get(BackgroundRemovalJob, entry.name[:32])
                if job is None or (entry.name.endswith('.tmp') and job.status != 'processing'):
                    os.unlink(entry.path)
            except OSError:
                log.warning('Could not remove an orphan background removal file.')
    except OSError:
        if _sweep_iterator is not None:
            _sweep_iterator.close()
            _sweep_iterator = None
        log.warning('Could not scan background removal temporary files.')
    return True


def run_one():
    session = db.session
    engine = db._engine
    with engine.connect() as guard:
        if not guard.scalar(sa.text('SELECT pg_try_advisory_lock(78126, 1)')):
            return False
        try:
            sweep = sweep_old_files(session)
            expired = session.scalars(sa.select(BackgroundRemovalJob).where(
                BackgroundRemovalJob.expires_at < now(), BackgroundRemovalJob.status != 'expired'
            ).with_for_update(skip_locked=True).limit(20)).all()
            for old in expired:
                try:
                    service.output_path(old.id).unlink(missing_ok=True)
                    folder = service.output_path(old.id).parent
                    for partial in folder.glob(old.id + '.*.tmp'):
                        partial.unlink(missing_ok=True)
                    old.status = 'expired'
                except OSError:
                    log.warning('Could not remove an expired background removal file; will retry.')
            if expired:
                session.commit()
            if sweep:
                session.execute(sa.delete(BackgroundRemovalJob).where(
                    BackgroundRemovalJob.status == 'expired', BackgroundRemovalJob.saved_media_id.is_(None),
                    BackgroundRemovalJob.expires_at < now() - timedelta(days=7)))
                session.commit()
            job = session.scalar(sa.select(BackgroundRemovalJob).where(
                BackgroundRemovalJob.expires_at > now(), sa.or_(
                    BackgroundRemovalJob.status == 'queued',
                    sa.and_(BackgroundRemovalJob.status == 'processing', BackgroundRemovalJob.lease_until < now())
                )).order_by(BackgroundRemovalJob.created_at).with_for_update(skip_locked=True).limit(1))
            if not job:
                session.rollback()
                return bool(expired)
            claim = uuid.uuid4().hex
            job.status, job.claim, job.lease_until = 'processing', claim, now() + timedelta(minutes=20)
            job_id, user_id, media_id = job.id, job.owner_id, job.media_id
            session.commit()
            output = service.output_path(job_id)
            temporary = output.with_name(job_id + '.' + claim + '.tmp')
            output.parent.mkdir(parents=True, exist_ok=True)
            try:
                item = service.source(session, media_id, user_id)
                with original_stream(session, item) as stream, Image.open(stream) as image:
                    if getattr(image, 'n_frames', 1) != 1:
                        raise ValueError('暂不支持处理动画，请选择静态图片。')
                    if image.width * image.height > service.MAX_PIXELS:
                        raise ValueError('图片超过抠图处理的 1600 万像素上限。')
                    result = background_model.remove_background(image)
                    result.save(temporary, 'PNG')
                session.rollback()
                # Recheck source ACL before publishing a temporary result.
                service.source(session, media_id, user_id)
                current = session.scalar(sa.select(BackgroundRemovalJob).where(
                    BackgroundRemovalJob.id == job_id, BackgroundRemovalJob.claim == claim,
                    BackgroundRemovalJob.expires_at > now()).with_for_update())
                if current:
                    temporary.replace(output)
                    current.status, current.error, current.lease_until = 'ready', None, None
                    current.expires_at = now() + service.TTL
                    session.commit()
                else:
                    session.rollback()
            except Exception as error:
                session.rollback()
                log.warning('Background removal job failed: %s', type(error).__name__)
                detail = str(error) if isinstance(error, ValueError) else '图片处理失败或来源不可读取。'
                session.execute(sa.update(BackgroundRemovalJob).where(
                    BackgroundRemovalJob.id == job_id, BackgroundRemovalJob.claim == claim
                ).values(status='failed', error=detail[:200], lease_until=None))
                session.commit()
            finally:
                temporary.unlink(missing_ok=True)
            return True
        finally:
            session.remove()
            guard.execute(sa.text('SELECT pg_advisory_unlock(78126, 1)'))
