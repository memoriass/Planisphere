"""Static cover and bounded animated WebP rendering from unchanged originals."""
import time

from PIL import Image, ImageOps

import app.media.transparency as transparency
import app.settings.watermark as watermark
from app.media.limits import MAX_FRAMES, MAX_DECODED_PIXELS, MAX_RENDER_SECONDS


MAX_DURATION_MS = 60_000
MAX_OUTPUT_PIXELS = 40_000_000
ANIMATION_EDGE = 960


class AnimationLimit(Exception):
    pass


def render(path, folder, thumbnail_edge, preview_edge, quality, watermark_policy):
    """Return analysis, animation state and generated variant names."""
    with Image.open(path) as source:
        start = 1 if source.format == "PNG" and source.info.get("default_image") else 0
        frame_count = max(1, getattr(source, "n_frames", 1) - start)
        animated = frame_count > 1
        loop = source.info.get("loop", 0)
        source.seek(start)
        picture = ImageOps.exif_transpose(source).convert("RGBA")
        analysis = transparency.analyze_picture(picture, animated)
        if animated:
            analysis.update(transparency.analyze_animation_alpha(source, start, frame_count, analysis['has_alpha']))
        for name, edge in (("thumb", thumbnail_edge), ("preview", preview_edge)):
            resized = picture.copy()
            resized.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            watermark.apply(resized, watermark_policy).save(folder / f"{name}.webp", "WEBP", quality=quality)
        if not animated:
            return analysis, "none", None, ("thumb", "preview")
        try:
            if frame_count > MAX_FRAMES or source.width * source.height * frame_count > MAX_DECODED_PIXELS:
                raise AnimationLimit("动画帧数或总解码像素超过预览上限；可下载原图。")
            started = time.monotonic()
            frames, durations = [], []
            output_pixels = 0
            for index in range(start, start + frame_count):
                if time.monotonic() - started > MAX_RENDER_SECONDS:
                    raise AnimationLimit("动画预览处理超时；可下载原图。")
                source.seek(index)
                source.load()  # Pillow WebP populates duration only after decoding this frame.
                duration = int(source.info.get("duration", 0))
                if duration <= 0 or duration > 10_000 or sum(durations) + duration > MAX_DURATION_MS:
                    raise AnimationLimit("动画帧时长或总时长超过预览上限；可下载原图。")
                frame = ImageOps.exif_transpose(source).convert("RGBA")
                frame.thumbnail((min(preview_edge, ANIMATION_EDGE),) * 2, Image.Resampling.LANCZOS)
                output_pixels += frame.width * frame.height
                if output_pixels > MAX_OUTPUT_PIXELS:
                    raise AnimationLimit("动画预览尺寸超过处理上限；可下载原图。")
                frames.append(watermark.apply(frame, watermark_policy))
                durations.append(duration)
            if type(loop) is not int or not 0 <= loop <= 65535:
                raise AnimationLimit("动画循环次数无效；可下载原图。")
            frames[0].save(folder / "animation.webp", "WEBP", save_all=True,
                           append_images=frames[1:], duration=durations, loop=loop,
                           quality=quality, method=4)
            return analysis, "ready", None, ("thumb", "preview", "animation")
        except AnimationLimit as error:
            return analysis, "static_only", str(error), ("thumb", "preview")
