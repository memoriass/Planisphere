from pathlib import Path
from io import BytesIO
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

import boto3
from moto.server import ThreadedMotoServer

from szurubooru import config, db
from database.models import Media
from workers.runner import run_one
from test_flow import API, album, upload, update
from test_groups import picture
from config.paths import temp_dir


def test_s3_failed_commit_removes_new_object_and_staging(owner, monkeypatch):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        endpoint = f'http://{host}:{port}'
        bucket = 'failed-upload-test'
        s3 = boto3.client('s3', endpoint_url=endpoint, region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket=bucket)
        url = API + '/admin/storage'
        created = owner.post(url + '/locations', json={
            'name': 'failure target', 'endpointUrl': endpoint, 'region': 'us-east-1',
            'bucket': bucket, 'prefix': 'photos', 'accessKey': 'local', 'secretKey': 'local'})
        assert created.status_code == 201, created.json
        location_id = created.json['id']
        assert owner.post(f'{url}/locations/{location_id}/test', json={}).status_code == 200
        initial = owner.get(url).json
        assert owner.patch(url, json={
            'version': initial['version'], 'defaultLocationId': location_id}).status_code == 200
        root = album(owner)
        before = owner.get(API + '/me').json['usedBytes']
        with monkeypatch.context() as patch:
            patch.setattr(Session, 'commit', lambda _session: (_ for _ in ()).throw(
                OperationalError('simulated', None, Exception('unavailable'))))
            response = owner.post(f'{API}/albums/{root["id"]}/media', data={
                'file': (BytesIO(picture()), 'remote.png')})
            assert response.status_code == 503
        assert owner.get(API + '/me').json['usedBytes'] == before
        assert not s3.list_objects_v2(Bucket=bucket, Prefix='photos/').get('Contents')
        assert not list((temp_dir() / 'uploads').glob('*'))
    finally:
        server.stop()


def edit_values(item, **changes):
    fields = ('name', 'description', 'capacityBytes', 'enabled', 'endpointUrl',
              'region', 'bucket', 'prefix', 'accessKey')
    return {**{field: item[field] for field in fields}, **changes}


def test_local_s3_private_upload_variants_and_default_switch(owner, guest):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        endpoint = f'http://{host}:{port}'
        s3 = boto3.client('s3', endpoint_url=endpoint, region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket='gallery-test')
        settings_url = API + '/admin/storage'
        initial = owner.get(settings_url).json
        assert initial['defaultLocationId'] == 1
        assert guest.get(settings_url).status_code == 401
        created = owner.post(settings_url + '/locations', json={
            'name': 'local s3 test', 'endpointUrl': endpoint, 'region': 'us-east-1',
            'bucket': 'gallery-test', 'prefix': 'photos',
            'accessKey': 'local', 'secretKey': 'local-secret'})
        assert created.status_code == 201, created.json
        location_id = created.json['id']
        assert created.json['hasSecret'] is True and 'secretKey' not in str(created.json)
        assert owner.patch(settings_url, json={'version': initial['version'],
                                                'defaultLocationId': location_id}).status_code == 400
        checked = owner.post(f'{settings_url}/locations/{location_id}/test', json={})
        assert checked.status_code == 200 and checked.json['lastTestedAt']
        switched = owner.patch(settings_url, json={'version': initial['version'],
                                                    'defaultLocationId': location_id})
        assert switched.status_code == 200 and switched.json['defaultLocationId'] == location_id

        root = album(owner)
        remote = upload(owner, root['id'])
        assert run_one(config.config['data_dir'])
        item = db.session.get(Media, remote['id'])
        assert item.storage_location_id == location_id and item.status == 'ready'
        key, variant = item.storage_key, item.variant_key
        db.session.remove()
        from app.storage import keys
        assert not keys.original_path(config.config['data_dir'], key).exists()
        objects = s3.list_objects_v2(Bucket='gallery-test', Prefix='photos/')['Contents']
        assert {row['Key'] for row in objects} == {
            f'photos/{keys.original_key(key)}', f'photos/{keys.variant_key(variant, "thumb")}',
            f'photos/{keys.variant_key(variant, "preview")}' }
        for name in ('original', 'thumb', 'preview'):
            url = f'{API}/media/{remote["id"]}/{name}'
            assert guest.get(url).status_code == 404
            response = owner.get(url)
            assert response.status_code == 200 and response.data
            if name == 'original':
                assert 'no-store' in response.headers['Cache-Control']
            else:
                assert response.headers['Cache-Control'] == 'private, no-cache, must-revalidate'
                cached = owner.get(url, headers={'If-None-Match': response.headers['ETag']})
                assert cached.status_code == 304 and not cached.data
                head = owner.head(url)
                assert head.status_code == 200 and not head.data and int(head.headers['Content-Length']) > 0
                assert owner.head(url, headers={'If-None-Match': head.headers['ETag']}).status_code == 304

        root = update(owner, root, visibility='public').json
        public_thumb = guest.get(f'{API}/media/{remote["id"]}/thumb')
        assert public_thumb.status_code == 200
        root = update(owner, root, visibility='private').json
        denied = guest.get(f'{API}/media/{remote["id"]}/thumb',
                           headers={'If-None-Match': public_thumb.headers['ETag']})
        assert denied.status_code == 404 and 'no-store' in denied.headers['Cache-Control']

        impact = owner.get(f'{settings_url}/locations/{location_id}/impact').json
        assert impact['mediaCount'] == 1 and impact['usedBytes'] > 0
        assert impact['canDelete'] is False and impact['isSiteDefault'] is True
        capped = owner.patch(f'{settings_url}/locations/{location_id}', json={
            'version': checked.json['version'],
            'values': edit_values(checked.json, description='demo strategy',
                                  capacityBytes=impact['usedBytes'])})
        assert capped.status_code == 200, capped.json
        denied = owner.post(f'{API}/albums/{root["id"]}/media', data={
            'file': (BytesIO(picture()), 'next.png')})
        assert denied.status_code == 409
        assert '存储位置的原图容量' in denied.json['error']
        assert owner.patch(f'{settings_url}/locations/{location_id}', json={
            'version': capped.json['version'],
            'values': edit_values(capped.json, bucket='different-bucket', enabled=False)}).status_code == 409
        uncapped = owner.patch(f'{settings_url}/locations/{location_id}', json={
            'version': capped.json['version'],
            'values': edit_values(capped.json, capacityBytes=None)})
        assert uncapped.status_code == 200

        back = owner.patch(settings_url, json={'version': switched.json['version'], 'defaultLocationId': 1})
        assert back.status_code == 200
        local = upload(owner, root['id'])
        local_item = db.session.get(Media, local['id'])
        assert local_item.storage_location_id == 1
        assert keys.original_path(config.config['data_dir'], local_item.storage_key).is_file()
        db.session.remove()
        assert owner.get(f'{API}/media/{remote["id"]}/original').status_code == 200
        user_id = owner.get(API + '/session').json['user']['id']
        assigned = owner.patch(f'{API}/admin/users/{user_id}', json={'storageLocationId': location_id})
        assert assigned.status_code == 200 and assigned.json['user']['storageLocationId'] == location_id
        overridden = upload(owner, root['id'])
        assert db.session.get(Media, overridden['id']).storage_location_id == location_id
        db.session.remove()
        assert owner.patch(f'{API}/admin/users/{user_id}', json={'storageLocationId': None}).status_code == 200
        group_values = {'name': 'S3 scoped', 'quotaMode': 'inherit', 'quotaBytes': None,
                        'maxUploadBytes': None, 'maxConcurrentUploads': None,
                        'uploadRateLimits': {'minute': None, 'hour': None, 'day': None,
                                             'week': None, 'month': None},
                        'allowedFormats': ['JPEG', 'PNG', 'WEBP', 'GIF'],
                        'storageLocationIds': [1], 'defaultStorageLocationId': 1}
        group = owner.post(API + '/admin/groups', json=group_values).json
        assert owner.patch(f'{API}/admin/users/{user_id}', json={'groupId': group['id']}).status_code == 200
        assert owner.patch(f'{API}/admin/users/{user_id}', json={
            'storageLocationId': location_id}).status_code == 400
        expanded = owner.patch(f'{API}/admin/groups/{group["id"]}', json={
            'version': group['version'], 'values': {**group_values,
                                                    'storageLocationIds': [1, location_id]}})
        assert expanded.status_code == 200
        assert owner.patch(f'{API}/admin/users/{user_id}', json={
            'storageLocationId': location_id}).status_code == 200
        assert owner.patch(f'{API}/admin/users/{user_id}', json={
            'storageLocationId': None}).status_code == 200
        preference_values = {'defaultAlbumId': root['id'], 'defaultStorageLocationId': location_id,
                             'defaultVisibility': None, 'pasteMode': 'wait',
                             'clearPreviewAfterUpload': False}
        saved_preference = owner.patch(API + '/me/upload-preferences', json={
            'version': 0, 'values': preference_values})
        assert saved_preference.status_code == 200, saved_preference.json
        preferred = upload(owner, root['id'])
        assert db.session.get(Media, preferred['id']).storage_location_id == location_id
        restricted = owner.patch(f'{API}/admin/groups/{group["id"]}', json={
            'version': expanded.json['version'], 'values': group_values})
        assert restricted.status_code == 200
        fallback = owner.get(API + '/me/upload-preferences').json
        assert fallback['invalidFields'] == ['defaultStorageLocationId']
        assert fallback['effective']['defaultStorageLocationId'] == 1
        assert [entry['id'] for entry in fallback['availableStorageLocations']] == [1]
        local_again = upload(owner, root['id'])
        assert db.session.get(Media, local_again['id']).storage_location_id == 1
        disabled = owner.patch(f'{settings_url}/locations/{location_id}', json={
            'version': uncapped.json['version'],
            'values': edit_values(uncapped.json, enabled=False)})
        assert disabled.status_code == 200, disabled.json
        assert owner.get(f'{API}/media/{remote["id"]}/original').status_code == 200
        assert owner.get(API + '/me/upload-preferences').json['effective']['defaultStorageLocationId'] == 1
        assert owner.delete(f'{settings_url}/locations/{location_id}', json={
            'version': disabled.json['version'], 'confirm': True}).status_code == 409
    finally:
        server.stop()


def test_unused_strategy_can_change_identity_retest_and_delete(owner):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        endpoint = f'http://{host}:{port}'
        s3 = boto3.client('s3', endpoint_url=endpoint, region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket='gallery-first')
        s3.create_bucket(Bucket='gallery-second')
        url = API + '/admin/storage/locations'
        created = owner.post(url, json={'name': 'unused', 'description': 'initial',
                                        'capacityBytes': 1000000, 'endpointUrl': endpoint,
                                        'region': 'us-east-1', 'bucket': 'gallery-first',
                                        'prefix': 'photos', 'accessKey': 'local', 'secretKey': 'local'})
        assert created.status_code == 201, created.json
        location_id = created.json['id']
        checked = owner.post(f'{url}/{location_id}/test', json={})
        assert checked.status_code == 200 and checked.json['lastTestedAt']
        changed = owner.patch(f'{url}/{location_id}', json={
            'version': checked.json['version'], 'secretAction': 'replace', 'secretKey': 'new-secret',
            'values': edit_values(checked.json, bucket='gallery-second', enabled=False)})
        assert changed.status_code == 200 and changed.json['lastTestedAt'] is None
        assert changed.json['hasSecret'] and 'new-secret' not in str(changed.json)
        assert owner.patch(f'{url}/{location_id}', json={
            'version': changed.json['version'],
            'values': edit_values(changed.json, enabled=True)}).status_code == 400
        retested = owner.post(f'{url}/{location_id}/test', json={})
        assert retested.status_code == 200
        enabled = owner.patch(f'{url}/{location_id}', json={
            'version': changed.json['version'],
            'values': edit_values(retested.json, enabled=True)})
        assert enabled.status_code == 200
        assert owner.get(f'{url}/{location_id}/impact').json['canDelete'] is True
        assert owner.delete(f'{url}/{location_id}', json={
            'version': enabled.json['version'], 'confirm': True}).status_code == 200
        assert owner.get(f'{url}/{location_id}/impact').status_code == 404
    finally:
        server.stop()
