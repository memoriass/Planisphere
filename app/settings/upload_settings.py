"""Validated settings consumed by upload, album creation, lists and variant jobs."""
from flask import abort
from PIL import features

from database.models import UploadSettings

FORMATS = ("JPEG", "PNG", "WEBP", "GIF") + (("AVIF",) if features.check("avif") else ())
FIELDS = {"enabled", "allowedFormats", "maxPixels", "thumbnailEdge", "previewEdge",
          "webpQuality", "defaultVisibility", "listPageSize", "maxBatchFiles", "maxBatchBytes"}


def get(session):
    return session.get(UploadSettings, 1)


def values(item):
    return {"enabled": item.enabled, "allowedFormats": item.allowed_formats,
            "maxPixels": item.max_pixels, "thumbnailEdge": item.thumbnail_edge,
            "previewEdge": item.preview_edge, "webpQuality": item.webp_quality,
            "defaultVisibility": item.default_visibility, "listPageSize": item.list_page_size,
            "maxBatchFiles": item.max_batch_files, "maxBatchBytes": item.max_batch_bytes}


def serialize(item):
    state = {field: {"source": "database", "effective": "immediate"} for field in FIELDS}
    for field in ("thumbnailEdge", "previewEdge", "webpQuality"):
        state[field]["effective"] = "new_variants"
    state["defaultVisibility"]["effective"] = "new_albums"
    return {"version": item.version, "values": values(item), "fieldState": state}


def save(session, data):
    required = FIELDS - {"maxBatchFiles", "maxBatchBytes"}
    if (set(data) != {"version", "values"} or not isinstance(data["values"], dict) or
            not required.issubset(data["values"]) or set(data["values"]) - FIELDS):
        abort(400, description="请提供完整的上传与浏览设置及当前版本。")
    item = session.get(UploadSettings, 1, with_for_update=True, populate_existing=True)
    v = {**values(item), **data["values"]}
    if type(v["enabled"]) is not bool:
        abort(400, description="上传启用状态无效。")
    formats = v["allowedFormats"]
    if not isinstance(formats, list) or not formats or len(formats) > len(FORMATS) or any(
            not isinstance(x, str) or x not in FORMATS for x in formats) or len(set(formats)) != len(formats):
        abort(400, description="请至少允许一种当前服务端支持的图片格式。")
    for field, low, high in (("maxPixels", 1, 40_000_000), ("thumbnailEdge", 128, 960),
                             ("previewEdge", 480, 3840), ("webpQuality", 50, 95),
                             ("listPageSize", 12, 100)):
        if type(v[field]) is not int or not low <= v[field] <= high:
            abort(400, description=f"{field} 的值无效，允许范围为 {low}–{high}。")
    if v["previewEdge"] < v["thumbnailEdge"]:
        abort(400, description="预览尺寸不能小于缩略图尺寸。")
    if v["defaultVisibility"] not in ("private", "public"):
        abort(400, description="默认相册可见性无效。")
    if type(v["maxBatchFiles"]) is not int or not 1 <= v["maxBatchFiles"] <= 20:
        abort(400, description="服务端批次文件数须为 1–20。")
    if type(v["maxBatchBytes"]) is not int or not 1024**2 <= v["maxBatchBytes"] <= 200 * 1024**2:
        abort(400, description="服务端批次总量须为 1–200 MiB。")
    if type(data["version"]) is not int or data["version"] != item.version:
        abort(409, description="上传设置已被修改，请重新加载后再保存。")
    item.enabled, item.allowed_formats, item.max_pixels = v["enabled"], list(formats), v["maxPixels"]
    item.thumbnail_edge, item.preview_edge, item.webp_quality = v["thumbnailEdge"], v["previewEdge"], v["webpQuality"]
    item.default_visibility, item.list_page_size = v["defaultVisibility"], v["listPageSize"]
    item.max_batch_files, item.max_batch_bytes = v["maxBatchFiles"], v["maxBatchBytes"]
    item.version += 1
    session.flush()
    return serialize(item)
