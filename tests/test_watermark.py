import json
from io import BytesIO

from PIL import Image

from szurubooru import config, db
from database.models import Media
from workers.runner import run_one
from test_flow import API, album, upload


def test_watermark_preview_and_new_variants_only(owner, other, guest):
    url = API + "/admin/settings/watermark"
    assert guest.get(url).status_code == 401
    assert other.get(url).status_code == 403
    initial = owner.get(url).json
    assert initial["values"]["enabled"] is False
    root = album(owner, visibility="public")
    old = upload(owner, root["id"])["id"]
    assert run_one(config.config["data_dir"])
    old_thumb = guest.get(f"{API}/media/{old}/thumb").data
    old_original = guest.get(f"{API}/media/{old}/original").data
    values = {**initial["values"], "enabled": True, "text": "Planisphere",
              "position": "bottom_right", "opacity": 80, "fontSize": 40}
    assert owner.patch(url, json={"version": 1, "values": values}).status_code == 400
    assert owner.patch(url, json={"version": 1, "values": {
        **values, "opacity": 0}, "confirm": True}).status_code == 400
    stream = BytesIO(old_original)
    preview = owner.post(url + "/preview", data={
        "values": json.dumps(values), "file": (stream, "sample.png")})
    assert preview.status_code == 200 and preview.mimetype == "image/webp"
    with Image.open(BytesIO(preview.data)) as image:
        assert image.width <= 800
    saved = owner.patch(url, json={"version": 1, "values": values, "confirm": True})
    assert saved.status_code == 200 and saved.json["version"] == 2
    new = upload(owner, root["id"])["id"]
    assert run_one(config.config["data_dir"])
    assert db.session.get(Media, new).variant_watermark_version == 2
    assert guest.get(f"{API}/media/{new}/thumb").data != old_thumb
    assert guest.get(f"{API}/media/{new}/original").data == old_original
    assert guest.get(f"{API}/media/{old}/thumb").data == old_thumb
