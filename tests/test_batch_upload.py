from io import BytesIO

from PIL import Image

from test_flow import API, album


def png():
    stream = BytesIO()
    Image.new("RGB", (20, 30), "blue").save(stream, "PNG")
    return stream.getvalue()


def files(*content):
    return [(BytesIO(data), f"image-{index}.png") for index, data in enumerate(content)]


def test_server_batch_limits_and_per_file_results(owner, other, guest):
    root = album(owner)
    url = f"{API}/albums/{root['id']}/media/batch"
    settings_url = API + "/admin/settings/upload"
    current = owner.get(settings_url).json
    values = {**current["values"], "maxBatchFiles": 2, "maxBatchBytes": 1024**2}
    saved = owner.patch(settings_url, json={"version": current["version"], "values": values})
    assert saved.status_code == 200, saved.json
    assert guest.post(url, data={"confirm": "true", "files": files(png())}).status_code == 401
    assert other.post(url, data={"confirm": "true", "files": files(png())}).status_code == 404
    assert owner.post(url, data={"files": files(png())}).status_code == 400
    assert owner.post(url, data={"confirm": "true", "files": files(png(), png(), png())}).status_code == 413
    assert owner.post(url, data={"confirm": "true", "files": files(b"x" * (1024**2 + 1))}).status_code == 413
    assert owner.get(f"{API}/albums/{root['id']}/media").json["items"] == []
    partial = owner.post(url, data={"confirm": "true", "files": files(png(), b"bad")})
    assert partial.status_code == 207, partial.json
    assert partial.json["created"] == partial.json["failed"] == 1
    assert [item["status"] for item in partial.json["results"]] == [201, 400]
    duplicate = owner.post(url, data={"confirm": "true", "files": files(png())})
    assert duplicate.status_code == 207 and duplicate.json["results"][0]["error"] == "duplicate"
    keep = owner.post(url, data={
        "confirm": "true", "duplicateAction": "keep", "files": files(png(), png())})
    assert keep.status_code == 207 and keep.json["created"] == 2
    assert len(owner.get(f"{API}/albums/{root['id']}/media").json["items"]) == 3
