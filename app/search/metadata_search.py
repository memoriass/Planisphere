"""Shared, ACL-neutral artwork metadata predicates for Gallery search surfaces."""
import re

import sqlalchemy as sa
from flask import abort

from database.models import ArtworkMetadata, Media


FIELDS = ("title", "creator", "source", "pixivId", "hasAlpha")
PIXIV_URL = re.compile(r"https://(?:www\.)?pixiv\.net/(?:en/)?artworks/([1-9][0-9]{0,18})/?", re.I)
FILENAME_ARTWORK = r"^[0-9]+-[0-9]+ - (.+?) - (.+?)\[pid=([0-9]+)\]$"


def pixiv_id(value):
    match = PIXIV_URL.fullmatch(value)
    number = match[1] if match else value
    if not number.isascii() or not number.isdigit() or not 0 < int(number) < 2**63:
        abort(400, description="Pixiv ID 须为正整数或完整作品链接。")
    return str(int(number))


def parse_filters(args):
    result = {}
    for field in FIELDS:
        values = args.getlist(field)
        if len(values) > 1:
            abort(400, description="作品资料筛选字段不能重复。")
        if values:
            value = values[0].strip()
            if len(value) > 200:
                abort(400, description="作品资料筛选条件过长。")
            if value:
                if field == "hasAlpha" and value not in ("true", "false"):
                    abort(400, description="透明属性筛选须为 true 或 false。")
                result[field] = pixiv_id(value) if field == "pixivId" else value
    return result


def condition(field, value, prefer_candidates=False):
    if field == "hasAlpha":
        return Media.has_alpha.is_(value == "true")
    if field == "title":
        match = ArtworkMetadata.title.icontains(value, autoescape=True)
    elif field == "creator":
        match = ArtworkMetadata.creator_name.icontains(value, autoescape=True)
    elif field == "source":
        match = sa.or_(ArtworkMetadata.source_provider.icontains(value, autoescape=True),
                       ArtworkMetadata.source_id.icontains(value, autoescape=True),
                       ArtworkMetadata.source_url.icontains(value, autoescape=True))
    elif field in ("pixiv", "pixivId"):
        match = sa.and_(ArtworkMetadata.source_provider == "pixiv",
                        ArtworkMetadata.source_id == pixiv_id(value))
    else:
        raise ValueError(field)
    use_candidates = field in ("pixiv", "pixivId") or (field == "source" and
        re.search(r"(?:artworks/)?[0-9]+$", value, re.I) is not None) or (
        prefer_candidates and field in ("title", "creator"))
    fallback = sa.orm.aliased(Media) if use_candidates else Media
    saved = sa.select(ArtworkMetadata.post_id).where(
        ArtworkMetadata.post_id == fallback.post_id).exists()
    stem = sa.func.regexp_replace(fallback.filename, r"\.[^.]+$", "")
    author, title, source_id = (
        sa.func.btrim(sa.func.regexp_replace(stem, FILENAME_ARTWORK, r"\1", "i")),
        sa.func.btrim(sa.func.regexp_replace(stem, FILENAME_ARTWORK, r"\2", "i")),
        sa.func.regexp_replace(stem, FILENAME_ARTWORK, r"\3", "i"))
    valid_filename = sa.and_(sa.func.regexp_match(stem, FILENAME_ARTWORK, "i").is_not(None),
                             author != "", title != "", sa.func.strpos(title, " - ") == 0)
    if field == "title":
        filename_match = title.icontains(value, autoescape=True)
        filename_prefilter = fallback.filename.icontains(value, autoescape=True)
    elif field == "creator":
        filename_match = author.icontains(value, autoescape=True)
        filename_prefilter = fallback.filename.icontains(value, autoescape=True)
    elif field == "source":
        filename_match = sa.or_(sa.literal("pixiv").icontains(value, autoescape=True),
            source_id.icontains(value, autoescape=True),
            (sa.literal("https://www.pixiv.net/artworks/") + source_id).icontains(value, autoescape=True))
        suffix = re.search(r"(?:artworks/)?([0-9]+)$", value, re.I)
        filename_prefilter = fallback.filename.contains(suffix[1], autoescape=True) if suffix else sa.true()
    else:
        normalized = pixiv_id(value)
        filename_match = sa.func.ltrim(source_id, "0") == normalized
        filename_prefilter = fallback.filename.contains(normalized, autoescape=True)
    fallback_condition = sa.and_(~saved, filename_prefilter, valid_filename, filename_match)
    if not use_candidates:
        saved_match = sa.select(ArtworkMetadata.post_id).where(
            ArtworkMetadata.post_id == Media.post_id, match).exists()
        return sa.or_(saved_match, fallback_condition)
    saved_matches = sa.select(ArtworkMetadata.post_id).where(match)
    fallback_matches = sa.select(fallback.post_id).where(fallback_condition)
    matches = sa.union_all(saved_matches, fallback_matches).cte().prefix_with(
        "MATERIALIZED", dialect="postgresql")
    return Media.post_id.in_(sa.select(matches.c.post_id))


def conditions(filters, prefer_candidates=False):
    return [condition(field, value, prefer_candidates) for field, value in filters.items()]
