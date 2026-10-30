"""Public material search and bounded homepage sampling, sharing ancestor ACL."""
from datetime import date, datetime, time, timedelta, timezone
import random
import re
import shlex

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import array
from flask import abort
from werkzeug.exceptions import NotFound

from szurubooru.model import User
from szurubooru.model.post import PostTag
from szurubooru.model.tag import Tag, TagName
from szurubooru.model.tag_category import TagCategory
from database.models import Album, Media, PublishedTag, Style, TagRedirect
from app.media.media import serialize
import app.search.metadata_search as metadata_search
import app.tags.styles as styles


def media_query(paths, user_id=None):
    query = sa.select(Media, Album.name, paths.c.path, User.name).join(paths, Media.album_id == paths.c.id) \
        .join(Album, Album.id == Media.album_id).join(User, User.user_id == Album.owner_id) \
        .where(Media.status == "ready")
    return query.where(Album.owner_id == user_id) if user_id is not None else query


def public_query():
    paths = sa.select(Album.id, sa.cast(Album.name, sa.Text).label("path"),
                      array([Album.id]).label("ids")).where(
        Album.parent_id.is_(None), Album.visibility == "public").cte(recursive=True)
    paths = paths.union_all(sa.select(Album.id, paths.c.path + " / " + Album.name,
                                     paths.c.ids + array([Album.id]))
        .join(paths, Album.parent_id == paths.c.id).where(Album.visibility == "public"))
    return media_query(paths), paths


def owner_query(user_id):
    paths = sa.select(Album.id, sa.cast(Album.name, sa.Text).label("path"),
                      array([Album.id]).label("ids")).where(
        Album.parent_id.is_(None), Album.owner_id == user_id).cte(recursive=True)
    paths = paths.union_all(sa.select(Album.id, paths.c.path + " / " + Album.name,
                                     paths.c.ids + array([Album.id]))
        .join(paths, Album.parent_id == paths.c.id).where(Album.owner_id == user_id))
    return media_query(paths, user_id), paths


def scoped_query(session, scope, user_id, album_id):
    """Walk ancestors for authorization, then only the requested descendant tree."""
    ancestor = sa.select(Album.id, Album.parent_id, sa.cast(Album.name, sa.Text).label("path"),
                         array([Album.id]).label("ids")).where(
        Album.id == album_id, Album.visibility == "public" if scope == "public" else Album.owner_id == user_id
    ).cte(recursive=True)
    parent = sa.orm.aliased(Album)
    ancestor = ancestor.union_all(sa.select(parent.id, parent.parent_id,
        sa.cast(parent.name + " / " + ancestor.c.path, sa.Text),
        array([parent.id]) + ancestor.c.ids).join(ancestor, parent.id == ancestor.c.parent_id).where(
            parent.visibility == "public" if scope == "public" else parent.owner_id == user_id))
    root = session.execute(sa.select(ancestor.c.path, ancestor.c.ids)
                           .where(ancestor.c.parent_id.is_(None))).first()
    if not root:
        abort(404, description="相册不存在，或你没有访问权限。")
    paths = sa.select(Album.id, sa.cast(root.path, sa.Text).label("path"),
                      array(root.ids).label("ids")).where(Album.id == album_id).cte(recursive=True)
    paths = paths.union_all(sa.select(Album.id, paths.c.path + " / " + Album.name,
                                     paths.c.ids + array([Album.id]))
        .join(paths, Album.parent_id == paths.c.id).where(
            Album.visibility == "public" if scope == "public" else Album.owner_id == user_id))
    query = media_query(paths, user_id if scope == "mine" else None)
    if session.scalar(sa.select(Album.id).where(Album.parent_id == album_id).limit(1)) is None:
        query = query.where(Media.album_id == album_id)
    return query, paths


def search_terms(text, paths, prefer_candidates=False, scoped_album=None):
    try:
        terms = shlex.split(text)
    except ValueError:
        abort(400, description="搜索词的引号尚未闭合，请用双引号包住完整词组。")
    if len(terms) > 20:
        abort(400, description="一次最多使用 20 个搜索条件。")
    conditions = []
    for term in terms:
        exclude = term.startswith("-") and len(term) > 1
        term = term[1:] if exclude else term
        if term.startswith("#"):
            term = "tag:" + term[1:]
        field, _, value = term.partition(":") if ":" in term else ("", "", term)
        if not value:
            abort(400, description="搜索条件缺少内容。")
        fuzzy_tag = sa.select(PostTag.post_id).join(TagName, TagName.tag_id == PostTag.tag_id).where(
            PostTag.post_id == Media.post_id, TagName.name.icontains(value, autoescape=True)).exists()
        if field in (*metadata_search.FIELDS, "pixiv"):
            condition = metadata_search.condition(field, value, prefer_candidates)
        elif field == "has" and value == "alpha":
            condition = Media.has_alpha.is_(False if exclude else True)
            exclude = False
        elif field in ("", "name", "path", "tag", "user", "album", "tagCategory"):
            fields = {"name": Media.filename.icontains(value, autoescape=True),
                      "path": paths.c.path.icontains(value, autoescape=True),
                      "user": User.name.icontains(value, autoescape=True)}
            if field == "album":
                if not value.isascii() or not value.isdigit() or not 0 < int(value) < 2**31:
                    abort(400, description="album: 后请输入相册编号；按相册名称搜索请使用 path:。")
                if not exclude and int(value) == scoped_album:
                    continue
                condition = int(value) == sa.any_(paths.c.ids)
            elif field == "tagCategory":
                if not value.isascii() or not value.isdigit() or not 0 < int(value) < 2**31:
                    abort(400, description="tagCategory: 后请输入正式标签类别编号。")
                condition = sa.select(PostTag.post_id).join(Tag, Tag.tag_id == PostTag.tag_id).where(
                    PostTag.post_id == Media.post_id, Tag.category_id == int(value)).exists()
            elif field == "tag":
                normalized = re.sub(r"\s+", "_", value.strip().casefold())
                condition = sa.select(PostTag.post_id).join(TagName, TagName.tag_id == PostTag.tag_id).where(
                    PostTag.post_id == Media.post_id,
                    sa.func.lower(TagName.name) == normalized).exists()
            else:
                condition = fields[field] if field else sa.or_(*fields.values(), fuzzy_tag)
        elif field in ("width", "height"):
            match = re.fullmatch(r"(>=|<=|>|<|=)?([0-9]{1,6})", value)
            if not match or int(match[2]) < 1:
                abort(400, description="尺寸条件格式如 width:>=1920 或 height:1080。")
            column, size = getattr(Media, field), int(match[2])
            condition = {">=": column >= size, "<=": column <= size, ">": column > size,
                         "<": column < size, "=": column == size}[match[1] or "="]
        elif field in ("after", "before"):
            try:
                day = date.fromisoformat(value)
                if field == "before":
                    day += timedelta(days=1)
                boundary = datetime.combine(day, time.min, timezone.utc)
            except (ValueError, OverflowError):
                abort(400, description="日期请使用 YYYY-MM-DD 格式。")
            condition = Media.created_at >= boundary if field == "after" else Media.created_at < boundary
        else:
            abort(400, description=f"不支持的搜索字段：{field}。可用字段为 name、path、tag、tagCategory、title、creator、source、pixiv、has:alpha、user、album、width、height、after、before。")
        conditions.append(sa.not_(condition) if exclude else condition)
    return conditions


def parse_tag_ids(raw):
    if not raw:
        return []
    parts = raw.split(",")
    if len(parts) > 20 or any(not part.isascii() or not part.isdigit() or
                              not 0 < int(part) < 2**31 for part in parts):
        abort(400, description="标签 ID 列表无效。")
    return sorted(set(map(int, parts)))


def tag_id_conditions(included, excluded):
    conditions = []
    for tag_id in included:
        conditions.append(sa.select(PostTag.post_id).where(
            PostTag.post_id == Media.post_id, PostTag.tag_id == tag_id).exists())
    for tag_id in excluded:
        conditions.append(~sa.select(PostTag.post_id).where(
            PostTag.post_id == Media.post_id, PostTag.tag_id == tag_id).exists())
    return conditions


def canonical_tag_ids(session, ids):
    if not ids:
        return []
    redirects = dict(session.execute(sa.select(TagRedirect.old_id, TagRedirect.target_id)
                                     .where(TagRedirect.old_id.in_(ids))).all())
    return sorted({redirects.get(tag_id, tag_id) for tag_id in ids})


def serialize_results(session, rows):
    ids = [row[0].post_id for row in rows]
    tags = {}
    if ids:
        for post_id, name in session.execute(sa.select(PostTag.post_id, TagName.name)
                .join(TagName, TagName.tag_id == PostTag.tag_id)
                .where(PostTag.post_id.in_(ids), TagName.order == 0).order_by(TagName.name)):
            tags.setdefault(post_id, []).append(name)
    return [dict(serialize(item), albumName=name, albumPath=path, ownerName=owner,
                 mime=item.mime, tags=tags.get(item.post_id, [])) for item, name, path, owner in rows]


def context_query(session, scope, user_id, album_id=None, text="", style_ids=(),
                  included=(), excluded=(), metadata=None, prefer_candidates=False):
    if scope not in ("public", "mine"):
        abort(400, description="搜索范围无效。")
    if scope == "mine" and user_id is None:
        abort(401, description="请先登录。")
    selected_album = album_id
    if selected_album is None and text:
        try:
            terms = shlex.split(text)
        except ValueError:
            terms = ()  # search_terms reports the malformed phrase below.
        for term in terms:
            if term.startswith("album:") and term[6:].isascii() and term[6:].isdigit():
                candidate = int(term[6:])
                if 0 < candidate < 2**31:
                    selected_album = candidate
                    break
    if selected_album is not None:
        try:
            query, paths = scoped_query(session, scope, user_id, selected_album)
        except NotFound:
            if album_id is not None:
                raise
            query, paths = owner_query(user_id) if scope == "mine" else public_query()
            query = query.where(sa.false())
    else:
        query, paths = owner_query(user_id) if scope == "mine" else public_query()
    optimized_album = selected_album if album_id is None else None
    query = query.where(*search_terms(text.strip(), paths, prefer_candidates, optimized_album),
                        *tag_id_conditions(canonical_tag_ids(session, included),
                                           canonical_tag_ids(session, excluded)),
                        *metadata_search.conditions(metadata or {}, prefer_candidates))
    if style_ids:
        query = query.where(styles.media_condition(style_ids))
    return query


def explore(session, before, limit, text="", orientation="", file_format="", order="newest",
            scope="public", user_id=None, album_id=None, style_ids=(), included=(), excluded=(),
            metadata=None):
    text = text.strip()
    if (len(text) > 200 or orientation not in ("", "landscape", "portrait", "square") or
            file_format not in ("", "jpeg", "png", "webp", "gif") or
            order not in ("newest", "oldest") or scope not in ("public", "mine")):
        abort(400, description="搜索条件无效。")
    query = context_query(session, scope, user_id, album_id, text, style_ids, included, excluded, metadata)
    if orientation == "landscape":
        query = query.where(Media.width > Media.height)
    elif orientation == "portrait":
        query = query.where(Media.width < Media.height)
    elif orientation == "square":
        query = query.where(Media.width == Media.height)
    if file_format:
        query = query.where(Media.mime == "image/" + file_format)
    if before:
        query = query.where(Media.post_id > before if order == "oldest" else Media.post_id < before)
    # These are scalar relationships already needed by serialization; keep loader options
    # here, not in context_query, which is also reduced to columns by tag/facet queries.
    query = query.options(sa.orm.contains_eager(Media.album).contains_eager(Album.owner),
                          sa.orm.joinedload(Media.artwork))
    rows = list(session.execute(query.order_by(Media.post_id.asc() if order == "oldest"
                                               else Media.post_id.desc()).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": serialize_results(session, rows), "next": rows[-1][0].post_id if more else None}


def visible_posts(session, scope, user_id, album_id=None, context_q="", style_ids=(),
                  included=(), excluded=(), metadata=None):
    if len(context_q) > 200:
        abort(400, description="搜索条件过长。")
    query = context_query(session, scope, user_id, album_id, context_q, style_ids, included, excluded,
                          metadata, prefer_candidates=True)
    return query.with_only_columns(Media.post_id, maintain_column_froms=True).subquery()


def suggest_tags(session, query, scope, user_id, limit, album_id=None, context_q="", style_ids=(),
                 included=(), excluded=(), metadata=None):
    if not isinstance(query, str) or len(query) > 80 or not 1 <= limit <= 50:
        abort(400, description="标签补全参数无效。")
    visible = visible_posts(session, scope, user_id, album_id, context_q, style_ids, included, excluded, metadata)
    prefix = query.strip().casefold()
    normalized_prefix = re.sub(r"\s+", "_", prefix)
    word_prefixes = ["_" + normalized_prefix, " " + prefix,
                     "(" + normalized_prefix, "/" + normalized_prefix]
    name_match = sa.or_(TagName.name.istartswith(prefix, autoescape=True),
                        TagName.name.istartswith(normalized_prefix, autoescape=True),
                        *(TagName.name.icontains(part, autoescape=True) for part in word_prefixes))
    matches = list(session.execute(sa.select(PostTag.tag_id,
        sa.func.count(sa.distinct(PostTag.post_id))).join(visible, visible.c.post_id == PostTag.post_id)
        .join(TagName, TagName.tag_id == PostTag.tag_id).where(name_match)
        .group_by(PostTag.tag_id).order_by(PostTag.tag_id).limit(limit))) if prefix else []
    published = list(session.scalars(sa.select(PublishedTag.tag_id)
        .join(TagName, TagName.tag_id == PublishedTag.tag_id).where(name_match)
        .distinct().order_by(PublishedTag.tag_id).limit(limit))) if prefix else []
    if not matches and not published:
        return {"items": [], "next": None}
    counts = dict(matches)
    for tag_id in published:
        counts.setdefault(tag_id, 0)
    counts = {tag_id: counts[tag_id] for tag_id in sorted(counts)[:limit]}
    rows = session.execute(sa.select(Tag.tag_id, TagName.name, TagName.order,
        TagCategory.tag_category_id, TagCategory.name).join(TagName, TagName.tag_id == Tag.tag_id)
        .join(TagCategory, TagCategory.tag_category_id == Tag.category_id)
        .where(Tag.tag_id.in_(counts)).order_by(Tag.tag_id, TagName.order)).all()
    grouped = {}
    for tag_id, name, order, category_id, category_name in rows:
        item = grouped.setdefault(tag_id, {"tagId": tag_id, "name": name,
            "aliases": [], "categoryId": category_id, "categoryName": category_name,
            "usageCount": counts[tag_id]})
        if order == 0:
            item["name"] = name
        else:
            item["aliases"].append(name)
    return {"items": list(grouped.values()), "next": None}


def tag_categories(session, scope, user_id, album_id=None, context_q="", style_ids=(),
                   included=(), excluded=(), metadata=None):
    visible = visible_posts(session, scope, user_id, album_id, context_q, style_ids, included, excluded, metadata)
    rows = session.execute(sa.select(TagCategory.tag_category_id, TagCategory.name,
        sa.func.count(sa.distinct(PostTag.post_id))).join(
        Tag, Tag.category_id == TagCategory.tag_category_id).join(
        PostTag, PostTag.tag_id == Tag.tag_id).join(visible, visible.c.post_id == PostTag.post_id)
        .group_by(TagCategory.tag_category_id, TagCategory.name)
        .order_by(TagCategory.tag_category_id))
    return {"items": [{"id": category_id, "name": name, "usageCount": count}
                      for category_id, name, count in rows]}


def style_catalog(session, scope, user_id, album_id=None, text="", style_ids=(),
                  included=(), excluded=(), metadata=None):
    visible = visible_posts(session, scope, user_id, album_id, text, (), included, excluded, metadata)
    items = []
    for style in session.scalars(sa.select(Style).where(Style.enabled.is_(True))
                                 .order_by(Style.order, Style.id)):
        tag_ids = styles.mapped_ids(session, style.id)
        if not tag_ids:
            continue
        count = session.scalar(sa.select(sa.func.count(sa.distinct(PostTag.post_id)))
            .join(visible, visible.c.post_id == PostTag.post_id)
            .join(styles.StyleTag, styles.StyleTag.tag_id == PostTag.tag_id)
            .where(styles.StyleTag.style_id.in_([*style_ids, style.id]))) or 0
        items.append({"id": style.id, "name": style.name, "order": style.order,
                      "usageCount": count})
    return {"items": items, "selectedStyleIds": list(style_ids)}


def sample(session, limit, source_album_id=None, include_descendants=True):
    # Random id pivot plus a bounded window, avoiding ORDER BY random() over all media.
    # Not uniform sampling: sparse id ranges can favor nearby public items.
    low = session.scalar(sa.select(Media.post_id).order_by(Media.post_id).limit(1))
    high = session.scalar(sa.select(Media.post_id).order_by(Media.post_id.desc()).limit(1))
    if low is None:
        return {"items": [], "next": None}
    pivot = random.randint(low, high)
    query, paths = public_query()
    if source_album_id is not None:
        query = query.where(source_album_id == sa.any_(paths.c.ids) if include_descendants
                            else Media.album_id == source_album_id)
    budget = limit * 4
    rows = list(session.execute(query.where(Media.post_id >= pivot).order_by(Media.post_id).limit(budget)))
    if len(rows) < budget:
        rows += list(session.execute(query.where(Media.post_id < pivot).order_by(Media.post_id)
                                     .limit(budget - len(rows))))
    rows = random.sample(rows, min(limit, len(rows)))
    return {"items": serialize_results(session, rows), "next": None}
