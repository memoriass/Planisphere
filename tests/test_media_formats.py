"""Real decoded formats, bounded animation variants, and private media routes."""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, features
from szurubooru import config, db
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from app.media.thumbnail_worker import run_one
from app.storage.keys import original_path
from database.models import Media
from config.paths import temp_dir
from test_flow import API, album


def frames(count=3):
    result = []
    for index in range(count):
        image = Image.new("RGBA", (48, 40), (0, 0, 0, 0))
        color = ((240, 20, 20), (20, 220, 20), (20, 20, 240))[index % 3]
        ImageDraw.Draw(image).rectangle((4 + (index % 3) * 5, 4, 30, 30), fill=(*color, 255))
        result.append(image)
    return result


def encoded(format_name, *, count=3, default_image=False):
    if format_name == "GIF":
        palette = [0, 0, 0, 240, 20, 20, 20, 220, 20, 20, 20, 240] + [0, 0, 0] * 252
        pictures = []
        for index in range(count):
            picture = Image.new("P", (48, 40), 0)
            picture.putpalette(palette)
            picture.info["transparency"] = 0
            ImageDraw.Draw(picture).rectangle((4 + (index % 3) * 5, 4, 30, 30), fill=index % 3 + 1)
            pictures.append(picture)
    else:
        pictures = frames(count + int(default_image))
    output = BytesIO()
    options = {"save_all": True, "append_images": pictures[1:],
               "duration": [80, 220, 140] if count == 3 else [100] * count,
               "loop": 2}
    if format_name == "PNG":
        options["default_image"] = default_image
    if format_name == "WEBP":
        options["lossless"] = True
    if format_name == "GIF":
        options.update(transparency=0, disposal=2)
    pictures[0].save(output, format_name, **options)
    return output.getvalue()


def put(owner, album_id, data, name):
    return owner.post(f"{API}/albums/{album_id}/media", data={"file": (BytesIO(data), name)})


def test_animated_gif_webp_apng_have_private_playback_and_unchanged_original(owner, guest):
    root = album(owner)
    for format_name, name, default_image in (("GIF", "varying.gif", False),
                                             ("WEBP", "varying.webp", False),
                                             ("PNG", "varying.png", True)):
        source = encoded(format_name, default_image=default_image)
        uploaded = put(owner, root["id"], source, name)
        assert uploaded.status_code == 201, uploaded.json
        media_id = uploaded.json["id"]
        item = db.session.get(Media, media_id)
        assert item.storage_key.startswith(f"originals/{item.album.owner_id}/")
        assert original_path(config.config["data_dir"], item.storage_key).read_bytes() == source
        assert run_one(config.config["data_dir"])
        detail = owner.get(f"{API}/media/{media_id}/details").json
        assert detail["animated"] and detail["animationStatus"] == "ready", detail
        assert detail["animationPreview"] == f"{API}/media/{media_id}/animation"
        assert guest.get(detail["animationPreview"]).status_code == 404
        response = owner.get(detail["animationPreview"])
        assert response.status_code == 200 and response.mimetype == "image/webp"
        with Image.open(BytesIO(response.data)) as preview:
            assert preview.n_frames == 3
            assert preview.info.get("loop") == 2
            actual = []
            for index in range(preview.n_frames):
                preview.seek(index)
                preview.load()
                actual.append(preview.info["duration"])
                assert preview.convert("RGBA").getchannel("A").getextrema()[0] < 255, (format_name, index)
                if default_image and index == 0:
                    red, green, blue, _ = preview.convert("RGBA").getpixel((20, 20))
                    assert green > red and green > blue
            assert actual == [80, 220, 140]
        assert owner.get(f"{API}/media/{media_id}/original").data == source


def test_oversized_animation_has_static_fallback_and_fake_suffix_uses_content(owner):
    root = album(owner)
    many = encoded("GIF", count=121)
    response = put(owner, root["id"], many, "not-really-a-png.png")
    assert response.status_code == 201, response.json
    media_id = response.json["id"]
    assert run_one(config.config["data_dir"])
    detail = owner.get(f"{API}/media/{media_id}/details").json
    assert detail["mime"] == "image/gif" and detail["animated"]
    assert detail["animationStatus"] == "static_only" and detail["animationReason"]
    assert detail["animationPreview"] is None
    assert owner.get(f"{API}/media/{media_id}/preview").status_code == 200
    assert owner.get(f"{API}/media/{media_id}/animation").status_code == 404
    assert owner.get(f"{API}/media/{media_id}/original").data == many
    assert put(owner, root["id"], b"not an image", "broken.gif").status_code == 400
    assert put(owner, root["id"], encoded("GIF")[:100], "truncated.gif").status_code == 400


def test_animation_watermark_is_applied_to_every_frame(tmp_path):
    from app.media.variants import render
    source = tmp_path / "source.gif"
    source.write_bytes(encoded("GIF"))
    plain, marked = tmp_path / "plain", tmp_path / "marked"
    plain.mkdir()
    marked.mkdir()
    base = {"enabled": False}
    watermark = {"enabled": True, "text": "MARK", "position": "center", "opacity": 90, "fontSize": 20}
    assert render(source, plain, 128, 480, 90, base)[1] == "ready"
    assert render(source, marked, 128, 480, 90, watermark)[1] == "ready"
    with Image.open(plain / "animation.webp") as before, Image.open(marked / "animation.webp") as after:
        assert before.n_frames == after.n_frames == 3
        for index in range(3):
            before.seek(index)
            after.seek(index)
            assert ImageChops.difference(before.convert("RGBA"), after.convert("RGBA")).getbbox()


def test_static_avif_matches_decoder_capability(owner):
    root = album(owner)
    capabilities = owner.get(f"{API}/site").json["uploadCapabilities"]
    assert ("AVIF" in capabilities["formats"]) == features.check("avif")
    if not features.check("avif"):
        return
    upload_settings = owner.get(f"{API}/admin/settings/upload").json
    updated = {**upload_settings["values"], "allowedFormats": [*upload_settings["values"]["allowedFormats"], "AVIF"]}
    assert owner.patch(f"{API}/admin/settings/upload", json={
        "version": upload_settings["version"], "values": updated}).status_code == 200
    groups = owner.get(f"{API}/admin/groups").json
    group = next(row for row in groups["groups"] if row["id"] == groups["defaultGroupId"])
    group_values = {**group["values"], "allowedFormats": [*group["values"]["allowedFormats"], "AVIF"]}
    assert owner.patch(f"{API}/admin/groups/{group['id']}", json={
        "version": group["version"], "values": group_values}).status_code == 200
    result = BytesIO()
    frames(1)[0].save(result, "AVIF")
    response = put(owner, root["id"], result.getvalue(), "sample.avif")
    assert response.status_code == 201, response.json
    assert run_one(config.config["data_dir"])
    detail = owner.get(f"{API}/media/{response.json['id']}/details").json
    assert detail["mime"] == "image/avif" and detail["animationStatus"] == "none"
    assert owner.get(detail["preview"]).status_code == 200


def test_staging_and_quota_compensate_failed_commit_and_mixed_batch(owner, monkeypatch):
    root = album(owner)
    staging = temp_dir() / "uploads"
    media_root = config.config["data_dir"]
    before = owner.get(f"{API}/me").json["usedBytes"]
    assert put(owner, root["id"], b"broken", "broken.gif").status_code == 400
    assert not list(staging.glob("*"))
    png = BytesIO()
    frames(1)[0].save(png, "PNG")
    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", lambda _session: (_ for _ in ()).throw(
            OperationalError("simulated", None, Exception("unavailable"))))
        assert put(owner, root["id"], png.getvalue(), "failed.png").status_code == 503
    assert owner.get(f"{API}/me").json["usedBytes"] == before
    assert not list(staging.glob("*"))
    assert not [path for path in (Path(media_root) / "originals").rglob("*") if path.is_file()]
    gif = encoded("GIF")
    batch = owner.post(f"{API}/albums/{root['id']}/media/batch", data={
        "confirm": "true", "files": [(BytesIO(gif), "valid.gif"),
                                    (BytesIO(b"broken"), "broken.webp"),
                                    (BytesIO(png.getvalue()), "valid.png")]})
    assert batch.status_code == 207, batch.json
    assert (batch.json["created"], batch.json["failed"]) == (2, 1)
    assert owner.get(f"{API}/me").json["usedBytes"] == before + len(gif) + len(png.getvalue())
    assert not list(staging.glob("*"))
    assert not list(Path(media_root).rglob("*.pending"))
