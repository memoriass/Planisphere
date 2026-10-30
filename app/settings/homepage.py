"""Persisted homepage controls consumed by site and public sample APIs."""
from flask import abort

from app.albums.albums import require_album
from database.models import HomepageSettings

FIELDS = {"headline", "primaryLabel", "primaryAction", "secondaryLabel", "secondaryAction",
          "sourceAlbumId", "includeDescendants", "photoCount", "speedPixelsPerSecond", "autoplay"}


def get(session):
    return session.get(HomepageSettings, 1)


def values(item):
    return {"headline": item.headline, "primaryLabel": item.primary_label,
            "primaryAction": item.primary_action, "secondaryLabel": item.secondary_label,
            "secondaryAction": item.secondary_action, "sourceAlbumId": item.source_album_id,
            "includeDescendants": item.include_descendants, "photoCount": item.photo_count,
            "speedPixelsPerSecond": item.speed_pixels_per_second, "autoplay": item.autoplay}


def serialize(item):
    return {"version": item.version, "values": values(item),
            "fieldState": {field: {"source": "database", "effective": "immediate"} for field in FIELDS}}


def save(session, data):
    if set(data) != {"version", "values"} or not isinstance(data["values"], dict) or set(data["values"]) != FIELDS:
        abort(400, description="请提供完整的首页设置和当前版本。")
    item = session.get(HomepageSettings, 1, with_for_update=True, populate_existing=True)
    if type(data["version"]) is not int or data["version"] != item.version:
        abort(409, description="首页设置已被修改，请重新加载后再保存。")
    v = data["values"]
    for key, maximum in (("headline", 160), ("primaryLabel", 60), ("secondaryLabel", 60)):
        if not isinstance(v[key], str) or not 1 <= len(v[key].strip()) <= maximum:
            abort(400, description=f"{key} 的值无效。")
    if v["primaryAction"] not in ("upload", "explore", "public") or v["secondaryAction"] not in ("upload", "explore", "public"):
        abort(400, description="首页按钮目标无效。")
    for key in ("includeDescendants", "autoplay"):
        if type(v[key]) is not bool:
            abort(400, description=f"{key} 的值无效。")
    if type(v["photoCount"]) is not int or not 6 <= v["photoCount"] <= 48:
        abort(400, description="首页图片数量须为 6–48。")
    if type(v["speedPixelsPerSecond"]) is not int or not 10 <= v["speedPixelsPerSecond"] <= 200:
        abort(400, description="图片流动速度须为 10–200 CSS px/s。")
    source = v["sourceAlbumId"]
    if source is not None:
        if type(source) is not int or source <= 0:
            abort(400, description="图片来源相册无效，请选择公开相册。")
        require_album(session, source, None)
    item.headline = v["headline"].strip()
    item.primary_label, item.primary_action = v["primaryLabel"].strip(), v["primaryAction"]
    item.secondary_label, item.secondary_action = v["secondaryLabel"].strip(), v["secondaryAction"]
    item.source_album_id, item.include_descendants = source, v["includeDescendants"]
    item.photo_count, item.speed_pixels_per_second, item.autoplay = v["photoCount"], v["speedPixelsPerSecond"], v["autoplay"]
    item.version += 1
    session.flush()
    return serialize(item)
