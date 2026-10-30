"""Pixel alpha analysis and versioned CSS background preferences."""
import hashlib
import re
import time

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from flask import abort
from PIL import Image, ImageOps

from database.library_models import TransparencySettings, UserTransparencyPreferences, TRANSPARENCY_DEFAULTS
from app.media.limits import MAX_DECODED_PIXELS, MAX_FRAMES, MAX_RENDER_SECONDS


def dhash(image):
    rgb = image.convert("RGB")
    pixels = list(rgb.convert("L").resize((9, 8), Image.Resampling.LANCZOS).get_flattened_data())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (pixels[y * 9 + x] > pixels[y * 9 + x + 1])
    # Preserve coarse color so large flat regions of unrelated colors do not
    # all collapse to the same directional hash.
    red, green, blue = rgb.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    color = ((red >> 5) << 6) | ((green >> 5) << 3) | (blue >> 5)
    return f"{((bits & ~0x1ff) | color):016x}"


def analyze_picture(picture, animated=False):
    rgba = picture.convert("RGBA")
    alpha = rgba.getchannel("A")
    has_alpha = True if alpha.getextrema()[0] < 255 else None if animated else False
    backgrounds = []
    for color in ("white", "black"):
        canvas = Image.new("RGBA", rgba.size, color)
        canvas.alpha_composite(rgba)
        backgrounds.append(dhash(canvas.convert("RGB")))
    return {"has_alpha": has_alpha, "animated": bool(animated),
            "alpha_state": "unknown" if has_alpha is None else "known",
            "alpha_error": "动画透明度尚未完成全帧检查。" if has_alpha is None else None,
            "fingerprint_white": backgrounds[0], "fingerprint_dark": backgrounds[1],
            "fingerprint_alpha": dhash(alpha), "fingerprint_version": 1}


def analyze_animation_alpha(source, start, frame_count, first_has_alpha):
    """Inspect original-size displayed frames; never infer opacity from resized pixels."""
    if first_has_alpha is True:
        return {'has_alpha': True, 'alpha_state': 'known', 'alpha_error': None}
    if frame_count > MAX_FRAMES or source.width * source.height * frame_count > MAX_DECODED_PIXELS:
        return {'has_alpha': None, 'alpha_state': 'unknown', 'alpha_error': '动画帧数或像素超过透明度分析上限。'}
    started = time.monotonic()
    for index in range(start, start + frame_count):
        if time.monotonic() - started > MAX_RENDER_SECONDS:
            return {'has_alpha': None, 'alpha_state': 'unknown', 'alpha_error': '动画透明度分析超时。'}
        source.seek(index)
        source.load()
        if source.convert('RGBA').getchannel('A').getextrema()[0] < 255:
            return {'has_alpha': True, 'alpha_state': 'known', 'alpha_error': None}
        if time.monotonic() - started > MAX_RENDER_SECONDS:
            return {'has_alpha': None, 'alpha_state': 'unknown', 'alpha_error': '动画透明度分析超时。'}
    return {'has_alpha': False, 'alpha_state': 'known', 'alpha_error': None}


def analyze_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    with Image.open(path) as source:
        start = 1 if source.format == 'PNG' and source.info.get('default_image') else 0
        frame_count = max(1, getattr(source, 'n_frames', 1) - start)
        source.seek(start)
        animated = frame_count > 1
        picture = ImageOps.exif_transpose(source)
        analysis = analyze_picture(picture, animated)
        if animated:
            analysis.update(analyze_animation_alpha(source, start, frame_count, analysis['has_alpha']))
        return {**analysis, "sha256": digest.hexdigest()}


def validate_values(values):
    if not isinstance(values, dict) or set(values) != set(TRANSPARENCY_DEFAULTS):
        abort(400, description="请提供完整的透明背景设置。")
    if values["mode"] not in ("checker", "light", "dark", "custom") or type(values["size"]) is not int or not 4 <= values["size"] <= 64 or type(values["thumbnails"]) is not bool:
        abort(400, description="透明背景模式、格子大小或缩略图设置无效。")
    if any(not isinstance(values[key], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", values[key])
           for key in ("color", "checkerLight", "checkerDark")):
        abort(400, description="透明背景颜色须为 #RRGGBB。")
    return {key: value.lower() if key in ("color", "checkerLight", "checkerDark") else value
            for key, value in values.items()}


def site(session):
    item = session.get(TransparencySettings, 1)
    return {"version": item.version, "values": item.values.copy()}


def save_site(session, data):
    if (not isinstance(data, dict) or set(data) != {"version", "values", "confirm"} or
            type(data["version"]) is not int or data["confirm"] is not True):
        abort(400, description="请确认站点透明背景设置。")
    values = validate_values(data["values"])
    item = session.get(TransparencySettings, 1, with_for_update=True)
    if item.version != data["version"]:
        abort(409, description="站点透明背景设置已改变，请重新加载。")
    item.values, item.version = values, item.version + 1
    session.flush()
    return site(session)


def user(session, user_id):
    item = session.get(UserTransparencyPreferences, user_id)
    default = site(session)["values"]
    return {"version": item.version if item else 0,
            "source": "user" if item else "site",
            "values": item.values.copy() if item else default}


def save_user(session, user_id, data):
    if (not isinstance(data, dict) or set(data) != {"version", "values", "confirm"} or
            type(data["version"]) is not int or data["version"] < 0 or data["confirm"] is not True):
        abort(400, description="请确认个人透明背景设置。")
    values = validate_values(data["values"])
    session.execute(pg_insert(UserTransparencyPreferences).values(
        user_id=user_id, version=0, values=site(session)["values"]).on_conflict_do_nothing())
    item = session.get(UserTransparencyPreferences, user_id, with_for_update=True, populate_existing=True)
    if item.version != data["version"]:
        abort(409, description="个人透明背景偏好已改变，请重新加载。")
    item.values, item.version = values, item.version + 1
    session.flush()
    return user(session, user_id)


def delete_user(session, user_id, data):
    if (not isinstance(data, dict) or set(data) != {"version", "confirm"} or
            type(data["version"]) is not int or data["confirm"] is not True):
        abort(400, description="请确认还原站点透明背景预设。")
    item = session.get(UserTransparencyPreferences, user_id, with_for_update=True)
    if data["version"] != (item.version if item else 0):
        abort(409, description="个人透明背景偏好已改变，请重新加载。")
    if item:
        session.delete(item)
        session.flush()
    return user(session, user_id)
