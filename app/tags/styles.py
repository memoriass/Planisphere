"""Managed style labels mapped only to formal Szurubooru tag IDs."""
from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa
from flask import abort

from szurubooru.model.tag import Tag
from szurubooru.model.post import PostTag
from database.models import Media, Style, StylePreview, StyleTag, now


def mapped_ids(session, style_id):
    return list(session.scalars(sa.select(StyleTag.tag_id).where(
        StyleTag.style_id == style_id).order_by(StyleTag.tag_id)))


def serialize(session, style):
    return {"id": style.id, "name": style.name, "enabled": style.enabled,
            "order": style.order, "version": style.version,
            "tagIds": mapped_ids(session, style.id), "needsRepair": False}


def admin_list(session):
    return {"items": [serialize(session, row) for row in session.scalars(
        sa.select(Style).order_by(Style.order, Style.id))]}


def enabled_ids(session, raw):
    if not raw:
        return []
    parts = raw.split(",")
    if len(parts) > 6 or any(not item.isascii() or not item.isdigit() or int(item) < 1 for item in parts):
        abort(400, description="风格编号无效。")
    ids = sorted(set(map(int, parts)))
    found = set(session.scalars(sa.select(Style.id).where(Style.id.in_(ids), Style.enabled.is_(True))))
    if set(ids) != found:
        abort(400, description="所选风格未启用或不存在。")
    return ids


def media_condition(style_ids):
    return sa.select(PostTag.post_id).join(StyleTag, StyleTag.tag_id == PostTag.tag_id).where(
        PostTag.post_id == Media.post_id, StyleTag.style_id.in_(style_ids)).exists()


def validate(session, style_id, values):
    style = session.get(Style, style_id)
    if not style:
        abort(404, description="风格不存在。")
    if not isinstance(values, dict) or set(values) != {"version", "name", "enabled", "order", "tagIds"}:
        abort(400, description="请提供完整风格设置。")
    name, enabled, order, tag_ids = (values[key] for key in ("name", "enabled", "order", "tagIds"))
    if (type(values["version"]) is not int or values["version"] != style.version or
            not isinstance(name, str) or not 1 <= len(name.strip()) <= 40 or
            type(enabled) is not bool or type(order) is not int or not 1 <= order <= 100 or
            not isinstance(tag_ids, list) or len(tag_ids) > 100 or
            any(type(item) is not int or item < 1 for item in tag_ids) or len(tag_ids) != len(set(tag_ids)) or
            (enabled and not tag_ids)):
        abort(409 if values.get("version") != style.version else 400,
              description="风格版本冲突或设置无效。")
    if session.scalar(sa.select(Style.id).where(Style.name == name.strip(), Style.id != style_id)):
        abort(409, description="风格名称已使用。")
    if tag_ids and set(session.scalars(sa.select(Tag.tag_id).where(Tag.tag_id.in_(tag_ids)))) != set(tag_ids):
        abort(400, description="风格映射只能引用现有正式标签 ID。")
    return style, {"version": style.version, "name": name.strip(), "enabled": enabled,
                   "order": order, "tagIds": tag_ids}


def preview(session, style_id, values, user_id):
    style, accepted = validate(session, style_id, values)
    import app.search.search as search
    owned = search.visible_posts(session, "mine", user_id)
    public = search.visible_posts(session, "public", None)
    visible = sa.union(sa.select(owned.c.post_id), sa.select(public.c.post_id)).subquery()
    session.execute(sa.delete(StylePreview).where(StylePreview.expires_at < now()))
    record = StylePreview(id=uuid4().hex, style_id=style.id, version=style.version,
                          values=accepted, expires_at=now() + timedelta(minutes=10))
    session.add(record)
    count = session.scalar(sa.select(sa.func.count(sa.distinct(PostTag.post_id))).join(
        visible, visible.c.post_id == PostTag.post_id).where(
        PostTag.tag_id.in_(accepted["tagIds"]))) if accepted["tagIds"] else 0
    return {"previewId": record.id, "expiresAt": record.expires_at.isoformat(),
            "matchingMediaCount": count or 0}


def apply(session, style_id, data):
    if not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or data["confirm"] is not True:
        abort(400, description="请确认风格设置预览。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78127, 0)"))
    preview_row = session.get(StylePreview, data["previewId"])
    if not preview_row or preview_row.style_id != style_id or preview_row.expires_at <= now():
        abort(409, description="风格预览已过期，请重新预览。")
    style, values = validate(session, style_id, preview_row.values)
    if preview_row.version != style.version:
        abort(409, description="风格版本已改变，请重新预览。")
    session.execute(sa.delete(StyleTag).where(StyleTag.style_id == style_id))
    session.flush()
    for tag_id in values["tagIds"]:
        session.add(StyleTag(style_id=style_id, tag_id=tag_id))
    style.name, style.enabled, style.order = values["name"], values["enabled"], values["order"]
    style.version += 1
    session.delete(preview_row)
    session.flush()
    return serialize(session, style)
