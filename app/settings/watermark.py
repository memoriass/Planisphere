"""Versioned watermark settings applied only to generated image variants."""
from io import BytesIO
from pathlib import Path

from flask import abort
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

from database.maintenance_models import WatermarkSettings

FIELDS = {"enabled", "text", "position", "opacity", "fontSize"}
POSITIONS = {"top_left", "top_right", "bottom_left", "bottom_right", "center"}


def get(session):
    return session.get(WatermarkSettings, 1)


def values(item):
    return {"enabled": item.enabled, "text": item.text, "position": item.position,
            "opacity": item.opacity, "fontSize": item.font_size}


def serialize(item):
    return {"version": item.version, "values": values(item), "effective": "new_variants"}


def validate(value):
    if not isinstance(value, dict) or set(value) != FIELDS:
        abort(400, description="请提供完整的水印设置。")
    if type(value["enabled"]) is not bool or value["position"] not in POSITIONS:
        abort(400, description="水印启用状态或位置无效。")
    if (not isinstance(value["text"], str) or len(value["text"]) > 120 or
            any(ord(char) < 32 for char in value["text"]) or
            (value["enabled"] and not value["text"].strip())):
        abort(400, description="启用水印时须提供 1–120 字的文字。")
    if (type(value["opacity"]) is not int or not 1 <= value["opacity"] <= 100 or
            type(value["fontSize"]) is not int or not 12 <= value["fontSize"] <= 96):
        abort(400, description="水印透明度或字体大小无效。")
    return value


def save(session, data):
    if (not isinstance(data, dict) or set(data) != {"version", "values", "confirm"} or
            type(data["version"]) is not int or data["confirm"] is not True):
        abort(400, description="请确认水印设置。")
    v = validate(data["values"])
    item = session.get(WatermarkSettings, 1, with_for_update=True)
    if item.version != data["version"]:
        abort(409, description="水印设置已改变，请重新加载。")
    item.enabled, item.text, item.position = v["enabled"], v["text"].strip(), v["position"]
    item.opacity, item.font_size, item.version = v["opacity"], v["fontSize"], item.version + 1
    session.flush()
    return serialize(item)


def _font(size):
    for path in ("C:/Windows/Fonts/msjh.ttc", "C:/Windows/Fonts/msyh.ttc",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def apply(picture, policy):
    if not policy["enabled"]:
        return picture
    canvas = picture.convert("RGBA")
    layer = Image.new("RGBA", canvas.size)
    draw = ImageDraw.Draw(layer)
    font = _font(min(policy["fontSize"], max(12, canvas.width // 8)))
    bounds = draw.textbbox((0, 0), policy["text"], font=font, stroke_width=1)
    width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
    margin = max(8, min(canvas.size) // 40)
    position = policy["position"]
    x = margin if position.endswith("left") else canvas.width - width - margin
    y = margin if position.startswith("top") else canvas.height - height - margin
    if position == "center":
        x, y = (canvas.width - width) // 2, (canvas.height - height) // 2
    x, y = max(0, x), max(0, y)
    opacity = round(255 * policy["opacity"] / 100)
    draw.text((x, y), policy["text"], font=font, fill=(255, 255, 255, opacity),
              stroke_width=1, stroke_fill=(0, 0, 0, opacity))
    return Image.alpha_composite(canvas, layer)


def preview(value, upload):
    policy = validate(value)
    if upload is None:
        abort(400, description="请选择水印预览图片。")
    data = upload.stream.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        abort(413, description="水印预览图片不得超过 2 MiB。")
    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > 10_000_000:
                abort(400, description="水印预览图片像素过大。")
            picture = source.convert("RGBA")
            picture.thumbnail((800, 800), Image.Resampling.LANCZOS)
            result = apply(picture, policy)
            output = BytesIO()
            result.save(output, "WEBP", quality=85)
            output.seek(0)
            return output
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        abort(400, description="水印预览图片无法读取。")
