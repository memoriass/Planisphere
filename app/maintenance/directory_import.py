"""Scan and confirm a server-local directory without modifying its contents."""
import hashlib
import os
import uuid
from pathlib import Path

import sqlalchemy as sa
from flask import abort

from app.albums import albums
from config.paths import media_root
from config.import_roots import require_import_root
from database.core import now
from database.core import Account, Album, Media
from database.import_models import DirectoryImport, DirectoryImportFolder, DirectoryImportItem
from szurubooru.model import Post, User

EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif'}
MAX_ENTRIES = 200_000


def is_link(path):
    return path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction())


def source_path(root, relative):
    """Refuse links and path escapes again at execution, not just at scan time."""
    base = require_import_root(root)
    path = base
    for part in relative.split('/'):
        if part in ('', '.', '..') or '\\' in part:
            raise ValueError('invalid relative path')
        path = path / part
        if is_link(path):
            raise ValueError('source path contains a link')
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(base) or is_link(base):
        raise ValueError('source path escaped the selected directory')
    return resolved


def _snapshot(path):
    return [{'id': item['id'], 'version': item['version'], 'visibility': item['visibility']} for item in path]


def check_parent(session, job):
    try:
        require_import_root(job.source_root)
    except ValueError as error:
        abort(403, description=str(error))
    account = session.get(Account, job.owner_id)
    user = session.get(User, job.owner_id)
    if not account or not account.enabled or not user or user.rank != User.RANK_ADMINISTRATOR:
        abort(403, description='任务创建者已停用或不再是管理员。')
    if _snapshot(albums.require_album(session, job.parent_id, job.owner_id, write=True)) != job.parent_snapshot:
        abort(409, description='目标相册或祖先权限已变化，请重新扫描并确认。')


def scan(session, owner_id, data):
    if set(data) != {'source', 'parentId', 'visibility', 'duplicatePolicy'}:
        abort(400, description='请指定来源目录、目标相册、可见性和重复策略。')
    source, parent = data['source'], data['parentId']
    visibility, policy = data['visibility'], data['duplicatePolicy']
    if (not isinstance(source, str) or not source.strip() or type(parent) is not int or parent < 1
            or visibility not in ('private', 'public') or policy not in ('keep', 'skip')):
        abort(400, description='导入参数无效。')
    raw = Path(source).expanduser()
    if not raw.is_absolute() or is_link(raw):
        abort(400, description='来源必须是非链接的服务器绝对目录。')
    try:
        root = require_import_root(raw)
        if not root.is_dir():
            raise ValueError('not a directory')
        storage = media_root().resolve()
        if root == storage or root.is_relative_to(storage) or storage.is_relative_to(root):
            abort(400, description='来源不能包含或位于图库媒体存储目录。')
    except ValueError as error:
        abort(400, description=str(error))
    except OSError:
        abort(400, description='无法读取来源目录。')
    path = albums.require_album(session, parent, owner_id, write=True)
    if path[-1]['visibility'] != visibility:
        abort(409, description='根目录图片直接进入目标相册；请选择自身可见性与导入设置一致的相册。')
    job = DirectoryImport(id=uuid.uuid4().hex, owner_id=owner_id, source_root=str(root), parent_id=parent,
                          parent_snapshot=_snapshot(path), visibility=visibility, duplicate_policy=policy)
    session.add(job)
    session.flush()
    folders, items = [], []
    ignored = links = ordinal = folder_count = 0
    seen = set()

    def walk_error(error):
        raise error

    try:
        for directory, names, files in os.walk(root, topdown=True, followlinks=False, onerror=walk_error):
            names.sort()
            files.sort()
            current = Path(directory)
            relative_dir = '' if current == root else current.relative_to(root).as_posix()
            safe_dir = root if not relative_dir else source_path(root, relative_dir)
            if is_link(root) or not safe_dir.is_dir():
                raise OSError('source directory changed while scanning')
            kept = []
            for name in names:
                child = current / name
                if is_link(child):
                    links += 1
                    continue
                relative = child.relative_to(root).as_posix()
                if len(name) > 120 or len(relative.encode('utf-8')) > 1800:
                    abort(400, description='目录名称或相对路径过长，请调整后重新扫描。')
                kept.append(name)
                folder_count += 1
                if ordinal + folder_count > MAX_ENTRIES:
                    abort(400, description='单次导入超过 200000 项，请拆分目录。')
                folders.append({'job_id': job.id, 'path': relative,
                                'parent_path': '' if current == root else current.relative_to(root).as_posix(),
                                'name': name, 'depth': len(child.relative_to(root).parts), 'status': 'pending'})
            names[:] = kept
            for name in files:
                candidate = current / name
                if is_link(candidate):
                    links += 1
                    continue
                if candidate.suffix.lower() not in EXTENSIONS:
                    ignored += 1
                    continue
                relative = candidate.relative_to(root).as_posix()
                if len(relative.encode('utf-8')) > 1800:
                    abort(400, description='文件相对路径过长，请调整后重新扫描。')
                ordinal += 1
                if ordinal + folder_count > MAX_ENTRIES:
                    abort(400, description='单次导入超过 200000 项，请拆分目录。')
                row = {'job_id': job.id, 'ordinal': ordinal, 'path': relative,
                       'folder': '' if current == root else current.relative_to(root).as_posix(),
                       'status': 'pending', 'attempts': 0}
                try:
                    safe = safe_dir / name
                    if is_link(safe):
                        raise ValueError('source file became a link')
                    with safe.open('rb') as handle:
                        digest = hashlib.file_digest(handle, 'sha256').hexdigest()
                        row.update(size=handle.tell(), sha256=digest)
                    identity = (row['size'], digest)
                    row['duplicate_earlier'] = identity in seen
                    seen.add(identity)
                except (OSError, ValueError):
                    row.update(status='failed', error='扫描时无法读取文件；请修复后重新扫描。')
                items.append(row)
                if len(items) >= 1000:
                    session.execute(sa.insert(DirectoryImportItem), items)
                    items.clear()
            if len(folders) >= 1000:
                session.execute(sa.insert(DirectoryImportFolder), folders)
                folders.clear()
        if folders:
            session.execute(sa.insert(DirectoryImportFolder), folders)
        if items:
            session.execute(sa.insert(DirectoryImportItem), items)
    except (OSError, ValueError):
        abort(400, description='扫描目录失败；没有创建可确认的预览。')
    duplicate_owner = sa.exists(sa.select(Media.post_id).join(Album).join(Post).where(
        Album.owner_id == owner_id, Media.status != 'trashed',
        Media.sha256 == DirectoryImportItem.sha256, Post.file_size == DirectoryImportItem.size))
    session.execute(sa.update(DirectoryImportItem).where(
        DirectoryImportItem.job_id == job.id, DirectoryImportItem.sha256.is_not(None))
        .values(duplicate_owner=duplicate_owner))
    counts = session.execute(sa.select(
        sa.func.count().filter(DirectoryImportItem.duplicate_owner),
        sa.func.count().filter(DirectoryImportItem.duplicate_earlier))
        .where(DirectoryImportItem.job_id == job.id)).one()
    job.ignored_count, job.skipped_links = ignored, links
    job.duplicate_owner_count, job.duplicate_batch_count = counts
    session.flush()
    return describe(session, job)


def get_job(session, owner_id, job_id):
    job = session.get(DirectoryImport, job_id)
    if not job or job.owner_id != owner_id:
        abort(404, description='找不到导入任务。')
    return job


def describe(session, job):
    files = dict(session.execute(sa.select(DirectoryImportItem.status, sa.func.count())
                                 .where(DirectoryImportItem.job_id == job.id)
                                 .group_by(DirectoryImportItem.status)).all())
    folders = dict(session.execute(sa.select(DirectoryImportFolder.status, sa.func.count())
                                   .where(DirectoryImportFolder.job_id == job.id)
                                   .group_by(DirectoryImportFolder.status)).all())
    size = session.scalar(sa.select(sa.func.coalesce(sa.func.sum(DirectoryImportItem.size), 0))
                          .where(DirectoryImportItem.job_id == job.id))
    root_count = session.scalar(sa.select(sa.func.count()).select_from(DirectoryImportItem).where(
        DirectoryImportItem.job_id == job.id, DirectoryImportItem.folder == ''))
    effective_public = all(p['visibility'] == 'public' for p in job.parent_snapshot)
    return {'id': job.id, 'source': job.source_root, 'parentId': job.parent_id,
            'parentPath': job.parent_snapshot, 'visibility': job.visibility,
            'effectivePublic': effective_public, 'rootFileCount': root_count,
            'rootEffectivePublic': effective_public, 'subfolderEffectivePublic': effective_public,
            'duplicatePolicy': job.duplicate_policy, 'status': job.status,
            'files': files, 'folders': folders, 'bytes': size,
            'ignoredFiles': job.ignored_count, 'skippedLinks': job.skipped_links,
            'duplicateOwnerCount': job.duplicate_owner_count, 'duplicateEarlierCount': job.duplicate_batch_count,
            'createdAt': job.created_at.isoformat(), 'updatedAt': job.updated_at.isoformat()}


def list_items(session, job, after, limit, status=None):
    if status and status not in ('pending', 'processing', 'imported', 'skipped', 'failed'):
        abort(400, description='导入项状态无效。')
    query = sa.select(DirectoryImportItem).where(
        DirectoryImportItem.job_id == job.id, DirectoryImportItem.ordinal > after)
    if status:
        query = query.where(DirectoryImportItem.status == status)
    rows = list(session.scalars(query.order_by(DirectoryImportItem.ordinal).limit(limit + 1)))
    more, rows = len(rows) > limit, rows[:limit]
    return {'items': [{'cursor': x.ordinal, 'path': x.path, 'size': x.size, 'sha256': x.sha256,
                       'duplicateOwner': x.duplicate_owner, 'duplicateEarlier': x.duplicate_earlier,
                       'status': x.status, 'mediaId': x.media_id, 'attempts': x.attempts, 'error': x.error}
                      for x in rows], 'next': rows[-1].ordinal if more else None}


def confirm(session, job, data):
    if set(data) != {'confirm', 'visibility'} or data['confirm'] is not True or data['visibility'] != job.visibility:
        abort(400, description='请确认预览中的目标可见性。')
    session.refresh(job, with_for_update=True)
    if job.status != 'preview':
        abort(409, description='导入预览已确认或不再有效。')
    check_parent(session, job)
    job.status, job.updated_at = 'queued', now()
    session.flush()
    return describe(session, job)


def pause(session, job, data):
    if data != {'confirm': True}:
        abort(400, description='请确认暂停导入。')
    session.refresh(job, with_for_update=True)
    if job.status not in ('queued', 'running'):
        abort(409, description='当前任务不可暂停。')
    job.status, job.updated_at = 'paused', now()
    session.flush()
    return describe(session, job)


def resume(session, job, data):
    if data != {'confirm': True}:
        abort(400, description='请确认继续导入。')
    session.refresh(job, with_for_update=True)
    if job.status not in ('paused', 'cancelled'):
        abort(409, description='只有已暂停或已取消任务可以继续。')
    check_parent(session, job)
    job.status, job.updated_at = 'queued', now()
    session.flush()
    return describe(session, job)


def cancel(session, job, data):
    if data != {'confirm': True}:
        abort(400, description='请确认取消尚未开始的导入项。')
    session.refresh(job, with_for_update=True)
    if job.status not in ('queued', 'running', 'paused', 'failed'):
        abort(409, description='当前任务不可取消。')
    job.status, job.updated_at = 'cancelled', now()
    session.flush()
    return describe(session, job)


def retry(session, job, data):
    if data != {'confirm': True}:
        abort(400, description='请确认重试失败的导入项。')
    session.refresh(job, with_for_update=True)
    if job.status != 'failed':
        abort(409, description='只有已结束且含失败项的任务可以重试。')
    check_parent(session, job)
    session.execute(sa.update(DirectoryImportFolder).where(
        DirectoryImportFolder.job_id == job.id, DirectoryImportFolder.status == 'failed')
        .values(status='pending', error=None))
    session.execute(sa.update(DirectoryImportItem).where(
        DirectoryImportItem.job_id == job.id, DirectoryImportItem.status == 'failed',
        DirectoryImportItem.sha256.is_not(None)).values(status='pending', error=None, claim=None, lease_until=None))
    job.status, job.updated_at = 'queued', now()
    session.flush()
    return describe(session, job)


def retry_item(session, job, ordinal, data):
    if data != {'confirm': True}:
        abort(400, description='请确认重试此导入项。')
    session.refresh(job, with_for_update=True)
    if job.status != 'failed':
        abort(409, description='只有已结束且含失败项的任务可以重试。')
    check_parent(session, job)
    item = session.get(DirectoryImportItem, (job.id, ordinal), with_for_update=True)
    if not item:
        abort(404, description='找不到导入项。')
    if item.status != 'failed' or item.sha256 is None:
        abort(409, description='此项不能重试，请重新扫描或检查状态。')
    folder = session.get(DirectoryImportFolder, (job.id, item.folder)) if item.folder else None
    if folder is not None and folder.status != 'ready':
        abort(409, description='上级目录映射失败，请重试整个任务。')
    item.status, item.error, item.claim, item.lease_until = 'pending', None, None, None
    job.status, job.updated_at = 'queued', now()
    session.flush()
    return describe(session, job)
