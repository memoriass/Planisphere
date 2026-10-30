"""Process a confirmed directory snapshot one folder or original at a time."""
import uuid
from datetime import timedelta
from pathlib import PurePosixPath

import sqlalchemy as sa
from werkzeug.datastructures import FileStorage
from werkzeug.exceptions import HTTPException

from app.albums import albums
from app.maintenance import directory_import as imports
from app.media import media
from database.core import Account, Album, Media, now
from database.import_models import DirectoryImport, DirectoryImportFolder, DirectoryImportItem
from szurubooru import config, db
from szurubooru.model import Post


class DuplicateFound(Exception):
    def __init__(self, media_id):
        self.media_id = media_id


def _folder_album(session, job, relative):
    if not relative:
        return job.parent_id
    folder = session.get(DirectoryImportFolder, (job.id, relative))
    if not folder or folder.status != 'ready' or not folder.album_id:
        raise ValueError('上级目录未能映射到相册。')
    path = albums.require_album(session, folder.album_id, job.owner_id, write=True)
    prefix = path[:len(job.parent_snapshot)]
    if imports._snapshot(prefix) != job.parent_snapshot:
        raise ValueError('目标相册或祖先权限已变化。')
    expected = relative.split('/')
    suffix = path[len(prefix):]
    if len(suffix) != len(expected) or any(
            item['name'] != name or item['visibility'] != job.visibility for item, name in zip(suffix, expected)):
        raise ValueError('已映射相册的路径或可见性已变化。')
    return folder.album_id


def _finish_or_wait(session, job):
    pending = session.scalar(sa.select(sa.func.count()).select_from(DirectoryImportItem).where(
        DirectoryImportItem.job_id == job.id, DirectoryImportItem.status == 'processing'))
    if pending:
        session.rollback()
        return False
    failed_items = session.scalar(sa.select(sa.func.count()).select_from(DirectoryImportItem).where(
        DirectoryImportItem.job_id == job.id, DirectoryImportItem.status == 'failed'))
    failed_folders = session.scalar(sa.select(sa.func.count()).select_from(DirectoryImportFolder).where(
        DirectoryImportFolder.job_id == job.id, DirectoryImportFolder.status == 'failed'))
    job.status, job.updated_at = ('failed' if failed_items or failed_folders else 'completed'), now()
    session.commit()
    return True


def run_one():
    session = db.session
    try:
        job = session.scalar(sa.select(DirectoryImport).where(DirectoryImport.status.in_(['queued', 'running']))
                             .order_by(DirectoryImport.created_at, DirectoryImport.id)
                             .with_for_update(skip_locked=True).limit(1))
        if not job:
            session.rollback()
            return False
        try:
            imports.check_parent(session, job)
        except HTTPException:
            job.status, job.updated_at = 'failed', now()
            session.commit()
            return True
        job.status, job.updated_at = 'running', now()
        folder = session.scalar(sa.select(DirectoryImportFolder).where(
            DirectoryImportFolder.job_id == job.id, DirectoryImportFolder.status == 'pending')
            .order_by(DirectoryImportFolder.depth, DirectoryImportFolder.path).limit(1))
        if folder:
            try:
                albums.lock_owner(session, job.owner_id)
                imports.check_parent(session, job)
                parent_id = _folder_album(session, job, folder.parent_path)
                existing = session.scalar(sa.select(Album).where(
                    Album.owner_id == job.owner_id, Album.parent_id == parent_id, Album.name == folder.name))
                if existing and existing.visibility != job.visibility:
                    raise ValueError('同名相册的可见性与确认的导入设置不同。')
                if existing:
                    folder.album_id = existing.id
                else:
                    created = albums.save_album(session, job.owner_id, {
                        'name': folder.name, 'parentId': parent_id, 'visibility': job.visibility})
                    folder.album_id = created['id']
                folder.status, folder.error = 'ready', None
            except (ValueError, HTTPException) as error:
                folder.status = 'failed'
                folder.error = error.description if isinstance(error, HTTPException) else str(error)
            session.commit()
            return True
        # One live claim per job prevents the same snapshot from racing its own skip policy.
        active = session.scalar(sa.select(sa.func.count()).select_from(DirectoryImportItem).where(
            DirectoryImportItem.job_id == job.id, DirectoryImportItem.status == 'processing',
            DirectoryImportItem.lease_until >= now()))
        if active:
            session.rollback()
            return False
        item = session.scalar(sa.select(DirectoryImportItem).where(
            DirectoryImportItem.job_id == job.id,
            sa.or_(DirectoryImportItem.status == 'pending', sa.and_(
                DirectoryImportItem.status == 'processing', DirectoryImportItem.lease_until < now())))
            .order_by(DirectoryImportItem.ordinal).with_for_update(skip_locked=True).limit(1))
        if not item:
            return _finish_or_wait(session, job)
        try:
            album_id = _folder_album(session, job, item.folder)
        except (ValueError, HTTPException) as error:
            item.status = 'failed'
            item.error = error.description if isinstance(error, HTTPException) else str(error)
            session.commit()
            return True
        claim = uuid.uuid4().hex
        item.status, item.claim, item.lease_until = 'processing', claim, now() + timedelta(minutes=5)
        item.attempts += 1
        job_id, ordinal, owner_id = job.id, item.ordinal, job.owner_id
        relative, root, expected_sha, expected_size = item.path, job.source_root, item.sha256, item.size
        policy = job.duplicate_policy
        session.commit()

        def receipt(transaction, created):
            current = transaction.scalar(sa.select(DirectoryImportItem).where(
                DirectoryImportItem.job_id == job_id, DirectoryImportItem.ordinal == ordinal).with_for_update())
            current_job = transaction.get(DirectoryImport, job_id)
            if not current or current.claim != claim or current.status != 'processing':
                raise ValueError('导入租约已被其他 worker 接管。')
            # Album mutations use this lock too: ACL validation and media/receipt commit
            # must be one serialized operation with respect to ancestor changes.
            albums.lock_owner(transaction, owner_id)
            imports.check_parent(transaction, current_job)
            if _folder_album(transaction, current_job, current.folder) != album_id:
                raise ValueError('导入目标相册已变化。')
            if created.sha256 != expected_sha:
                raise ValueError('来源文件内容已变化，请重新扫描并确认。')
            if policy == 'skip':
                existing = transaction.scalar(sa.select(Media.post_id).join(Album).join(Post).where(
                    Album.owner_id == owner_id, Media.status != 'trashed', Media.post_id != created.post_id,
                    Media.sha256 == expected_sha, Post.file_size == expected_size).limit(1))
                if existing:
                    raise DuplicateFound(existing)
            current.status, current.media_id, current.claim, current.lease_until = 'imported', created.post_id, None, None
            current.error = None

        try:
            path = imports.source_path(root, relative)
            with path.open('rb') as source:
                upload = FileStorage(stream=source, filename=PurePosixPath(relative).name)
                media.accept_upload(session, config.config['data_dir'], album_id, owner_id, upload,
                                    duplicate_action='keep', before_commit=receipt)
        except Exception as error:
            session.rollback()
            row = session.scalar(sa.select(DirectoryImportItem).where(
                DirectoryImportItem.job_id == job_id, DirectoryImportItem.ordinal == ordinal).with_for_update())
            if row and row.status == 'processing' and row.claim == claim:
                row.claim, row.lease_until = None, None
                if isinstance(error, DuplicateFound):
                    row.status, row.media_id, row.error = 'skipped', error.media_id, None
                else:
                    row.status = 'failed'
                    row.error = (error.description if isinstance(error, HTTPException)
                                 else str(error) if isinstance(error, ValueError)
                                 else '无法读取或导入文件；修复后可重试。')[:300]
                session.commit()
            else:
                session.rollback()
        return True
    finally:
        session.remove()
