"""Owner-scoped ephemeral background removal and confirmed save."""
import uuid
from datetime import timedelta
from pathlib import Path
from flask import abort
from werkzeug.datastructures import FileStorage
import sqlalchemy as sa
from database.models import BackgroundRemovalJob, Media, now
from app.albums import albums
from app.media import media, background_model
from config.paths import temp_dir

MAX_PIXELS = 16000000
TTL = timedelta(hours=24)


def output_path(job_id):
    return temp_dir() / 'background-removal' / f'{job_id}.png'


def source(session, media_id, user_id):
    item = media.visible_candidates(session, [media_id], user_id).get(media_id)
    if not item or item.status != 'ready':
        abort(404, description='找不到可读取的原图。')
    return item


def job_for(session, job_id, user_id, *, lock=False):
    query = sa.select(BackgroundRemovalJob).where(BackgroundRemovalJob.id == job_id,
                                                   BackgroundRemovalJob.owner_id == user_id)
    if lock:
        query = query.with_for_update()
    job = session.scalar(query)
    if not job:
        abort(404, description='找不到处理任务。')
    source(session, job.media_id, user_id)
    return job


def serialize(job):
    expired = job.expires_at <= now()
    return {'id': job.id, 'status': 'expired' if expired else job.status,
            'error': job.error, 'expiresAt': job.expires_at.isoformat(),
            'savedMediaId': job.saved_media_id, 'savedAlbumId': job.saved_album_id}


def create(session, media_id, user_id):
    item = source(session, media_id, user_id)
    if item.animated:
        abort(400, description='暂不支持处理动画，请选择静态图片。')
    if item.width * item.height > MAX_PIXELS:
        abort(400, description='图片超过抠图处理的 1600 万像素上限。')
    model_status = background_model.status()
    if not model_status['available']:
        abort(503, description=model_status['reason'])
    job = BackgroundRemovalJob(id=uuid.uuid4().hex, owner_id=user_id, media_id=media_id,
                               status='queued', expires_at=now() + TTL)
    session.add(job)
    session.commit()
    return serialize(job)


def save(session, job_id, user_id, album_id):
    job = job_for(session, job_id, user_id, lock=True)
    if job.saved_media_id:
        if album_id != job.saved_album_id:
            abort(409, description='此结果已另存至其他相册。')
        return {'mediaId': job.saved_media_id, 'albumId': job.saved_album_id, 'expiresAt': job.expires_at.isoformat()}
    if job.expires_at <= now():
        abort(410, description='处理结果已过期。')
    if job.status != 'ready':
        abort(409, description='处理结果尚未就绪。')
    original = source(session, job.media_id, user_id)
    source_path = albums.require_album(session, original.album_id, user_id)
    target_path = albums.require_album(session, album_id, user_id, write=True)
    if any(a['visibility'] != 'public' for a in source_path) and all(a['visibility'] == 'public' for a in target_path):
        abort(400, description='私密来源不能另存到公开相册。')
    path = output_path(job.id)
    if not path.is_file():
        abort(410, description='临时处理结果已不存在。')
    # Upload locks the account and commits the receipt with the new Media row.
    # Serialize album ACL changes with the final check and commit.
    for owner_id in sorted({source_path[-1]['owner_id'], target_path[-1]['owner_id']}):
        albums.lock_owner(session, owner_id)
    source_path = albums.require_album(session, original.album_id, user_id)
    target_path = albums.require_album(session, album_id, user_id, write=True)
    if any(a['visibility'] != 'public' for a in source_path) and all(a['visibility'] == 'public' for a in target_path):
        abort(400, description='私密来源不能另存到公开相册。')
    def receipt(db_session, saved):
        if job.expires_at <= now():
            abort(410, description='处理结果已过期。')
        job.saved_media_id = saved.post_id
        job.saved_album_id = album_id
        job.expires_at = max(job.expires_at, now() + TTL)
    from szurubooru import config
    with path.open('rb') as stream:
        upload = FileStorage(stream=stream, filename='background-removed.png', content_type='image/png')
        result = media.accept_upload(session, config.config['data_dir'], album_id, user_id, upload,
                                     duplicate_action='keep', before_commit=receipt)
    return {'mediaId': result['id'], 'albumId': album_id, 'expiresAt': job.expires_at.isoformat()}
