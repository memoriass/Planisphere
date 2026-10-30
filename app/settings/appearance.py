"""Public homepage appearance; image validation and atomic settings writes."""
from hashlib import sha256
from io import BytesIO
import re
import warnings

from flask import abort
from PIL import Image, ImageOps, UnidentifiedImageError

from database.models import SiteAppearance
from app.settings import site_assets

MAX_IMAGE_BYTES = 10 * 1024**2


def serialize(session):
    item = session.get(SiteAppearance, 1)
    return {"color": item.color, "image": (
        f"/api/gallery/site/background?v={item.image_digest}" if item.image_digest else None)}


def save(session, form, upload):
    color = form.get("color", "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        abort(400, description="请选择有效的背景颜色（#RRGGBB）。")
    remove = form.get("removeImage", "false")
    if remove not in ("true", "false") or (remove == "true" and upload):
        abort(400, description="请选择上传或移除背景图片。")
    image_data = None
    if upload:
        content = upload.stream.read(MAX_IMAGE_BYTES + 1)
        if len(content) > MAX_IMAGE_BYTES:
            abort(413, description="背景图片最大为 10 MiB。")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(content)) as source:
                    if source.format not in ("JPEG", "PNG", "WEBP"):
                        abort(400, description="背景图片仅支持 JPEG、PNG、WebP。")
                    if source.width * source.height > 40_000_000:
                        abort(400, description="背景图片最多 4,000 万像素。")
                    image = ImageOps.exif_transpose(source)
                    image.thumbnail((2560, 2560))
                    image = image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB")
                    output = BytesIO()
                    image.save(output, "WEBP", quality=82)
                    image_data = output.getvalue()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            abort(400, description="无法读取背景图片，请选择有效的 JPEG、PNG 或 WebP 文件。")
    item = session.get(SiteAppearance, 1, with_for_update=True)
    item.color = color.lower()
    if image_data is not None:
        digest = sha256(image_data).hexdigest()
        item.image_data = None if site_assets.store("background", digest, image_data) else image_data
        item.image_digest = digest
    elif remove == "true":
        item.image_data, item.image_digest = None, None
    session.flush()
    return serialize(session)
