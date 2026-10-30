"""Gallery ownership, ACL and ordering around upstream Pool and PoolPost."""
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from flask import abort

from szurubooru.model import Pool, PoolCategory
from szurubooru.model.pool import PoolName, PoolPost
import app.albums.albums as albums
import app.media.media as media
import app.search.search as search
from database.library_models import Collection
from database.models import Album, Media


def visible_ids(user_id):
    if user_id is None:
        query, _ = search.public_query()
        return query.with_only_columns(Media.post_id).subquery()
    return sa.select(Media.post_id).join(Album).where(
        Album.owner_id == user_id, Media.status == "ready").subquery()


def require(session, collection_id, user_id, write=False):
    row = session.get(Collection, collection_id)
    if not row or (write and row.owner_id != user_id) or (
            not write and row.visibility != "public" and row.owner_id != user_id):
        abort(404, description="找不到集合，或你没有访问权限。")
    return row


def view(session, collection_id, user_id, scope=None):
    if scope not in (None, "public", "mine"):
        abort(400, description="集合范围无效。")
    if scope == "public":
        return require(session, collection_id, None), None
    if scope == "mine":
        if user_id is None:
            abort(401, description="请先登录。")
        return require(session, collection_id, user_id, write=True), user_id
    return require(session, collection_id, user_id), user_id


def _visible_members(session, row, user_id):
    owner_view = row.owner_id == user_id
    candidate = visible_ids(row.owner_id if owner_view else None)
    return sa.select(PoolPost.post_id, PoolPost.order).join(
        candidate, candidate.c.post_id == PoolPost.post_id).where(PoolPost.pool_id == row.pool_id)


def serialize(session, row, user_id):
    pool = session.get(Pool, row.pool_id)
    members = _visible_members(session, row, user_id).subquery()
    count = session.scalar(sa.select(sa.func.count()).select_from(members))
    cover = session.scalar(sa.select(members.c.post_id).order_by(members.c.order).limit(1))
    return {"id": row.pool_id, "name": row.name, "description": pool.description or "",
            "categoryId": pool.category_id, "visibility": row.visibility, "version": row.version,
            "createdAt": row.created_at.isoformat(), "visibleCount": count,
            "cover": f"/api/gallery/media/{cover}/thumb" if cover else None,
            "canEdit": row.owner_id == user_id}


def categories(session):
    return {"items": [{"id": row.pool_category_id, "name": row.name, "color": row.color,
                       "default": row.default} for row in session.scalars(
        sa.select(PoolCategory).order_by(PoolCategory.pool_category_id))]}


def _fields(session, data):
    if not isinstance(data, dict) or data.get("confirm") is not True:
        abort(400, description="请确认集合更改。")
    name = data.get("name")
    description = data.get("description", "")
    visibility = data.get("visibility", "private")
    category_id = data.get("categoryId")
    if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 120 or
            not isinstance(description, str) or len(description) > 2000 or
            visibility not in ("public", "private") or
            (category_id is not None and (type(category_id) is not int or category_id <= 0))):
        abort(400, description="集合名称、描述、分类或公开设置无效。")
    if category_id is None:
        category_id = session.scalar(sa.select(PoolCategory.pool_category_id).order_by(
            PoolCategory.default.desc(), PoolCategory.pool_category_id).limit(1))
    if not category_id or not session.get(PoolCategory, category_id):
        abort(400, description="集合分类不存在。")
    return name.strip(), description, visibility, category_id


def create(session, user_id, data):
    if set(data) != {"name", "description", "categoryId", "visibility", "confirm"}:
        abort(400, description="集合字段不完整。")
    name, description, visibility, category_id = _fields(session, data)
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    pool_id = session.execute(sa.insert(Pool.__table__).values(
        category_id=category_id, version=1, creation_time=stamp, description=description
    ).returning(Pool.pool_id)).scalar_one()
    session.execute(sa.insert(PoolName.__table__).values(
        pool_id=pool_id, name="gallery-" + uuid.uuid4().hex, ord=0))
    row = Collection(pool_id=pool_id, owner_id=user_id, name=name, visibility=visibility)
    session.add(row)
    session.flush()
    return serialize(session, row, user_id)


def list_collections(session, scope, user_id, after, limit):
    if scope not in ("public", "mine"):
        abort(400, description="集合范围无效。")
    if scope == "mine" and user_id is None:
        abort(401, description="请先登录。")
    query = sa.select(Collection).where(Collection.pool_id > after)
    query = query.where(Collection.owner_id == user_id) if scope == "mine" else query.where(
        Collection.visibility == "public")
    rows = list(session.scalars(query.order_by(Collection.pool_id).limit(limit + 1)))
    page = rows[:limit]
    return {"items": [serialize(session, row, user_id if scope == "mine" else None) for row in page],
            "next": page[-1].pool_id if len(rows) > limit else None}


def update(session, user_id, collection_id, data):
    if not isinstance(data, dict) or set(data) != {"name", "description", "categoryId", "visibility", "version", "confirm"}:
        abort(400, description="集合字段不完整。")
    name, description, visibility, category_id = _fields(session, data)
    row = require(session, collection_id, user_id, write=True)
    session.refresh(row, with_for_update=True)
    if type(data["version"]) is not int or data["version"] != row.version:
        abort(409, description="集合已被修改，请重新加载。")
    row.name, row.visibility, row.version = name, visibility, row.version + 1
    session.execute(sa.update(Pool.__table__).where(Pool.pool_id == row.pool_id).values(
        description=description, category_id=category_id, last_edit_time=datetime.now(timezone.utc).replace(tzinfo=None)))
    session.flush()
    return serialize(session, row, user_id)


def delete(session, user_id, collection_id, data):
    if not isinstance(data, dict) or set(data) != {"version", "confirm"} or data["confirm"] is not True:
        abort(400, description="请确认删除集合。")
    row = require(session, collection_id, user_id, write=True)
    session.refresh(row, with_for_update=True)
    if type(data["version"]) is not int or data["version"] != row.version:
        abort(409, description="集合已被修改，请重新加载。")
    session.delete(row)
    session.flush()
    session.execute(sa.delete(PoolPost.__table__).where(PoolPost.pool_id == collection_id))
    session.execute(sa.delete(PoolName.__table__).where(PoolName.pool_id == collection_id))
    session.execute(sa.delete(Pool.__table__).where(Pool.pool_id == collection_id))
    return {"deleted": True}


def members(session, collection_id, user_id, after, limit, scope=None):
    row, viewer_id = view(session, collection_id, user_id, scope)
    visible = _visible_members(session, row, viewer_id).subquery()
    order = (visible.c.order, visible.c.post_id)
    query = sa.select(visible.c.post_id,
        (sa.func.row_number().over(order_by=order) - 1).label("position"),
        sa.func.lag(visible.c.post_id).over(order_by=order).label("previous_id"),
        sa.func.lead(visible.c.post_id).over(order_by=order).label("next_id")).subquery()
    if after is not None:
        anchor = session.scalar(sa.select(query.c.position).where(query.c.post_id == after))
        if anchor is None:
            abort(400, description="集合分页游标无效。")
        query = sa.select(query).where(query.c.position > anchor).subquery()
    rows = session.execute(sa.select(Media, query.c.position, query.c.previous_id, query.c.next_id)
                           .join(query, query.c.post_id == Media.post_id)
                           .order_by(query.c.position).limit(limit + 1)).all()
    page = rows[:limit]
    items = []
    for item, position, previous_id, next_id in page:
        items.append({"position": position, "previousId": previous_id, "nextId": next_id,
                      "media": media.serialize(item, can_edit=row.owner_id == viewer_id)})
    return {"items": items, "next": page[-1][0].post_id if len(rows) > limit else None}


def _lock_version(session, row, version):
    session.refresh(row, with_for_update=True)
    if type(version) is not int or row.version != version:
        abort(409, description="集合已被修改，请重新加载。")


def add_media(session, user_id, collection_id, data):
    if (not isinstance(data, dict) or set(data) != {"mediaId", "afterMediaId", "version", "confirm"} or
            data["confirm"] is not True or type(data["mediaId"]) is not int or data["mediaId"] <= 0):
        abort(400, description="请确认加入图片与插入位置。")
    row = require(session, collection_id, user_id, write=True)
    _lock_version(session, row, data["version"])
    candidate = media.authorized_media(session, data["mediaId"], user_id, write=True)
    if candidate.status != "ready":
        abort(409, description="图片尚未就绪，无法加入集合。")
    ids = list(session.scalars(sa.select(PoolPost.post_id).where(
        PoolPost.pool_id == collection_id).order_by(PoolPost.order)))
    if data["mediaId"] in ids:
        abort(409, description="图片已在集合中。")
    after = data["afterMediaId"]
    if after is not None and (type(after) is not int or after not in ids):
        abort(400, description="插入位置不在集合中。")
    ids.insert(ids.index(after) + 1 if after is not None else 0, data["mediaId"])
    _replace_order(session, collection_id, ids)
    row.version += 1
    session.flush()
    return serialize(session, row, user_id)


def remove_media(session, user_id, collection_id, media_id, data):
    if not isinstance(data, dict) or set(data) != {"version", "confirm"} or data["confirm"] is not True:
        abort(400, description="请确认移出图片。")
    row = require(session, collection_id, user_id, write=True)
    _lock_version(session, row, data["version"])
    ids = list(session.scalars(sa.select(PoolPost.post_id).where(
        PoolPost.pool_id == collection_id).order_by(PoolPost.order)))
    if media_id not in ids:
        abort(404, description="图片不在集合中。")
    ids.remove(media_id)
    _replace_order(session, collection_id, ids)
    row.version += 1
    session.flush()
    return serialize(session, row, user_id)


def reorder(session, user_id, collection_id, data):
    if (not isinstance(data, dict) or set(data) != {"version", "mediaIds", "confirm"} or
            data["confirm"] is not True or not isinstance(data["mediaIds"], list) or
            any(type(value) is not int for value in data["mediaIds"])):
        abort(400, description="请确认完整的集合顺序。")
    row = require(session, collection_id, user_id, write=True)
    _lock_version(session, row, data["version"])
    old = list(session.scalars(sa.select(PoolPost.post_id).where(PoolPost.pool_id == collection_id)))
    if len(old) != len(data["mediaIds"]) or set(old) != set(data["mediaIds"]):
        abort(409, description="集合成员已改变，请重新加载。")
    _replace_order(session, collection_id, data["mediaIds"])
    row.version += 1
    session.flush()
    return serialize(session, row, user_id)


def _replace_order(session, collection_id, ids):
    session.execute(sa.delete(PoolPost.__table__).where(PoolPost.pool_id == collection_id))
    if ids:
        session.execute(sa.insert(PoolPost.__table__), [
            {"pool_id": collection_id, "post_id": media_id, "ord": order}
            for order, media_id in enumerate(ids)])
