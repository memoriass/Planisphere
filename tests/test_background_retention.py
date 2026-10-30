from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event, current_thread
import os

from szurubooru import config, db
from database.models import BackgroundRemovalJob, Media, now
from app.media import background_model, background_removal as service, background_worker as worker
from app.storage import keys
from routes import background_routes
from workers.runner import run_one
from test_flow import album, upload
from conftest import client

API = '/api/gallery'


def setup_ready(owner, monkeypatch):
    root = album(owner)
    media = upload(owner, root['id'])
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    response = owner.post(f"{API}/media/{media['id']}/background-removal", json={'confirm':True})
    assert response.status_code == 202
    assert worker.run_one()
    return root, media, response.json['jobId']


def test_sliding_expiry_and_saved_file_survives(owner, other, monkeypatch):
    clock = [now()]
    monkeypatch.setattr(service, 'now', lambda: clock[0])
    monkeypatch.setattr(worker, 'now', lambda: clock[0])
    monkeypatch.setattr(background_routes, 'now', lambda: clock[0])
    root, media, jid = setup_ready(owner, monkeypatch)
    endpoint = f'{API}/background-removal/jobs/{jid}'
    initial = db.session.get(BackgroundRemovalJob, jid).expires_at
    assert initial == clock[0] + service.TTL
    clock[0] += timedelta(hours=23)
    assert owner.get(endpoint).status_code == 200
    assert owner.get(f"{API}/media/{media['id']}/background-removal/jobs").status_code == 200
    response = owner.get(endpoint+'/preview'); assert response.status_code == 200; response.close()
    response = owner.head(endpoint+'/download'); assert response.status_code == 200; response.close()
    assert other.get(endpoint+'/download').status_code == 404
    db.session.expire_all()
    assert db.session.get(BackgroundRemovalJob, jid).expires_at == initial
    response = owner.get(endpoint+'/download')
    assert response.status_code == 200
    extended = clock[0] + service.TTL
    assert response.headers['X-Background-Expires-At'] == extended.isoformat()
    response.close()
    saved = owner.post(endpoint+'/save', json={'albumId':root['id'],'confirm':True})
    assert saved.status_code == 200 and saved.json['expiresAt'] == extended.isoformat()
    saved_id = saved.json['mediaId']
    saved_path = keys.original_path(config.config['data_dir'], db.session.get(Media,saved_id).storage_key)
    clock[0] += timedelta(hours=1)
    again = owner.post(endpoint+'/save', json={'albumId':root['id'],'confirm':True})
    assert again.json == saved.json
    assert db.session.get(BackgroundRemovalJob,jid).expires_at == extended
    path = service.output_path(jid)
    os.utime(path, (0, 0))
    monkeypatch.setattr(worker, '_last_sweep', 0)
    assert worker.run_one() is False
    assert path.exists() and saved_path.exists()
    clock[0] = extended + timedelta(seconds=1)
    assert owner.get(endpoint+'/download').status_code == 410
    assert worker.run_one()
    assert not path.exists() and saved_path.exists()
    assert owner.get(endpoint).json['status'] == 'expired'
    assert owner.post(endpoint+'/save', json={'albumId':root['id'],'confirm':True}).json == saved.json


def test_download_and_expiry_cleanup_serialize(app, owner, monkeypatch):
    root, media, jid = setup_ready(owner, monkeypatch)
    initial = now()
    job = db.session.get(BackgroundRemovalJob,jid)
    job.expires_at = initial + timedelta(seconds=1)
    db.session.commit()
    db.session.remove()
    monkeypatch.setattr(background_routes, 'now', lambda: initial)
    monkeypatch.setattr(worker, 'now', lambda: initial + timedelta(seconds=2))
    monkeypatch.setattr(service, 'now', lambda: initial)
    entered, release = Event(), Event()
    real_path = service.output_path
    def gated(value):
        if current_thread().name.startswith('download-test'):
            entered.set()
            assert release.wait(10)
        return real_path(value)
    monkeypatch.setattr(service, 'output_path', gated)
    def download():
        browser = client(app)
        assert browser.post(API+'/login',json={'name':'owner','password':'testing-password'}).status_code == 200
        response = browser.get(f'{API}/background-removal/jobs/{jid}/download')
        result = response.status_code
        response.close()
        return result
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix='download-test') as pool:
        task = pool.submit(download)
        assert entered.wait(10)
        try:
            worker.run_one()
            assert real_path(jid).exists()
        finally:
            release.set()
        assert task.result(timeout=10) == 200
    worker.run_one()
    assert real_path(jid).exists()
    assert db.session.get(BackgroundRemovalJob,jid).expires_at == initial + service.TTL


def test_ready_starts_window_and_missing_file_cannot_renew(owner, monkeypatch):
    root = album(owner)
    media = upload(owner, root['id'])
    assert run_one(config.config['data_dir'])
    moment = now()
    monkeypatch.setattr(service, 'now', lambda: moment)
    monkeypatch.setattr(worker, 'now', lambda: moment + timedelta(hours=5))
    monkeypatch.setattr(background_routes, 'now', lambda: moment + timedelta(hours=5))
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    jid = owner.post(f"{API}/media/{media['id']}/background-removal",json={'confirm':True}).json['jobId']
    assert worker.run_one()
    expires = db.session.get(BackgroundRemovalJob,jid).expires_at
    assert expires == moment + timedelta(hours=5) + service.TTL
    service.output_path(jid).unlink()
    assert owner.get(f'{API}/background-removal/jobs/{jid}/download').status_code == 410
    db.session.expire_all()
    assert db.session.get(BackgroundRemovalJob,jid).expires_at == expires


def test_orphan_files_are_cleaned_without_touching_unrelated_files(owner, monkeypatch):
    # A freshly booted Linux host can have monotonic uptime below five minutes.
    monkeypatch.setattr(worker.time, 'monotonic', lambda: 1.0)
    folder = service.output_path('f' * 32).parent
    folder.mkdir(parents=True, exist_ok=True)
    orphan = folder / (('f' * 32) + '.png')
    partial = folder / (('e' * 32) + '.' + ('a' * 32) + '.tmp')
    unrelated = folder / 'other.png'
    for path in (orphan, partial, unrelated):
        path.write_bytes(b'test')
        os.utime(path, (0,0))
    monkeypatch.setattr(worker, '_last_sweep', 0)
    worker.run_one()
    assert not orphan.exists() and not partial.exists() and unrelated.exists()


def test_save_crossing_expiry_rolls_back(owner, monkeypatch):
    clock = [now()]
    monkeypatch.setattr(service, 'now', lambda: clock[0])
    monkeypatch.setattr(worker, 'now', lambda: clock[0])
    root, media, jid = setup_ready(owner, monkeypatch)
    expires = db.session.get(BackgroundRemovalJob,jid).expires_at
    original_accept = service.media.accept_upload
    def crosses_expiry(*args, before_commit=None, **kwargs):
        def advance(session, item):
            clock[0] = expires + timedelta(seconds=1)
            before_commit(session, item)
        return original_accept(*args, before_commit=advance, **kwargs)
    monkeypatch.setattr(service.media, 'accept_upload', crosses_expiry)
    response = owner.post(f'{API}/background-removal/jobs/{jid}/save',
                          json={'albumId':root['id'],'confirm':True})
    assert response.status_code == 410
    assert len(owner.get(f"{API}/albums/{root['id']}/media?scope=mine").json['items']) == 1
    db.session.expire_all()
    job = db.session.get(BackgroundRemovalJob,jid)
    assert job.saved_media_id is None and job.expires_at == expires
