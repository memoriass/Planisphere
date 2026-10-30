from io import BytesIO

from PIL import Image
import sqlalchemy as sa

from szurubooru import config
import app.media.duplicates as duplicates
from database.models import Album
from workers.runner import run_one
from test_flow import album, upload

API = "/api/gallery"


def upload_image(client, album_id, action="check"):
    stream = BytesIO()
    Image.new("RGB", (30, 30), (12, 34, 56)).save(stream, "PNG")
    stream.seek(0)
    return client.post(f"{API}/albums/{album_id}/media", data={
        "file": (stream, "same.png"), "duplicateAction": action})


def test_exact_upload_candidates_respect_visibility(owner, other, guest, monkeypatch):
    private = album(owner, "private")
    first = upload_image(owner, private["id"])
    assert first.status_code == 201, first.json
    same_owner = upload_image(owner, private["id"])
    assert same_owner.status_code == 409 and same_owner.json["error"] == "duplicate"
    assert [row["id"] for row in same_owner.json["candidates"]] == [first.json["id"]]
    other_album = album(other, "other")
    other_result = upload_image(other, other_album["id"])
    assert other_result.status_code == 201, other_result.json
    assert run_one(config.config["data_dir"])
    visible = owner.patch(f"{API}/albums/{private['id']}", json={**private, "visibility": "public"})
    assert visible.status_code == 200
    cross_owner = upload_image(other, other_album["id"])
    assert cross_owner.status_code == 409
    assert first.json["id"] in [row["id"] for row in cross_owner.json["candidates"]]
    keep = upload_image(owner, private["id"], "keep")
    assert keep.status_code == 201 and keep.json["id"] != first.json["id"]
    assert run_one(config.config["data_dir"])
    assert run_one(config.config["data_dir"])
    exact = owner.get(f"{API}/media/{first.json['id']}/duplicates?kind=exact")
    assert exact.status_code == 200, exact.json
    assert keep.json["id"] in [row["media"]["id"] for row in exact.json["items"]]
    assert other_result.json["id"] not in [row["media"]["id"] for row in exact.json["items"]]
    assert "sha256" not in str(exact.json)
    similar = owner.get(f"{API}/media/{first.json['id']}/duplicates?kind=similar")
    assert similar.status_code == 200, similar.json
    assert keep.json["id"] in [row["media"]["id"] for row in similar.json["items"]]
    assert other.get(f"{API}/media/{first.json['id']}/duplicates").status_code == 404
    before = owner.post(f"{API}/media/{first.json['id']}/trash-preview")
    assert before.status_code == 200, before.json
    assert before.json["bytesRetained"] > 0
    category = owner.get(API + "/collection-categories").json["items"][0]["id"]
    collection = owner.post(API + "/collections", json={"name": "重复检查", "description": "",
        "categoryId": category, "visibility": "private", "confirm": True}).json
    assert owner.post(f"{API}/collections/{collection['id']}/media", json={
        "mediaId": first.json["id"], "afterMediaId": None,
        "version": collection["version"], "confirm": True}).status_code == 200
    assert owner.post(f"{API}/media/{first.json['id']}/trash", json={
        "previewId": before.json["previewId"], "confirm": True}).status_code == 409
    before = owner.post(f"{API}/media/{first.json['id']}/trash-preview")
    assert before.json["collectionIds"] == [collection["id"]]
    assert owner.post(f"{API}/media/{first.json['id']}/trash", json={
        "previewId": before.json["previewId"]}).status_code == 400
    trashed = owner.post(f"{API}/media/{first.json['id']}/trash", json={
        "previewId": before.json["previewId"], "confirm": True})
    assert trashed.status_code == 200, trashed.json
    assert guest.get(first.json["original"]).status_code == 404
    assert owner.get(first.json["original"]).status_code == 404
    assert first.json["id"] not in [item["id"] for item in owner.get(
        f"{API}/albums/{private['id']}/media").json["items"]]
    assert owner.post(f"{API}/media/{first.json['id']}/restore", json={
        "version": before.json["version"], "confirm": True}).status_code == 409
    restored = owner.post(f"{API}/media/{first.json['id']}/restore", json={
        "version": trashed.json["version"], "confirm": True})
    assert restored.status_code == 200 and restored.json["status"] == "ready"
    assert guest.get(first.json["original"]).status_code == 200
    original_candidates = duplicates._candidate_ids

    def hide_between_queries(session, source, owner_id, kind, after, limit):
        ids = original_candidates(session, source, owner_id, kind, after, limit)
        session.execute(sa.update(Album).where(Album.id == private["id"]).values(visibility="private"))
        session.commit()
        return ids

    monkeypatch.setattr(duplicates, "_candidate_ids", hide_between_queries)
    race = other.get(f"{API}/media/{other_result.json['id']}/duplicates?kind=exact")
    assert race.status_code == 200, race.json
    assert first.json["id"] not in [row["media"]["id"] for row in race.json["items"]]


def test_owner_can_find_and_restore_trashed_media(owner, other, guest):
    root = album(owner, "owner root", visibility="public")
    child = album(owner, "owner child", parent=root["id"], visibility="public")
    elsewhere = album(other, "other root")
    first = upload(owner, child["id"], "first.png")["id"]
    second = upload(owner, child["id"], "second.png")["id"]
    other_id = upload(other, elsewhere["id"], "other.png")["id"]
    for _ in range(3):
        assert run_one(config.config["data_dir"])
    versions = {}
    for browser, media_id in ((owner, first), (owner, second), (other, other_id)):
        preview = browser.post(f"{API}/media/{media_id}/trash-preview").json
        result = browser.post(f"{API}/media/{media_id}/trash", json={
            "previewId": preview["previewId"], "confirm": True})
        assert result.status_code == 200, result.json
        versions[media_id] = result.json["version"]
    assert guest.get(API + "/me/trash").status_code == 401
    first_page = owner.get(API + "/me/trash?limit=1").json
    assert [item["id"] for item in first_page["items"]] == [second]
    assert first_page["items"][0]["album"] == {"id": child["id"], "name": "owner child"}
    assert first_page["items"][0]["version"] == versions[second]
    second_page = owner.get(API + "/me/trash", query_string={
        "limit": 1, "after": first_page["next"]}).json
    assert [item["id"] for item in second_page["items"]] == [first]
    assert second_page["next"] is None
    detail = owner.get(f"{API}/me/trash/{first}").json
    assert detail["name"] == "first.png"
    assert detail["albumPath"] == [
        {"id": root["id"], "name": "owner root"},
        {"id": child["id"], "name": "owner child"}]
    assert other.get(f"{API}/me/trash/{first}").status_code == 404
    assert owner.get(f"{API}/me/trash/{other_id}").status_code == 404
    assert owner.get(f"{API}/me/trash?after={other_id}").status_code == 400
    assert [item["id"] for item in other.get(API + "/me/trash").json["items"]] == [other_id]
    assert owner.post(f"{API}/media/{first}/restore", json={
        "version": detail["version"], "confirm": True}).status_code == 200
    assert owner.get(f"{API}/me/trash/{first}").status_code == 404
    assert [item["id"] for item in owner.get(API + "/me/trash").json["items"]] == [second]
