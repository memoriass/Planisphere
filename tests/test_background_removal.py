from io import BytesIO
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from PIL import Image
from szurubooru import config, db
from database.models import BackgroundRemovalJob, Media, now
from app.media import background_model, background_removal, background_worker
from app.storage import keys, storage
from workers.runner import run_one
from test_flow import album, update, upload
from conftest import client

API = '/api/gallery'


def test_private_result_save_and_idempotence(owner, other, guest, monkeypatch):
    root = album(owner)
    child = album(owner, 'nested', root['id'])
    public = album(owner, 'public', visibility='public')
    picture = upload(owner, root['id'])
    assert run_one(config.config['data_dir'])
    before = owner.get(f"{API}/media/{picture['id']}/original").data
    monkeypatch.setattr(background_model, 'status', lambda: {'available': True, 'model': 'test', 'reason': None})
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    assert other.post(f"{API}/media/{picture['id']}/background-removal", json={'confirm': True}).status_code == 404
    assert guest.post(f"{API}/media/{picture['id']}/background-removal", json={'confirm': True}).status_code == 401
    assert owner.post(f"{API}/media/{picture['id']}/background-removal", json={}).status_code == 400
    response = owner.post(f"{API}/media/{picture['id']}/background-removal", json={'confirm': True})
    assert response.status_code == 202, response.json
    jid = response.json['jobId']
    path = f'{API}/background-removal/jobs/{jid}'
    discovered = owner.get(f"{API}/media/{picture['id']}/background-removal/jobs")
    assert discovered.status_code == 200 and discovered.json['items'][0]['id'] == jid
    assert other.get(f"{API}/media/{picture['id']}/background-removal/jobs").status_code == 404
    assert owner.get(path + '/preview').status_code == 409
    assert background_worker.run_one()
    assert owner.get(path).json['status'] == 'ready'
    for route in ('', '/preview', '/download'):
        assert other.get(path + route).status_code == 404
        assert guest.get(path + route).status_code == 401
    result = owner.get(path + '/preview')
    assert result.status_code == 200 and result.mimetype == 'image/png'
    assert Image.open(BytesIO(result.data)).getpixel((0, 0))[3] == 100
    assert 'attachment' in owner.get(path + '/download').headers['Content-Disposition']
    assert owner.post(path + '/save', json={'albumId':public['id'],'confirm':True}).status_code == 400
    assert owner.post(path + '/save', json={'albumId':child['id']}).status_code == 400
    settings_url = API + '/admin/settings/upload'
    settings = owner.get(settings_url).json
    change = owner.patch(settings_url, json={'version':settings['version'],
        'values':{**settings['values'],'allowedFormats':['JPEG']}})
    assert change.status_code == 200
    assert owner.post(path + '/save', json={'albumId':child['id'],'confirm':True}).status_code == 400
    assert owner.get(path).json['savedMediaId'] is None
    assert owner.patch(settings_url, json={'version':change.json['version'],'values':settings['values']}).status_code == 200
    saved = owner.post(path + '/save', json={'albumId':child['id'],'confirm':True})
    assert saved.status_code == 200, saved.json
    same = owner.post(path + '/save', json={'albumId':child['id'],'confirm':True})
    assert same.json == saved.json
    assert db.session.get(Media, saved.json['mediaId']).album_id == child['id']
    saved_media = db.session.get(Media, saved.json['mediaId'])
    assert storage.media_location(db.session, saved_media)['kind'] == 'local'
    assert keys.original_path(config.config['data_dir'], saved_media.storage_key).read_bytes() == result.data
    assert owner.get(f"{API}/media/{picture['id']}/original").data == before
    assert owner.post(path + '/save', json={'albumId':root['id'],'confirm':True}).status_code == 409


def test_animation_expiry_and_unavailable(owner, monkeypatch):
    root = album(owner)
    b = BytesIO()
    Image.new('RGB',(16,16),'red').save(b,format='GIF',save_all=True,
        append_images=[Image.new('RGB',(16,16),'blue')],duration=100,loop=0)
    b.seek(0)
    uploaded = owner.post(f"{API}/albums/{root['id']}/media",data={'file':(b,'animated.gif')}).json
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    assert owner.post(f"{API}/media/{uploaded['id']}/background-removal",json={'confirm':True}).status_code == 400
    still = upload(owner,root['id'])
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':False,'model':'test','reason':'not installed'})
    assert owner.post(f"{API}/media/{still['id']}/background-removal",json={'confirm':True}).status_code == 503
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    job = owner.post(f"{API}/media/{still['id']}/background-removal",json={'confirm':True}).json['jobId']
    db.session.get(BackgroundRemovalJob,job).expires_at=now()-timedelta(seconds=1)
    db.session.commit()
    assert owner.get(f'{API}/background-removal/jobs/{job}').json['status']=='expired'
    assert owner.get(f'{API}/background-removal/jobs/{job}/preview').status_code == 410


def test_public_source_other_account_and_quota(owner, other, monkeypatch):
    public = album(owner, 'public-source', visibility='public')
    target = album(other, 'private-destination')
    picture = upload(owner, public['id'])
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    job = other.post(f"{API}/media/{picture['id']}/background-removal",json={'confirm':True}).json['jobId']
    assert background_worker.run_one()
    endpoint = f'{API}/background-removal/jobs/{job}'
    assert owner.get(endpoint+'/preview').status_code == 404
    other_id = other.get(API+'/session').json['user']['id']
    response = owner.patch(f'{API}/admin/users/{other_id}',json={'quotaBytes':0})
    assert response.status_code == 200, response.json
    denied = other.post(endpoint+'/save',json={'albumId':target['id'],'confirm':True})
    assert denied.status_code == 409 and '配额' in denied.json['error']
    assert other.get(endpoint).json['savedMediaId'] is None
    response = owner.patch(f'{API}/admin/users/{other_id}',json={'quotaBytes':None})
    assert response.status_code == 200, response.json
    saved = other.post(endpoint+'/save',json={'albumId':target['id'],'confirm':True})
    assert saved.status_code == 200, saved.json
    assert db.session.get(Media, saved.json['mediaId']).album_id == target['id']


def test_failed_processing_and_expired_file_cleanup(owner, monkeypatch):
    root = album(owner)
    picture = upload(owner,root['id'])
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    def fail(image):
        raise RuntimeError('decoder error')
    monkeypatch.setattr(background_model, 'remove_background', fail)
    job = owner.post(f"{API}/media/{picture['id']}/background-removal",json={'confirm':True}).json['jobId']
    assert background_worker.run_one()
    assert owner.get(f'{API}/background-removal/jobs/{job}').json['status']=='failed'
    assert not background_removal.output_path(job).exists()
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    job = owner.post(f"{API}/media/{picture['id']}/background-removal",json={'confirm':True}).json['jobId']
    assert background_worker.run_one()
    path=background_removal.output_path(job)
    assert path.is_file()
    db.session.get(BackgroundRemovalJob,job).expires_at=now()-timedelta(seconds=1)
    db.session.commit()
    assert background_worker.run_one()
    assert not path.exists()


def test_source_acl_revocation_blocks_background_result(owner, other, monkeypatch):
    root = album(owner, 'public-source', visibility='public')
    picture = upload(owner, root['id'])
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    job = other.post(f"{API}/media/{picture['id']}/background-removal",json={'confirm':True}).json['jobId']
    assert update(owner,root,visibility='private').status_code == 200
    assert background_worker.run_one()
    assert db.session.get(BackgroundRemovalJob,job).status == 'failed'
    assert other.get(f'{API}/background-removal/jobs/{job}').status_code == 404
    assert not background_removal.output_path(job).exists()


def test_ready_result_is_revoked_with_source_acl(owner, other, monkeypatch):
    root = album(owner, 'public-source', visibility='public')
    target = album(other, 'private-target')
    picture = upload(owner, root['id'])
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    job = other.post(f"{API}/media/{picture['id']}/background-removal",json={'confirm':True}).json['jobId']
    assert background_worker.run_one()
    endpoint = f'{API}/background-removal/jobs/{job}'
    assert other.get(endpoint+'/preview').status_code == 200
    assert update(owner,root,visibility='private').status_code == 200
    for suffix in ('','/preview','/download'):
        assert other.get(endpoint+suffix).status_code == 404
    assert other.post(endpoint+'/save',json={'albumId':target['id'],'confirm':True}).status_code == 404
    assert other.get(f"{API}/media/{picture['id']}/background-removal/jobs").status_code == 404


def test_concurrent_confirmations_create_one_media(app, owner, monkeypatch):
    root = album(owner)
    picture = upload(owner, root['id'])
    assert run_one(config.config['data_dir'])
    monkeypatch.setattr(background_model, 'status', lambda: {'available':True,'model':'test','reason':None})
    monkeypatch.setattr(background_model, 'remove_background', lambda image: image.convert('RGBA'))
    job = owner.post(f"{API}/media/{picture['id']}/background-removal",json={'confirm':True}).json['jobId']
    assert background_worker.run_one()
    barrier = Barrier(2)
    def submit():
        browser = client(app)
        assert browser.post(API+'/login',json={'name':'owner','password':'testing-password'}).status_code == 200
        barrier.wait(timeout=10)
        response = browser.post(f'{API}/background-removal/jobs/{job}/save',
                                json={'albumId':root['id'],'confirm':True})
        return response.status_code, response.json
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit) for _ in range(2)]
        results = [future.result(timeout=30) for future in futures]
    assert results[0][0] == results[1][0] == 200
    assert results[0][1] == results[1][1]
    assert len(owner.get(f"{API}/albums/{root['id']}/media?scope=mine").json['items']) == 2
