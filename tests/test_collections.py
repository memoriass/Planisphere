from szurubooru import config
from workers.runner import run_one
from test_flow import album, upload

API = "/api/gallery"


def test_collection_order_and_public_member_acl(owner, other, guest):
    public = album(owner, "public", visibility="public")
    private = album(owner, "private")
    first = upload(owner, public["id"])["id"]
    hidden = upload(owner, private["id"])["id"]
    second = upload(owner, public["id"])["id"]
    for _ in range(3):
        assert run_one(config.config["data_dir"])
    category = owner.get(API + "/collection-categories").json["items"][0]["id"]
    data = {"name": "精选", "description": "跨相簿", "categoryId": category,
            "visibility": "public", "confirm": True}
    assert owner.post(API + "/collections", json={**data, "confirm": False}).status_code == 400
    created = owner.post(API + "/collections", json=data)
    assert created.status_code == 201, created.json
    collection_id = created.json["id"]
    version = created.json["version"]
    for media_id, after in ((first, None), (hidden, first), (second, hidden)):
        added = owner.post(f"{API}/collections/{collection_id}/media", json={
            "mediaId": media_id, "afterMediaId": after, "version": version, "confirm": True})
        assert added.status_code == 200, added.json
        version = added.json["version"]
    own_ids = [row["media"]["id"] for row in owner.get(
        f"{API}/collections/{collection_id}/media").json["items"]]
    public_rows = guest.get(f"{API}/collections/{collection_id}/media").json["items"]
    public_ids = [row["media"]["id"] for row in public_rows]
    assert own_ids == [first, hidden, second]
    assert public_ids == [first, second]
    assert [(row["position"], row["previousId"], row["nextId"]) for row in public_rows] == [
        (0, None, second), (1, first, None)]
    assert guest.get(f"{API}/collections/{collection_id}").json["visibleCount"] == 2
    public_detail = owner.get(f"{API}/collections/{collection_id}?scope=public").json
    owner_public_rows = owner.get(f"{API}/collections/{collection_id}/media?scope=public").json["items"]
    assert public_detail["visibleCount"] == 2 and public_detail["cover"] == f"{API}/media/{first}/thumb"
    assert public_detail["canEdit"] is False
    assert owner_public_rows == public_rows
    assert owner.get(f"{API}/collections/{collection_id}?scope=mine").json["visibleCount"] == 3
    assert guest.get(f"{API}/collections/{collection_id}?scope=mine").status_code == 401
    assert owner.get(f"{API}/collections/{collection_id}?scope=invalid").status_code == 400
    assert owner.get(f"{API}/collections/{collection_id}/media?scope=public&after={hidden}").status_code == 400
    page = owner.get(f"{API}/collections/{collection_id}/media?scope=public&after={first}&limit=1").json
    assert [(row["media"]["id"], row["previousId"], row["nextId"]) for row in page["items"]] == [
        (second, first, None)]
    assert other.post(f"{API}/collections/{collection_id}/media", json={
        "mediaId": first, "afterMediaId": None, "version": version, "confirm": True}).status_code == 404
    reordered = owner.put(f"{API}/collections/{collection_id}/order", json={
        "version": version, "mediaIds": [second, first, hidden], "confirm": True})
    assert reordered.status_code == 200
    assert [row["media"]["id"] for row in guest.get(
        f"{API}/collections/{collection_id}/media").json["items"]] == [second, first]
    stale = owner.delete(f"{API}/collections/{collection_id}", json={
        "version": version, "confirm": True})
    assert stale.status_code == 409
    updated = owner.patch(f"{API}/collections/{collection_id}", json={
        **data, "description": "新版", "version": reordered.json["version"]})
    assert updated.status_code == 200 and updated.json["description"] == "新版"
    removed = owner.delete(f"{API}/collections/{collection_id}", json={
        "version": updated.json["version"], "confirm": True})
    assert removed.status_code == 200
    assert guest.get(f"{API}/collections/{collection_id}").status_code == 404
    assert owner.get(f"{API}/media/{first}/original").status_code == 200


def test_public_scope_cannot_open_private_collection_as_owner(owner, guest):
    category = owner.get(API + "/collection-categories").json["items"][0]["id"]
    created = owner.post(API + "/collections", json={"name": "私藏", "description": "",
        "categoryId": category, "visibility": "private", "confirm": True}).json
    path = f"{API}/collections/{created['id']}"
    assert owner.get(path).status_code == 200
    assert owner.get(path + "?scope=public").status_code == 404
    assert owner.get(path + "/media?scope=public").status_code == 404
    assert guest.get(path).status_code == 404
