from pathlib import Path
from io import BytesIO

import boto3
import sqlalchemy as sa
from moto.server import ThreadedMotoServer

from szurubooru import config, db
import app.storage.storage as storage
import app.storage.storage_migration as storage_migration
import app.settings.watermark as watermark
from app.maintenance.maintenance import run_rebuild
from database.models import Media, StorageLocation
from workers.runner import run_one
from test_flow import API, album, upload
from test_media_formats import encoded


def test_animated_variant_moves_with_original_to_s3(owner, guest):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        endpoint = f'http://{host}:{port}'
        s3 = boto3.client('s3', endpoint_url=endpoint, region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket='migration-animation-test')
        location_id = _remote(owner, endpoint, bucket='migration-animation-test')
        root = album(owner)
        uploaded = owner.post(f'{API}/albums/{root["id"]}/media', data={
            'file': (BytesIO(encoded('WEBP')), 'animation.webp')})
        assert uploaded.status_code == 201, uploaded.json
        media_id = uploaded.json['id']
        assert run_one(config.config['data_dir'])
        before = db.session.get(Media, media_id)
        key, variant = before.storage_key, before.variant_key
        assert before.animation_status == 'ready'
        preview = owner.post(API + '/admin/storage/migrations/preview', json={
            'sourceId': 1, 'targetId': location_id, 'limit': 1}).json
        applied = owner.post(API + '/admin/storage/migrations', json={
            'previewId': preview['previewId'], 'confirm': True})
        assert applied.status_code == 201, applied.json
        assert storage_migration.run_one(config.config['data_dir'])
        db.session.remove()
        assert db.session.get(Media, media_id).storage_location_id == location_id
        from app.storage import keys
        objects = {row['Key'] for row in s3.list_objects_v2(Bucket='migration-animation-test', Prefix='photos/')['Contents']}
        assert objects == {f'photos/{keys.original_key(key)}',
                           *(f'photos/{keys.variant_key(variant, name)}'
                             for name in ('thumb', 'preview', 'animation'))}
        assert guest.get(f'{API}/media/{media_id}/animation').status_code == 404
        assert owner.get(f'{API}/media/{media_id}/animation').status_code == 200
    finally:
        server.stop()


def _remote(owner, endpoint, bucket='migration-test'):
    created = owner.post(API + '/admin/storage/locations', json={
        'name': 'migration target', 'endpointUrl': endpoint, 'region': 'us-east-1',
        'bucket': bucket, 'prefix': 'photos',
        'accessKey': 'local', 'secretKey': 'local'})
    assert created.status_code == 201, created.json
    location_id = created.json['id']
    checked = owner.post(f'{API}/admin/storage/locations/{location_id}/test', json={})
    assert checked.status_code == 200, checked.json
    return location_id


def test_confirmed_storage_migration_preserves_source_and_variants(owner, other, guest):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        endpoint = f'http://{host}:{port}'
        s3 = boto3.client('s3', endpoint_url=endpoint, region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket='migration-test')
        location_id = _remote(owner, endpoint)
        root = album(owner, visibility='public')
        media_id = upload(owner, root['id'])['id']
        assert run_one(config.config['data_dir'])
        media = db.session.get(Media, media_id)
        key, variant = media.storage_key, media.variant_key
        from app.storage import keys
        original = keys.original_path(config.config['data_dir'], key)
        before = guest.get(f'{API}/media/{media_id}/thumb').data
        assert guest.post(API + '/admin/storage/migrations/preview', json={
            'sourceId': 1, 'targetId': location_id, 'limit': 1}).status_code == 401
        assert other.post(API + '/admin/storage/migrations/preview', json={
            'sourceId': 1, 'targetId': location_id, 'limit': 1}).status_code == 403
        preview = owner.post(API + '/admin/storage/migrations/preview', json={
            'sourceId': 1, 'targetId': location_id, 'limit': 1})
        assert preview.status_code == 200, preview.json
        assert preview.json['sampleIds'] == [media_id]
        url = API + '/admin/storage/migrations'
        assert owner.post(url, json={'previewId': preview.json['previewId']}).status_code == 400
        applied = owner.post(url, json={'previewId': preview.json['previewId'],
                                        'confirm': True})
        assert applied.status_code == 201, applied.json
        assert applied.json['status'] == 'running'
        assert storage_migration.run_one(config.config['data_dir'])
        db.session.remove()
        assert db.session.get(Media, media_id).storage_location_id == location_id
        assert original.is_file()
        assert guest.get(f'{API}/media/{media_id}/thumb').data == before
        assert owner.get(f'{url}/{applied.json["id"]}').json['status'] == 'completed'
        assert owner.get(url).json['items'][0]['id'] == applied.json['id']
        objects = s3.list_objects_v2(Bucket='migration-test', Prefix='photos/')['Contents']
        assert {row['Key'] for row in objects} == {
            f'photos/{keys.original_key(key)}', f'photos/{keys.variant_key(variant, "thumb")}',
            f'photos/{keys.variant_key(variant, "preview")}' }
    finally:
        server.stop()


def test_storage_migration_failed_copy_and_cancel_keep_source(owner):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        s3 = boto3.client('s3', endpoint_url=f'http://{host}:{port}', region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket='migration-test')
        location_id = _remote(owner, f'http://{host}:{port}')
        root = album(owner)
        media_id = upload(owner, root['id'])['id']
        assert run_one(config.config['data_dir'])
        url = API + '/admin/storage/migrations'
        def make_job():
            preview = owner.post(url + '/preview', json={
                'sourceId': 1, 'targetId': location_id, 'limit': 1}).json
            return owner.post(url, json={'previewId': preview['previewId'],
                                         'confirm': True}).json
        cancelled = make_job()
        assert owner.post(f'{url}/{cancelled["id"]}/cancel', json={
            'confirm': True}).json['status'] == 'cancelled'
        assert not storage_migration.run_one(config.config['data_dir'])
        media = db.session.get(Media, media_id)
        from app.storage import keys
        original = keys.original_path(config.config['data_dir'], media.storage_key)
        original.write_bytes(b'corrupt source')
        failed = make_job()
        assert storage_migration.run_one(config.config['data_dir'])
        db.session.remove()
        assert db.session.get(Media, media_id).storage_location_id == 1
        detail = owner.get(f'{url}/{failed["id"]}').json
        assert detail['status'] == 'partial' and detail['failed'] == 1
        assert owner.get(f'{API}/media/{media_id}/thumb').status_code == 200
    finally:
        server.stop()


def test_competing_migrations_do_not_delete_committed_target(owner, monkeypatch):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        endpoint = f'http://{host}:{port}'
        s3 = boto3.client('s3', endpoint_url=endpoint, region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket='migration-test')
        location_id = _remote(owner, endpoint)
        media_id = upload(owner, album(owner)['id'])['id']
        assert run_one(config.config['data_dir'])
        jobs = []
        for _ in range(2):
            preview = owner.post(API + '/admin/storage/migrations/preview', json={
                'sourceId': 1, 'targetId': location_id, 'limit': 1}).json
            jobs.append(owner.post(API + '/admin/storage/migrations', json={
                'previewId': preview['previewId'], 'confirm': True}).json['id'])
        original_put = storage_migration._put_verified
        nested = False

        def interleave(*args):
            nonlocal nested
            result = original_put(*args)
            if args[3] == 'preview' and not nested:
                nested = True
                assert storage_migration.run_one(config.config['data_dir'])
            return result

        monkeypatch.setattr(storage_migration, '_put_verified', interleave)
        assert storage_migration.run_one(config.config['data_dir'])
        db.session.remove()
        assert db.session.get(Media, media_id).storage_location_id == location_id
        assert owner.get(f'{API}/media/{media_id}/original').status_code == 200
        assert owner.get(f'{API}/media/{media_id}/thumb').status_code == 200
        statuses = [owner.get(f'{API}/admin/storage/migrations/{job}').json['status'] for job in jobs]
        assert sorted(statuses) == ['completed', 'partial']
    finally:
        server.stop()


def test_rebuild_does_not_switch_variant_after_location_moves(owner, monkeypatch):
    server = ThreadedMotoServer(ip_address='127.0.0.1', port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        s3 = boto3.client('s3', endpoint_url=f'http://{host}:{port}', region_name='us-east-1',
                          aws_access_key_id='local', aws_secret_access_key='local')
        s3.create_bucket(Bucket='migration-test')
        location_id = _remote(owner, f'http://{host}:{port}')
        root = album(owner)
        media_id = upload(owner, root['id'])['id']
        assert run_one(config.config['data_dir'])
        media = db.session.get(Media, media_id)
        old_variant, key = media.variant_key, media.storage_key
        location = storage.snapshot(db.session.get(StorageLocation, location_id))
        data_root = Path(config.config['data_dir'])
        from app.storage import keys
        storage.put_file(location, 'original', key, keys.original_path(data_root, key))
        for name in ('thumb', 'preview'):
            storage.put_file(location, 'variant', old_variant,
                             keys.variant_path(data_root, old_variant, name), name=name)
        preview = owner.post(API + '/admin/maintenance/rebuild-preview', json={
            'albumId': root['id'], 'limit': 1}).json
        job = owner.post(API + '/admin/maintenance/rebuild', json={
            'previewId': preview['previewId'], 'confirm': True}).json
        original_apply = watermark.apply
        moved = False

        def interleave(*args):
            nonlocal moved
            if not moved:
                moved = True
                with sa.orm.Session(db._engine) as other_session:
                    other_session.execute(sa.update(Media).where(Media.post_id == media_id)
                                          .values(storage_location_id=location_id))
                    other_session.commit()
            return original_apply(*args)

        monkeypatch.setattr(watermark, 'apply', interleave)
        assert run_rebuild(config.config['data_dir'])
        db.session.remove()
        after = db.session.get(Media, media_id)
        assert after.storage_location_id == location_id and after.variant_key == old_variant
        assert owner.get(f'{API}/media/{media_id}/thumb').status_code == 200
        detail = owner.get(f'{API}/admin/maintenance/jobs/{job["id"]}').json
        assert detail['status'] == 'partial' and detail['failed'] == 1
    finally:
        server.stop()
