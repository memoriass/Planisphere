"""Site locale, time zone, overlay and public raster brand assets."""
from hashlib import sha256
from io import BytesIO
import re
import warnings
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import abort
from PIL import Image, ImageOps, UnidentifiedImageError

from database.models import SiteBranding
from app.settings import site_assets

MAX_ASSET_BYTES = 5 * 1024**2
LOCALE = re.compile(r"^[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-[A-Z]{2})?$")


def get(session):
    return session.get(SiteBranding, 1)


def values(item):
    return {"defaultLocale": item.locale, "timeZone": item.time_zone,
            "overlayOpacity": item.overlay_opacity,
            "logo": f"/api/gallery/site/logo?v={item.logo_digest}" if item.logo_digest else None,
            "favicon": f"/api/gallery/site/favicon?v={item.favicon_digest}" if item.favicon_digest else None}


def serialize(item):
    state = {field: {"source": "database", "effective": "immediate"} for field in
             ("defaultLocale", "timeZone", "overlayOpacity", "logo", "favicon")}
    return {"version": item.version, "values": values(item), "fieldState": state}


def convert(upload, edge, image_format):
    raw = upload.stream.read(MAX_ASSET_BYTES + 1)
    if len(raw) > MAX_ASSET_BYTES:
        abort(413, description="品牌图片最大为 5 MiB。")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as source:
                if source.format not in ("JPEG", "PNG", "WEBP") or source.width * source.height > 16_000_000:
                    abort(400, description="品牌图片须为 JPEG、PNG 或 WebP，最多 1,600 万像素。")
                image = ImageOps.exif_transpose(source).convert("RGBA")
                image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                output = BytesIO()
                image.save(output, image_format, quality=85)
                return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        abort(400, description="无法读取品牌图片。")


def save(session, form, files):
    required = {"version", "defaultLocale", "timeZone", "overlayOpacity"}
    optional = {"removeLogo", "removeFavicon"}
    if not required.issubset(form) or set(form) - required - optional or set(files) - {"logo", "favicon"}:
        abort(400, description="请提供完整的品牌设置。")
    locale, zone = form["defaultLocale"], form["timeZone"]
    if not LOCALE.fullmatch(locale):
        abort(400, description="默认语言代码无效，请使用如 zh-CN 或 zh-Hans 的格式。")
    try:
        if not 1 <= len(zone) <= 64:
            raise ZoneInfoNotFoundError()
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        abort(400, description="请提供有效的 IANA 时区。")
    try:
        opacity, version = int(form["overlayOpacity"]), int(form["version"])
    except ValueError:
        abort(400, description="遮罩强度或版本无效。")
    if not 0 <= opacity <= 100 or str(opacity) != form["overlayOpacity"] or str(version) != form["version"]:
        abort(400, description="遮罩强度或版本无效。")
    for field in optional:
        if form.get(field, "false") not in ("true", "false"):
            abort(400, description="品牌图片操作无效。")
    if any(form.get(flag) == "true" and files.get(asset) for flag, asset in
           (("removeLogo", "logo"), ("removeFavicon", "favicon"))):
        abort(400, description="同一张品牌图片不能同时上传和移除。")
    logo = convert(files["logo"], 512, "WEBP") if files.get("logo") else None
    favicon = convert(files["favicon"], 256, "PNG") if files.get("favicon") else None
    item = session.get(SiteBranding, 1, with_for_update=True, populate_existing=True)
    if version != item.version:
        abort(409, description="品牌设置已被修改，请重新加载后再保存。")
    item.locale, item.time_zone, item.overlay_opacity = locale, zone, opacity
    if logo is not None:
        digest = sha256(logo).hexdigest()
        item.logo_data = None if site_assets.store("logo", digest, logo) else logo
        item.logo_digest = digest
    elif form.get("removeLogo") == "true":
        item.logo_data, item.logo_digest = None, None
    if favicon is not None:
        digest = sha256(favicon).hexdigest()
        item.favicon_data = None if site_assets.store("favicon", digest, favicon) else favicon
        item.favicon_digest = digest
    elif form.get("removeFavicon") == "true":
        item.favicon_data, item.favicon_digest = None, None
    item.version += 1
    session.flush()
    return serialize(item)
