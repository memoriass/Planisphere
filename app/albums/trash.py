"""Confirmed reversible media removal without touching original bytes."""
import uuid
import hashlib
import json
from datetime import timedelta

import sqlalchemy as sa
from flask import abort

from szurubooru.model import Post
from szurubooru.model.pool import PoolPost
from szurubooru.model.post import PostTag
import app.albums.albums as albums
import app.albums.covers as covers
import app.media.media as media
from database.library_models import TrashPreview
from database.models import Album, Media, now


def _impact(session, media_id, version):
    tags = sorted(session.scalars(sa.select(PostTag.tag_id).where(PostTag.post_id == media_id)).all())
    collections = sorted(session.scalars(sa.select(PoolPost.pool_id).where(PoolPost.post_id == media_id)).all())
    size = session.scalar(sa.select(Post.file_size).where(Post.post_id == media_id))
    encoded = json.dumps([version, tags, collections, size], separators=(",", ":")).encode()
    return tags, collections, size, hashlib.sha256(encoded).hexdigest()[:16]


def _summary(item, album_name, size):
    return {"id": item.post_id, "name": item.filename, "album": {
        "id": item.album_id, "name": album_name}, "version": item.trash_version,
        "sizeBytes": size, "createdAt": item.created_at.isoformat()}


def list_items(session, owner_id, after=None, limit=30):
    if after is not None:
        anchor = session.scalar(sa.select(Media.post_id).join(Album).where(
            Media.post_id == after, Media.status == "trashed", Album.owner_id == owner_id))
        if anchor is None:
            abort(400, description="回收列表分页游标无效。")
    query = sa.select(Media, Album.name, Post.file_size).join(
        Album, Album.id == Media.album_id).join(Post, Post.post_id == Media.post_id).where(
        Album.owner_id == owner_id, Media.status == "trashed")
    if after is not None:
        query = query.where(Media.post_id < after)
    rows = session.execute(query.order_by(Media.post_id.desc()).limit(limit + 1)).all()
    page = rows[:limit]
    return {"items": [_summary(item, name, size) for item, name, size in page],
            "next": page[-1][0].post_id if len(rows) > limit else None}


def detail(session, owner_id, media_id):
    row = session.execute(sa.select(Media, Album.name, Post.file_size).join(
        Album, Album.id == Media.album_id).join(Post, Post.post_id == Media.post_id).where(
        Media.post_id == media_id, Media.status == "trashed", Album.owner_id == owner_id)).one_or_none()
    if row is None:
        abort(404, description="找不到回收图片。")
    item, album_name, size = row
    path = albums.path_to(session, item.album_id)
    return {**_summary(item, album_name, size),
            "albumPath": [{"id": ancestor["id"], "name": ancestor["name"]} for ancestor in path]}


def preview(session, owner_id, media_id):
    item = media.authorized_media(session, media_id, owner_id, write=True)
    if item.status != "ready":
        abort(409, description="只有已就绪图片可移入回收状态。")
    tags, collections, size, digest = _impact(session, media_id, item.trash_version)
    token = uuid.uuid4().hex[:16] + digest
    expires = now() + timedelta(minutes=10)
    session.add(TrashPreview(id=token, owner_id=owner_id, media_id=media_id,
                             media_version=item.trash_version, expires_at=expires))
    session.flush()
    return {"previewId": token, "expiresAt": expires.isoformat(), "mediaId": media_id,
            "version": item.trash_version, "bytesRetained": size,
            "tagIds": tags, "collectionIds": collections}


def apply(session, owner_id, media_id, data):
    if (not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or
            not isinstance(data["previewId"], str) or len(data["previewId"]) != 32 or
            data["confirm"] is not True):
        abort(400, description="请确认图片回收预览。")
    preview = session.get(TrashPreview, data["previewId"], with_for_update=True)
    if not preview or preview.owner_id != owner_id or preview.media_id != media_id or preview.expires_at < now():
        abort(409, description="图片回收预览已失效。")
    item = media.authorized_media(session, media_id, owner_id, write=True)
    session.refresh(item, with_for_update=True)
    if item.status != "ready" or item.trash_version != preview.media_version:
        abort(409, description="图片已被修改，请重新预览。")
    if _impact(session, media_id, item.trash_version)[3] != preview.id[16:]:
        abort(409, description="图片标签、集合引用或容量已改变，请重新预览。")
    item.status, item.trash_version = "trashed", item.trash_version + 1
    session.delete(preview)
    session.flush()
    covers.refresh_ancestors(session, item.album_id)
    return {"mediaId": media_id, "status": "trashed", "version": item.trash_version}


def restore(session, owner_id, media_id, data):
    if (not isinstance(data, dict) or set(data) != {"version", "confirm"} or
            type(data["version"]) is not int or data["confirm"] is not True):
        abort(400, description="请确认恢复图片。")
    item = media.authorized_media(session, media_id, owner_id, write=True)
    session.refresh(item, with_for_update=True)
    if item.status != "trashed" or item.trash_version != data["version"]:
        abort(409, description="图片状态或版本已改变。")
    item.status, item.trash_version = "ready", item.trash_version + 1
    session.flush()
    covers.refresh_ancestors(session, item.album_id)
    return media.serialize(item, can_edit=True)
