"""Previewed add/remove of formal tags on one or more owned media."""
from datetime import timedelta
import hashlib
from uuid import uuid4

import sqlalchemy as sa
from flask import abort

from szurubooru.model.post import Post, PostTag
import app.media.media as media
import app.tags.tag_relations as tag_relations
import app.tags.tag_writes as tag_writes
from database.models import TagBatchPreview, now


def tag_ids(session, media_id):
    return set(session.scalars(sa.select(PostTag.tag_id).where(PostTag.post_id == media_id)))


def fingerprint(ids):
    return hashlib.sha256(",".join(map(str, sorted(ids))).encode()).hexdigest()


def validate(data):
    if not isinstance(data, dict) or set(data) != {"mediaIds", "addTagIds", "removeTagIds"}:
        abort(400, description="请提供图片及待新增／移除的正式标签 ID。")
    media_ids, add_ids, remove_ids = (data[key] for key in ("mediaIds", "addTagIds", "removeTagIds"))
    if (not isinstance(media_ids, list) or not 1 <= len(media_ids) <= 100 or
            not isinstance(add_ids, list) or len(add_ids) > 20 or
            not isinstance(remove_ids, list) or len(remove_ids) > 20 or
            not add_ids and not remove_ids or
            any(type(item) is not int or item < 1 for values in (media_ids, add_ids, remove_ids)
                for item in values) or
            any(len(values) != len(set(values)) for values in (media_ids, add_ids, remove_ids))):
        abort(400, description="图片最多 100 张，新增／移除标签各最多 20 个且不能重复。")
    return media_ids, add_ids, remove_ids


def preview(session, owner_id, data):
    media_ids, requested, remove_ids = validate(data)
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    add_ids = tag_relations.implied_ids(session, requested)
    if set(add_ids) & set(remove_ids):
        abort(400, description="待移除标签与新增标签的蕴含结果冲突。")
    if add_ids and tag_writes.available_tag_ids(session, owner_id, add_ids) != set(add_ids):
        abort(400, description="新增标签不可用；仅可使用可见或已发布的正式标签。")
    fingerprint_map, items = {}, []
    for media_id in media_ids:
        media.authorized_media(session, media_id, owner_id, write=True)
        current = tag_ids(session, media_id)
        fingerprint_map[str(media_id)] = fingerprint(current)
        items.append({"mediaId": media_id, "addTagIds": [tag_id for tag_id in add_ids if tag_id not in current],
                      "removeTagIds": [tag_id for tag_id in remove_ids if tag_id in current]})
    session.execute(sa.delete(TagBatchPreview).where(TagBatchPreview.expires_at < now()))
    row = TagBatchPreview(id=uuid4().hex, owner_id=owner_id, media_ids=media_ids,
        requested_add_ids=requested, add_ids=add_ids, remove_ids=remove_ids,
        fingerprints=fingerprint_map, expires_at=now() + timedelta(minutes=10))
    session.add(row)
    return {"previewId": row.id, "expiresAt": row.expires_at.isoformat(),
            "mediaCount": len(items), "willAddCount": sum(len(item["addTagIds"]) for item in items),
            "willRemoveCount": sum(len(item["removeTagIds"]) for item in items),
            "items": items}


def apply(session, owner_id, data):
    if (not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or
            not isinstance(data["previewId"], str) or len(data["previewId"]) != 32 or
            data["confirm"] is not True):
        abort(400, description="请确认批量标签预览。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78126, 0)"))
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    row = session.get(TagBatchPreview, data["previewId"], with_for_update=True)
    if not row or row.owner_id != owner_id or row.expires_at <= now():
        abort(409, description="标签预览已过期，请重新预览。")
    if tag_relations.implied_ids(session, row.requested_add_ids) != row.add_ids:
        abort(409, description="标签蕴含关系已改变，请重新预览。")
    if row.add_ids and tag_writes.available_tag_ids(session, owner_id, row.add_ids) != set(row.add_ids):
        abort(409, description="标签可用范围已改变，请重新预览。")
    current_by_media = {}
    for media_id in row.media_ids:
        media.authorized_media(session, media_id, owner_id, write=True)
        session.execute(sa.select(Post.post_id).where(Post.post_id == media_id).with_for_update()).scalar_one()
        current = tag_ids(session, media_id)
        if fingerprint(current) != row.fingerprints[str(media_id)]:
            abort(409, description="图片标签已改变，请重新预览。")
        current_by_media[media_id] = current
    items = []
    for media_id, current in current_by_media.items():
        added = [tag_id for tag_id in row.add_ids if tag_id not in current]
        removed = [tag_id for tag_id in row.remove_ids if tag_id in current]
        for tag_id in added:
            session.add(PostTag(media_id, tag_id))
        if removed:
            session.execute(sa.delete(PostTag).where(PostTag.post_id == media_id,
                                                     PostTag.tag_id.in_(removed)))
        items.append({"mediaId": media_id, "addedTagIds": added, "removedTagIds": removed})
    session.delete(row)
    session.flush()
    return {"items": items, "mediaCount": len(items)}
