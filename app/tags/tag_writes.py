"""Single-media, additive writes using existing formal tag relations."""
import sqlalchemy as sa
from flask import abort

from szurubooru.model.post import PostTag
from database.models import PublishedTag
import app.media.media as media
import app.search.search as search
import app.tags.tag_relations as tag_relations


def available_tag_ids(session, user_id, ids):
    owned = search.visible_posts(session, "mine", user_id)
    public = search.visible_posts(session, "public", None)
    available = set(session.scalars(sa.select(PostTag.tag_id).join(
        owned, owned.c.post_id == PostTag.post_id).where(PostTag.tag_id.in_(ids))))
    available.update(session.scalars(sa.select(PostTag.tag_id).join(
        public, public.c.post_id == PostTag.post_id).where(PostTag.tag_id.in_(ids))))
    available.update(session.scalars(sa.select(PublishedTag.tag_id)
                                     .where(PublishedTag.tag_id.in_(ids))))
    return available


def append_existing(session, media_id, user_id, data):
    if (not isinstance(data, dict) or set(data) != {"tagIds", "confirm"} or
            data["confirm"] is not True or not isinstance(data["tagIds"], list) or
            not 1 <= len(data["tagIds"]) <= 20 or
            any(type(tag_id) is not int or tag_id < 1 for tag_id in data["tagIds"]) or
            len(set(data["tagIds"])) != len(data["tagIds"])):
        abort(400, description="请确认 1–20 个不同的正式标签 ID。")
    media.authorized_media(session, media_id, user_id, write=True)
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78126, 0)"))
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    ids = tag_relations.implied_ids(session, data["tagIds"])
    if available_tag_ids(session, user_id, ids) != set(ids):
        abort(400, description="标签不可用。")
    existing = set(session.scalars(sa.select(PostTag.tag_id).where(
        PostTag.post_id == media_id, PostTag.tag_id.in_(ids))))
    for tag_id in ids:
        if tag_id not in existing:
            session.add(PostTag(media_id, tag_id))
    session.flush()
    return {"mediaId": media_id, "addedTagIds": [tag_id for tag_id in ids if tag_id not in existing],
            "existingTagIds": [tag_id for tag_id in ids if tag_id in existing]}
