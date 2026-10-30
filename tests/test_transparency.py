from io import BytesIO
from pathlib import Path

import sqlalchemy as sa
from PIL import Image

from szurubooru import config, db
from app.media.alpha_backfill import run_one as run_backfill
from database.models import Media
from app.media.transparency import TRANSPARENCY_DEFAULTS, analyze_file
from workers.runner import run_one
from test_flow import album, update, upload

API = "/api/gallery"


def test_fully_opaque_animation_is_known_opaque(tmp_path):
    path = tmp_path / "motion.gif"
    Image.new("RGB", (8, 8), "white").save(path, save_all=True,
        append_images=[Image.new("RGB", (8, 8), "black")], duration=100, loop=0)
    result = analyze_file(path)
    assert result["animated"] is True and result["has_alpha"] is False and result['alpha_state'] == 'known'
    assert len(result["sha256"]) == 64


def image_upload(owner, album_id, mode, color, name):
    stream = BytesIO()
    Image.new(mode, (30, 30), color).save(stream, "PNG")
    stream.seek(0)
    result = owner.post(f"{API}/albums/{album_id}/media", data={"file": (stream, name)})
    assert result.status_code == 201, result.json
    return result.json["id"]


def test_transparency_site_and_user_preferences(owner, other, guest):
    assert guest.get(API + "/site").json["transparency"] == TRANSPARENCY_DEFAULTS
    assert guest.get(API + "/me/transparency-preferences").status_code == 401
    assert other.get(API + "/admin/settings/transparency").status_code == 403
    initial = owner.get(API + "/admin/settings/transparency").json
    assert initial == {"version": 1, "values": TRANSPARENCY_DEFAULTS}
    values = {**initial["values"], "mode": "dark", "thumbnails": True}
    assert owner.patch(API + "/admin/settings/transparency", json={"version": 1, "values": values}).status_code == 400
    changed = owner.patch(API + "/admin/settings/transparency", json={
        "version": 1, "values": values, "confirm": True})
    assert changed.status_code == 200, changed.json
    assert changed.json["version"] == 2
    assert owner.patch(API + "/admin/settings/transparency", json={
        "version": 1, "values": values, "confirm": True}).status_code == 409
    assert other.get(API + "/me/transparency-preferences").json["source"] == "site"
    own = other.patch(API + "/me/transparency-preferences", json={
        "version": 0, "values": {**values, "mode": "custom", "color": "#ABCDEF"}, "confirm": True})
    assert own.status_code == 200, own.json
    assert own.json["values"]["color"] == "#abcdef"
    assert owner.get(API + "/me/transparency-preferences").json["source"] == "site"
    assert other.delete(API + "/me/transparency-preferences", json={
        "version": own.json["version"], "confirm": True}).json["source"] == "site"


def test_alpha_analysis_search_and_confirmed_backfill(owner, other, guest):
    root = album(owner, visibility="public")
    translucent = upload(owner, root["id"])["id"]
    opaque = image_upload(owner, root["id"], "RGB", (100, 120, 140), "opaque.png")
    assert owner.get(f"{API}/albums/{root['id']}/media").json["items"][0]["hasAlpha"] is None
    assert run_one(config.config["data_dir"])
    assert run_one(config.config["data_dir"])
    assert db.session.get(Media, translucent).has_alpha is True
    assert db.session.get(Media, opaque).has_alpha is False
    assert len(db.session.get(Media, translucent).sha256) == 64
    true_ids = [item["id"] for item in guest.get(API + "/explore?hasAlpha=true").json["items"]]
    false_ids = [item["id"] for item in guest.get(API + "/explore?q=-has:alpha").json["items"]]
    assert translucent in true_ids and opaque not in true_ids
    assert opaque in false_ids and translucent not in false_ids
    assert guest.get(API + "/explore?hasAlpha=maybe").status_code == 400
    media = db.session.get(Media, translucent)
    media.has_alpha = None
    media.alpha_state = 'unprocessed'
    db.session.commit()
    assert translucent not in [item["id"] for item in guest.get(API + "/explore?q=has:alpha").json["items"]]
    assert other.post(API + "/me/alpha-backfill/preview", json={"limit": 10}).json["mediaCount"] == 0
    preview = owner.post(API + "/me/alpha-backfill/preview", json={"limit": 10}).json
    assert preview["mediaIds"] == [translucent]
    assert owner.post(API + "/me/alpha-backfill", json={"previewId": preview["previewId"]}).status_code == 400
    created = owner.post(API + "/me/alpha-backfill", json={
        "previewId": preview["previewId"], "confirm": True})
    assert created.status_code == 201, created.json
    assert created.json["total"] == 1 and created.json["jobId"]
    assert owner.post(API + "/me/alpha-backfill", json={
        "previewId": preview["previewId"], "confirm": True}).status_code == 409
    assert run_backfill(config.config["data_dir"])
    db.session.expire_all()
    assert db.session.get(Media, translucent).has_alpha is True
    assert owner.get(API + "/me/alpha-backfill/jobs").json["items"][0]["status"] == "completed"
    assert owner.get(f"{API}/me/alpha-backfill/jobs/{created.json['jobId']}").json["errors"] == []
    assert other.post(f"{API}/me/alpha-backfill/jobs/{created.json['jobId']}/cancel", json={"confirm": True}).status_code == 404


def test_backfill_failure_is_visible_and_jobs_paginate(owner):
    root = album(owner)
    media_id = upload(owner, root["id"])["id"]
    assert run_one(config.config["data_dir"])
    item = db.session.get(Media, media_id)
    item.has_alpha = None
    item.alpha_state = 'unprocessed'
    from app.storage.keys import original_path
    path = original_path(config.config["data_dir"], item.storage_key)
    original = path.read_bytes()
    path.write_bytes(b"invalid image")
    db.session.commit()
    preview = owner.post(API + "/me/alpha-backfill/preview", json={"limit": 1}).json
    job = owner.post(API + "/me/alpha-backfill", json={
        "previewId": preview["previewId"], "confirm": True}).json
    assert run_backfill(config.config["data_dir"])
    detail = owner.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}").json
    assert detail["status"] == "partial" and detail["failed"] == 1
    assert detail["errors"][0]["mediaId"] == media_id
    assert db.session.get(Media, media_id).has_alpha is None
    assert db.session.get(Media, media_id).alpha_state == 'failed'
    empty = owner.post(API + "/me/alpha-backfill/preview", json={"limit": 1}).json
    another = owner.post(API + "/me/alpha-backfill", json={
        "previewId": empty["previewId"], "confirm": True}).json
    first_page = owner.get(API + "/me/alpha-backfill/jobs?limit=1").json
    assert first_page["items"][0]["id"] == another["jobId"]
    assert first_page["next"] == another["jobId"]
    second_page = owner.get(API + "/me/alpha-backfill/jobs", query_string={
        "limit": 1, "after": first_page["next"]}).json
    assert second_page["items"][0]["id"] == job["jobId"]
    assert owner.post(API + '/me/alpha-backfill/preview', json={'limit': 1}).json['mediaCount'] == 0
    path.write_bytes(original)
    retry = owner.post(API + '/me/alpha-backfill/preview', json={
        'limit': 1, 'mediaId': media_id, 'includeFailed': True}).json
    assert retry['mediaIds'] == [media_id]
    retried = owner.post(API + '/me/alpha-backfill', json={'previewId': retry['previewId'], 'confirm': True}).json
    assert run_backfill(config.config['data_dir'])
    assert owner.get(f"{API}/me/alpha-backfill/jobs/{retried['jobId']}").json['completed'] == 1


def test_original_size_sparse_alpha_in_later_apng_frame(tmp_path):
    from app.media.variants import render
    path = tmp_path / 'sparse.png'
    first = Image.new('RGBA', (6000, 6000), (80, 120, 140, 255))
    second = first.copy()
    second.putpixel((3001, 3001), (80, 120, 140, 0))
    first.save(path, save_all=True, append_images=[second], duration=[100, 100], loop=0,
               disposal=[0, 0], blend=[0, 0], compress_level=1)
    first.close()
    second.close()
    with Image.open(path) as source:
        source.seek(1)
        assert source.convert('RGBA').getchannel('A').getextrema()[0] == 0
    result = analyze_file(path)
    assert result['has_alpha'] is True and result['alpha_state'] == 'known'
    folder = tmp_path / 'variants'
    folder.mkdir()
    analysis, animation, _, _ = render(path, folder, 320, 320, 85, {'enabled': False})
    assert animation == 'ready'
    assert analysis['has_alpha'] is True and analysis['alpha_state'] == 'known'


def test_unknown_animation_is_reported_and_explicitly_retryable(owner, monkeypatch):
    import app.media.transparency as transparency
    root = album(owner)
    stream = BytesIO()
    Image.new('RGB', (20, 20), 'white').save(stream, format='GIF', save_all=True,
        append_images=[Image.new('RGB', (20, 20), 'black')], duration=100, loop=0)
    stream.seek(0)
    response = owner.post(f"{API}/albums/{root['id']}/media", data={'file': (stream, 'opaque.gif')})
    assert response.status_code == 201
    media_id = response.json['id']
    monkeypatch.setattr(transparency, 'MAX_DECODED_PIXELS', 1)
    assert run_one(config.config['data_dir'])
    item = db.session.get(Media, media_id)
    assert item.has_alpha is None and item.alpha_state == 'unknown' and item.alpha_error
    assert owner.post(API + '/me/alpha-backfill/preview', json={'limit': 10}).json['mediaCount'] == 0
    retry = owner.post(API + '/me/alpha-backfill/preview', json={'limit': 10, 'includeUnknown': True}).json
    assert retry['mediaIds'] == [media_id] and retry['scopeCounts']['unknown'] == 1
    job = owner.post(API + '/me/alpha-backfill', json={'previewId': retry['previewId'], 'confirm': True}).json
    assert run_backfill(config.config['data_dir'])
    detail = owner.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}").json
    assert detail['status'] == 'partial' and detail['unknown'] == 1 and detail['completed'] == 0
    assert owner.post(API + '/me/alpha-backfill/preview', json={'limit': 10}).json['mediaCount'] == 0
    monkeypatch.setattr(transparency, 'MAX_DECODED_PIXELS', 120_000_000)
    retry = owner.post(API + '/me/alpha-backfill/preview', json={'limit': 10, 'includeUnknown': True}).json
    job = owner.post(API + '/me/alpha-backfill', json={'previewId': retry['previewId'], 'confirm': True}).json
    assert run_backfill(config.config['data_dir'])
    item = db.session.get(Media, media_id)
    assert item.has_alpha is False and item.alpha_state == 'known'
    assert owner.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}").json['completed'] == 1


def test_scoped_cursor_skips_unknown_and_advances_past_500(owner, other):
    root = album(owner, 'scope')
    child = album(owner, 'child', parent=root['id'])
    unrelated = album(owner, 'other branch')
    foreign = album(other, 'other owner')
    owner_id = owner.get(API + '/session').json['user']['id']
    with db._engine.begin() as connection:
        connection.execute(sa.text('''
            WITH inserted AS (
              INSERT INTO post (user_id,version,creation_time,safety,type,checksum,"mime-type")
              SELECT :owner,1,now(),'safe','image',md5(n::text),'image/png'
              FROM generate_series(1,503) AS n RETURNING id
            ) INSERT INTO gallery_media
              (post_id,album_id,storage_location_id,filename,storage_key,status,attempts,created_at,mime,alpha_state)
              SELECT id,:album,1,'synthetic.png',md5(id::text),'ready',0,now(),'image/png',
                     CASE WHEN row_number() OVER (ORDER BY id)=1 THEN 'unknown' ELSE 'unprocessed' END
              FROM inserted
        '''), {'owner': owner_id, 'album': child['id']})
    first = owner.post(API + '/me/alpha-backfill/preview', json={'limit': 500, 'albumId': root['id']}).json
    assert first['mediaCount'] == 500 and first['scopeCounts']['unknown'] == 1
    assert first['scopeCounts']['unprocessed'] == 502 and first['nextAfter'] == first['mediaIds'][-1]
    job = owner.post(API + '/me/alpha-backfill', json={'previewId': first['previewId'], 'confirm': True}).json
    persisted = owner.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}").json
    assert persisted['albumId'] == root['id'] and persisted['nextAfter'] == first['nextAfter']
    assert persisted['batchLimit'] == 500 and persisted['scopeCountsAtPreview'] == first['scopeCounts']
    page = owner.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}/items?limit=1").json
    assert page['items'][0]['mediaId'] == first['mediaIds'][0] and page['next'] == first['mediaIds'][0]
    assert other.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}/items").status_code == 404
    second = owner.post(API + '/me/alpha-backfill/preview', json={
        'limit': 500, 'albumId': root['id'], 'after': first['nextAfter']}).json
    assert second['mediaCount'] == 2 and second['nextAfter'] is None
    assert not set(first['mediaIds']) & set(second['mediaIds'])
    explicit = owner.post(API + '/me/alpha-backfill/preview', json={
        'limit': 1, 'albumId': root['id'], 'includeUnknown': True}).json
    assert explicit['mediaIds'][0] < first['mediaIds'][0]
    assert other.post(API + '/me/alpha-backfill/preview', json={'limit': 10, 'albumId': root['id']}).status_code == 404
    assert owner.post(API + '/me/alpha-backfill/preview', json={'limit': 10, 'albumId': foreign['id']}).status_code == 404
    assert owner.post(API + '/me/alpha-backfill/preview', json={'limit': 10, 'albumId': unrelated['id']}).json['mediaCount'] == 0


def test_backfill_rechecks_confirmed_subtree_before_processing(owner):
    root = album(owner, 'source root')
    child = album(owner, 'child', parent=root['id'])
    destination = album(owner, 'other root')
    media_id = upload(owner, child['id'])['id']
    assert run_one(config.config['data_dir'])
    item = db.session.get(Media, media_id)
    item.has_alpha, item.alpha_state = None, 'unprocessed'
    db.session.commit()
    preview = owner.post(API + '/me/alpha-backfill/preview', json={'limit': 1, 'albumId': root['id']}).json
    job = owner.post(API + '/me/alpha-backfill', json={'previewId': preview['previewId'], 'confirm': True}).json
    assert update(owner, child, parentId=destination['id']).status_code == 200
    assert run_backfill(config.config['data_dir'])
    detail = owner.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}").json
    assert detail['status'] == 'partial' and detail['cancelled'] == 1 and detail['completed'] == 0
    rows = owner.get(f"{API}/me/alpha-backfill/jobs/{job['jobId']}/items?status=cancelled").json['items']
    assert rows[0]['mediaId'] == media_id and rows[0]['error']
    assert db.session.get(Media, media_id).alpha_state == 'unprocessed'


def test_cancelled_backfill_can_resume_confirmed_scope(owner, guest):
    assert guest.get(API + '/site').json['alphaBackfillCapabilities']['version'] == 2
    root = album(owner, 'resume scope')
    ids = [upload(owner, root['id'], name=f'{index}.png')['id'] for index in range(2)]
    assert run_one(config.config['data_dir']) and run_one(config.config['data_dir'])
    db.session.execute(sa.update(Media).where(Media.post_id.in_(ids)).values(has_alpha=None, alpha_state='unprocessed'))
    db.session.commit()
    preview = owner.post(API + '/me/alpha-backfill/preview', json={'limit': 2, 'albumId': root['id']}).json
    job = owner.post(API + '/me/alpha-backfill', json={'previewId': preview['previewId'], 'confirm': True}).json
    job_id = job['jobId']
    assert owner.post(f'{API}/me/alpha-backfill/jobs/{job_id}/cancel', json={'confirm': True}).json['status'] == 'cancelled'
    assert not run_backfill(config.config['data_dir'])
    response = owner.post(f'{API}/me/alpha-backfill/jobs/{job_id}/resume', json={'confirm': True})
    assert response.status_code == 200 and response.json['pending'] == 2
    assert run_backfill(config.config['data_dir']) and run_backfill(config.config['data_dir'])
    assert owner.get(f'{API}/me/alpha-backfill/jobs/{job_id}').json['completed'] == 2
