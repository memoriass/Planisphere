"""Private-safe exact and advisory perceptual duplicate candidates."""
import sqlalchemy as sa
from flask import abort

from szurubooru.model import Post
import app.media.media as media
import app.search.search as search
from database.models import Album, Media


def _candidate_ids(session, source, owner_id, kind, after, limit):
    own = sa.select(Media.post_id).join(Album).where(
        Album.owner_id == owner_id, Media.status == "ready")
    public, _ = search.public_query()
    public = public.with_only_columns(Media.post_id)
    if kind == "exact":
        size = session.scalar(sa.select(Post.file_size).where(Post.post_id == source.post_id))
        own = own.join(Post, Post.post_id == Media.post_id).where(
            Media.sha256 == source.sha256, Post.file_size == size)
        public = public.join(Post, Post.post_id == Media.post_id).where(
            Media.sha256 == source.sha256, Post.file_size == size)
    else:
        own = own.where(Media.fingerprint_version == 1)
        public = public.where(Media.fingerprint_version == 1)
    candidate = sa.union(own, public).subquery()
    return list(session.scalars(sa.select(candidate.c.post_id).where(
        candidate.c.post_id > after, candidate.c.post_id != source.post_id
    ).order_by(candidate.c.post_id).limit(limit + 1)))


def _distance(a, b):
    return (int(a, 16) ^ int(b, 16)).bit_count()


def candidates(session, owner_id, media_id, kind, after=0, limit=20):
    source = media.authorized_media(session, media_id, owner_id, write=True)
    if kind not in ("exact", "similar"):
        abort(400, description="重复候选类型无效。")
    if source.status != "ready":
        abort(409, description="图片尚未就绪。")
    if (kind == "exact" and not source.sha256) or (kind == "similar" and source.fingerprint_version != 1):
        return {"items": [], "next": None, "analysisAvailable": False}
    # Similarity is advisory. A bounded scan keeps the endpoint responsive and
    # its cursor lets the owner inspect later candidates without a global sort.
    scan_size = max(limit + 1, 500 if kind == "similar" else limit + 1)
    ids = _candidate_ids(session, source, owner_id, kind, after, scan_size)
    page = ids[:scan_size]
    visible = media.visible_candidates(session, page, owner_id)
    items = []
    for candidate_id in page:
        item = visible.get(candidate_id)
        if item is None:
            continue
        if kind == "exact":
            score = 1.0
        else:
            if not all((source.fingerprint_white, source.fingerprint_dark,
                        item.fingerprint_white, item.fingerprint_dark)):
                continue
            distance = min(_distance(source.fingerprint_white, item.fingerprint_white),
                           _distance(source.fingerprint_dark, item.fingerprint_dark))
            if source.has_alpha and item.has_alpha:
                if not source.fingerprint_alpha or not item.fingerprint_alpha:
                    continue
                distance = max(distance, _distance(source.fingerprint_alpha, item.fingerprint_alpha))
            if distance > 8:
                continue
            score = round(1 - distance / 64, 4)
        items.append({"media": media.serialize(item, can_edit=item.album.owner_id == owner_id),
                      "score": score, "algorithmVersion": 1})
        if len(items) == limit:
            break
    next_id = page[-1] if len(ids) > scan_size else None
    if len(items) == limit and page and items[-1]["media"]["id"] != page[-1]:
        next_id = items[-1]["media"]["id"]
    return {"items": items, "next": next_id, "analysisAvailable": True}
