from pathlib import Path

from szurubooru import config, db
from app.maintenance.maintenance import run_rebuild
from database.models import Media
from workers.runner import run_one
from test_flow import API, album, upload


def test_failed_media_retry_and_confirmed_variant_rebuild(owner, other, guest):
    root = album(owner, visibility="public")
    first = upload(owner, root["id"])["id"]
    assert run_one(config.config["data_dir"])
    failed = upload(owner, root["id"])["id"]
    item = db.session.get(Media, failed)
    from app.storage.keys import original_path as resolve_original
    original_path = resolve_original(config.config["data_dir"], item.storage_key)
    original = original_path.read_bytes()
    original_path.write_bytes(b"broken")
    assert run_one(config.config["data_dir"])
    assert guest.get(API + "/admin/maintenance/failed-media").status_code == 401
    assert other.get(API + "/admin/maintenance/failed-media").status_code == 403
    listing = owner.get(API + "/admin/maintenance/failed-media").json
    assert [row["id"] for row in listing["items"]] == [failed]
    preview = owner.post(API + "/admin/maintenance/retry-preview", json={
        "mediaIds": [failed, first]})
    assert preview.status_code == 200 and preview.json["eligibleIds"] == [failed]
    assert preview.json["skippedIds"] == [first]
    assert owner.post(API + "/admin/maintenance/retry", json={
        "previewId": preview.json["previewId"]}).status_code == 400
    job = owner.post(API + "/admin/maintenance/retry", json={
        "previewId": preview.json["previewId"], "confirm": True})
    assert job.status_code == 201 and job.json["total"] == 1
    original_path.write_bytes(original)
    assert run_one(config.config["data_dir"])
    assert owner.get(f"{API}/admin/maintenance/jobs/{job.json['id']}").json["status"] == "completed"
    assert owner.get(API + "/admin/maintenance/failed-media").json["items"] == []
    old_thumb = guest.get(f"{API}/media/{first}/thumb").data
    old_original = guest.get(f"{API}/media/{first}/original").data
    watermark_url = API + "/admin/settings/watermark"
    current = owner.get(watermark_url).json
    enabled = owner.patch(watermark_url, json={"version": current["version"],
        "values": {**current["values"], "enabled": True, "text": "Rebuilt"}, "confirm": True})
    assert enabled.status_code == 200
    rebuild = owner.post(API + "/admin/maintenance/rebuild-preview", json={
        "albumId": root["id"], "limit": 1})
    assert rebuild.status_code == 200 and rebuild.json["mediaIds"] == [first]
    applied = owner.post(API + "/admin/maintenance/rebuild", json={
        "previewId": rebuild.json["previewId"], "confirm": True})
    assert applied.status_code == 201, applied.json
    assert run_rebuild(config.config["data_dir"])
    detail = owner.get(f"{API}/admin/maintenance/jobs/{applied.json['id']}").json
    assert detail["status"] == "completed" and detail["completed"] == 1
    assert guest.get(f"{API}/media/{first}/thumb").data != old_thumb
    assert guest.get(f"{API}/media/{first}/original").data == old_original
    assert db.session.get(Media, first).variant_watermark_version == enabled.json["version"]


def test_rebuild_failure_and_cancel_preserve_current_preview(owner):
    root = album(owner)
    media_id = upload(owner, root["id"])["id"]
    assert run_one(config.config["data_dir"])
    before = owner.get(f"{API}/media/{media_id}/thumb").data
    item = db.session.get(Media, media_id)
    from app.storage.keys import original_path
    source = original_path(config.config["data_dir"], item.storage_key)
    source.write_bytes(b"broken")
    preview = owner.post(API + "/admin/maintenance/rebuild-preview", json={
        "albumId": root["id"], "limit": 1}).json
    job = owner.post(API + "/admin/maintenance/rebuild", json={
        "previewId": preview["previewId"], "confirm": True}).json
    assert run_rebuild(config.config["data_dir"])
    result = owner.get(f"{API}/admin/maintenance/jobs/{job['id']}").json
    assert result["status"] == "partial" and result["failed"] == 1 and result["errors"]
    assert owner.get(f"{API}/media/{media_id}/thumb").data == before
    second_preview = owner.post(API + "/admin/maintenance/rebuild-preview", json={
        "albumId": root["id"], "limit": 1}).json
    second_job = owner.post(API + "/admin/maintenance/rebuild", json={
        "previewId": second_preview["previewId"], "confirm": True}).json
    cancelled = owner.post(f"{API}/admin/maintenance/jobs/{second_job['id']}/cancel", json={
        "confirm": True})
    assert cancelled.status_code == 200 and cancelled.json["status"] == "cancelled"
    assert not run_rebuild(config.config["data_dir"])
    assert owner.get(f"{API}/media/{media_id}/thumb").data == before
