from itertools import groupby
import sqlalchemy as sa
from flask import abort

from database.models import Album, AlbumCover, Media, UserUploadPreferences
import app.albums.covers as covers
import app.settings.upload_settings as upload_settings


def path_to(session, album_id):
    # One recursive query, not a query per ancestor. The write path prevents cycles.
    rows = session.execute(sa.text("""
        WITH RECURSIVE ancestors AS (
          SELECT id, parent_id, owner_id, name, visibility, version, 0 AS depth
          FROM gallery_album WHERE id = :id
          UNION ALL
          SELECT a.id, a.parent_id, a.owner_id, a.name, a.visibility, a.version,
                 p.depth + 1
          FROM gallery_album a JOIN ancestors p ON a.id = p.parent_id
        ) SELECT * FROM ancestors ORDER BY depth DESC
    """), {"id": album_id}).mappings().all()
    if not rows:
        abort(404, description="找不到相册，或你没有访问权限。")
    return [dict(row) for row in rows]


def require_album(session, album_id, user_id, *, write=False):
    path = path_to(session, album_id)
    own = path[-1]["owner_id"] == user_id
    if (write and not own) or (not own and any(a["visibility"] != "public" for a in path)):
        abort(404, description="找不到相册，或你没有访问权限。")
    return path


def serialize(album, children=0, photos=0, cover_id=None):
    return {"id": album.id, "parentId": album.parent_id, "name": album.name,
            "visibility": album.visibility, "version": album.version,
            "createdAt": album.created_at.isoformat(),
            "childCount": children, "photoCount": photos,
            "cover": f"/api/gallery/media/{cover_id}/thumb" if cover_id else None}


def list_children(session, parent_id, user_id, scope, after, limit):
    if scope not in ("public", "mine"):
        abort(400, description="相册范围无效。")
    if scope == "mine" and not user_id:
        abort(401, description="请先登录。")
    viewer_id = user_id if scope == "mine" else None
    path = require_album(session, parent_id, viewer_id) if parent_id else []
    own = bool(scope == "mine" and (not path or path[-1]["owner_id"] == user_id))
    if scope == "mine" and parent_id and not own:
        abort(404, description="找不到相册，或你没有访问权限。")
    query = sa.select(Album).where(Album.parent_id == parent_id, Album.id > after)
    if parent_id:
        if not own:
            query = query.where(Album.visibility == "public")
    elif scope == "mine":
        query = query.where(Album.owner_id == user_id)
    else:
        query = query.where(Album.visibility == "public")
    rows = list(session.scalars(query.order_by(Album.id).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    ids = [a.id for a in rows]
    child_query = sa.select(Album.parent_id, sa.func.count()).where(Album.parent_id.in_(ids))
    # A public card cannot disclose the number of private children.
    if not own:
        child_query = child_query.where(Album.visibility == "public")
    children = dict(session.execute(child_query.group_by(Album.parent_id)).all())
    photos = dict(session.execute(sa.select(Media.album_id, sa.func.count())
                  .where(Media.album_id.in_(ids), Media.status != "trashed")
                  .group_by(Media.album_id)).all())
    # One bounded query with indexed lookups; never traverse descendants for covers.
    cover = sa.select(Media.post_id).where(Media.album_id == Album.id, Media.status == "ready") \
              .order_by(Media.post_id.desc()).limit(1).correlate(Album).scalar_subquery()
    cached_cover = AlbumCover.owner_media_id if scope == "mine" else AlbumCover.public_media_id
    cover_ids = dict(session.execute(sa.select(Album.id, sa.func.coalesce(cached_cover, cover))
                     .outerjoin(AlbumCover, AlbumCover.album_id == Album.id).where(Album.id.in_(ids))).all())
    return {"items": [serialize(a, children.get(a.id, 0), photos.get(a.id, 0), cover_ids.get(a.id)) for a in rows],
            "next": rows[-1].id if more else None, "path": path,
            "canEdit": bool(path and own),
            "effectivePublic": bool(path and all(a["visibility"] == "public" for a in path))}


def lock_owner(session, user_id):
    # Serialize structural changes so concurrent A->B and B->A cannot form a cycle.
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78124, :id)"), {"id": user_id})


def sync_descendant_visibility(session, album_id, user_id, visibility):
    descendants = session.execute(sa.text("""
        WITH RECURSIVE branch AS (
          SELECT id, 1 AS depth FROM gallery_album
          WHERE parent_id = :album_id AND owner_id = :user_id
          UNION ALL
          SELECT child.id, branch.depth + 1 FROM gallery_album child
          JOIN branch ON child.parent_id = branch.id WHERE child.owner_id = :user_id
        ) SELECT id, depth FROM branch ORDER BY depth DESC, id
    """), {"album_id": album_id, "user_id": user_id}).all()
    if not descendants:
        return
    session.execute(sa.update(Album).where(Album.id.in_([row.id for row in descendants]), Album.visibility != visibility)
                    .values(visibility=visibility, version=Album.version + 1))
    session.flush()
    for _, group in groupby(descendants, key=lambda row: row.depth):
        covers.refresh_many(session, [row.id for row in group])


def save_album(session, user_id, data, album_id=None):
    lock_owner(session, user_id)
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 120 or "/" in name or "\\" in name:
        abort(400, description="相册名称须为 1–120 个字符，且不能包含斜线。")
    apply_visibility = data.get("applyVisibilityToDescendants", False)
    if type(apply_visibility) is not bool or (not album_id and "applyVisibilityToDescendants" in data):
        abort(400, description="应用子相册可见性的操作无效。")
    preference = session.get(UserUploadPreferences, user_id) if not album_id else None
    default_visibility = (preference.default_visibility if preference and preference.default_visibility else
                          upload_settings.get(session).default_visibility)
    parent = data.get("parentId")
    if parent is not None and (type(parent) is not int or parent <= 0):
        abort(400, description="上级相册无效。")
    target_path = None
    if parent:
        target_path = require_album(session, parent, user_id, write=True)
        if album_id and album_id in [a["id"] for a in target_path]:
            abort(409, description="不能把相册移入自己或自己的子相册。")
    if album_id:
        require_album(session, album_id, user_id, write=True)
        album = session.get(Album, album_id)
        if data.get("version") != album.version:
            abort(409, description="相册已被修改，请重新加载后再试。")
        previous_visibility = album.visibility
        visibility = data.get("visibility", previous_visibility)
        album.version += 1
    else:
        previous_visibility = None
        visibility = data.get("visibility", target_path[-1]["visibility"] if target_path else default_visibility)
        album = Album(owner_id=user_id)
        session.add(album)
    if visibility not in ("private", "public"):
        abort(400, description="相册可见性设置无效。")
    old_parent = album.parent_id
    album.name, album.parent_id, album.visibility = name, parent, visibility
    session.flush()
    if album_id and (visibility != previous_visibility or apply_visibility):
        sync_descendant_visibility(session, album.id, user_id, visibility)
    covers.refresh_ancestors(session, album.id)
    if old_parent is not None and old_parent != parent:
        covers.refresh_ancestors(session, old_parent)
    return serialize(album)
