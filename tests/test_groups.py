from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from PIL import Image
import sqlalchemy as sa
import pytest

from conftest import client
from test_flow import API, album
from test_product import site
from szurubooru import db
import app.settings.groups as groups
from database.models import Media, now


def picture(fmt='PNG'):
    stream = BytesIO()
    Image.new('RGB', (20, 30), 'blue').save(stream, fmt)
    return stream.getvalue()


def send(browser, album_id, fmt='PNG'):
    return browser.post(f'{API}/albums/{album_id}/media', data={
        'file': (BytesIO(picture(fmt)), f'photo.{fmt.lower()}'), 'duplicateAction': 'keep'})


def test_group_policy_quota_format_global_cap_and_new_user_default(owner, other, guest):
    url = API + '/admin/groups'
    assert guest.get(url).status_code == 401
    initial = owner.get(url).json
    assert initial['defaultGroupId'] == 1 and initial['guestGroupId'] == 2
    size = len(picture())
    values = {'name': 'Limited', 'quotaMode': 'fixed', 'quotaBytes': size - 1,
              'maxUploadBytes': size - 1, 'maxConcurrentUploads': None,
              'uploadRateLimits': {'minute': None, 'hour': None, 'day': None, 'week': None, 'month': None},
              'allowedFormats': ['PNG'],
              'storageLocationIds': [1], 'defaultStorageLocationId': 1}
    created = owner.post(url, json=values)
    assert created.status_code == 201, created.json
    group_id = created.json['id']
    assert owner.post(url, json=values).status_code == 400
    assert owner.patch(url, json={'version': initial['version'],
                                  'defaultGroupId': group_id, 'guestGroupId': group_id}).status_code == 400
    assigned = owner.patch(url, json={'version': initial['version'],
                                       'defaultGroupId': group_id, 'guestGroupId': 2})
    assert assigned.status_code == 200
    new_user = owner.post(API + '/users', json={'name': 'newgroup', 'password': 'testing-password'})
    assert new_user.status_code == 201
    rows = owner.get(API + '/admin/users').json['items']
    assert next(row for row in rows if row['name'] == 'newgroup')['groupId'] == group_id

    other_id = other.get(API + '/session').json['user']['id']
    moved = owner.patch(f'{API}/admin/users/{other_id}', json={'groupId': group_id})
    assert moved.status_code == 200 and moved.json['user']['quotaBytes'] == size - 1
    destination = album(other)
    oversized = send(other, destination['id'])
    assert oversized.status_code == 413 and '当前账号的单文件上限' in oversized.json['error']
    raised = {**values, 'maxUploadBytes': max(size, len(picture('JPEG'))) + 100}
    saved = owner.patch(f'{url}/{group_id}', json={'version': created.json['version'], 'values': raised})
    assert saved.status_code == 200
    assert send(other, destination['id'], 'JPEG').status_code == 400
    no_quota = send(other, destination['id'])
    assert no_quota.status_code == 409 and '上传配额不足' in no_quota.json['error']
    raised['quotaBytes'] = size + 100
    saved = owner.patch(f'{url}/{group_id}', json={'version': saved.json['version'], 'values': raised})
    assert saved.status_code == 200
    assert send(other, destination['id']).status_code == 201
    assert other.get(API + '/me').json['quotaBytes'] == size + 100

    site(owner, maxUploadBytes=size - 1)
    effective = other.get(API + '/me/upload-preferences').json['effectiveUploadLimits']
    assert effective['maxUploadBytes'] == size - 1 and effective['allowedFormats'] == ['PNG']
    assert owner.get(API + '/admin/settings').json['maxUploadBytes'] == size - 1
    assert 'PNG' in owner.get(API + '/admin/settings/upload').json['values']['allowedFormats']
    assert send(other, destination['id']).status_code == 413
    # A personal override remains separate from changing group defaults.
    personal = owner.patch(f'{API}/admin/users/{other_id}', json={'quotaBytes': None})
    assert personal.status_code == 200 and personal.json['user']['quotaInherited'] is False
    assert personal.json['user']['quotaBytes'] is None
    inherited = owner.patch(f'{API}/admin/users/{other_id}', json={'inheritQuota': True})
    assert inherited.status_code == 200 and inherited.json['user']['quotaBytes'] == size + 100


def test_group_quota_is_per_user_and_modes_keep_zero_distinct(owner, other):
    size = len(picture())
    values = {'name': 'Per-user quota', 'quotaMode': 'fixed', 'quotaBytes': size,
              'maxUploadBytes': None, 'maxConcurrentUploads': None,
              'uploadRateLimits': {'minute': None, 'hour': None, 'day': None, 'week': None, 'month': None},
              'allowedFormats': ['PNG'], 'storageLocationIds': [1], 'defaultStorageLocationId': 1}
    created = owner.post(API + '/admin/groups', json=values)
    assert created.status_code == 201, created.json
    for browser in (owner, other):
        user_id = browser.get(API + '/session').json['user']['id']
        assert owner.patch(f'{API}/admin/users/{user_id}', json={'groupId': created.json['id']}).status_code == 200
        destination = album(browser)
        assert send(browser, destination['id']).status_code == 201
        assert browser.get(API + '/me').json['quotaBytes'] == size
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Media)) == 2

    zero = owner.patch(f'{API}/admin/groups/{created.json["id"]}', json={
        'version': created.json['version'], 'values': {**values, 'quotaBytes': 0}})
    assert zero.status_code == 200
    assert send(other, destination['id']).status_code == 409
    unlimited = owner.patch(f'{API}/admin/groups/{created.json["id"]}', json={
        'version': zero.json['version'], 'values': {**values, 'quotaMode': 'unlimited', 'quotaBytes': None}})
    assert unlimited.status_code == 200
    assert other.get(API + '/me').json['quotaBytes'] is None
    assert send(other, destination['id']).status_code == 201
    inherited = owner.patch(f'{API}/admin/groups/{created.json["id"]}', json={
        'version': unlimited.json['version'], 'values': {**values, 'quotaMode': 'inherit', 'quotaBytes': None}})
    assert inherited.status_code == 200
    assert other.get(API + '/me').json['quotaBytes'] == owner.get(API + '/admin/settings').json['defaultQuotaBytes']


def test_group_concurrent_and_rolling_upload_limits(owner):
    values = {'name': 'Timed', 'quotaMode': 'unlimited', 'quotaBytes': None,
              'maxUploadBytes': None, 'maxConcurrentUploads': 1,
              'uploadRateLimits': {'minute': 2, 'hour': None, 'day': None, 'week': 2, 'month': None},
              'allowedFormats': ['PNG'], 'storageLocationIds': [1], 'defaultStorageLocationId': 1}
    invalid = owner.post(API + '/admin/groups', json={**values, 'maxConcurrentUploads': 0})
    assert invalid.status_code == 400 and '留空表示不限制' in invalid.json['error']
    created = owner.post(API + '/admin/groups', json=values)
    assert created.status_code == 201, created.json
    user_id = owner.get(API + '/session').json['user']['id']
    assert owner.patch(f'{API}/admin/users/{user_id}', json={'groupId': created.json['id']}).status_code == 200
    destination = album(owner)
    first = send(owner, destination['id'])
    assert first.status_code == 201, first.json
    assert send(owner, destination['id']).status_code == 429
    db.session.execute(sa.update(Media).where(Media.post_id == first.json['id']).values(status='ready'))
    db.session.commit()
    second = send(owner, destination['id'])
    assert second.status_code == 201, second.json
    db.session.execute(sa.update(Media).where(Media.post_id == second.json['id']).values(status='ready'))
    db.session.commit()
    assert send(owner, destination['id']).status_code == 429
    db.session.execute(sa.update(Media).where(Media.post_id == first.json['id'])
                       .values(created_at=now() - timedelta(seconds=61)))
    db.session.commit()
    blocked = send(owner, destination['id'])
    assert blocked.status_code == 429 and '最近 7 天' in blocked.json['error']
    db.session.execute(sa.update(Media).where(Media.post_id == first.json['id'])
                       .values(created_at=now() - timedelta(days=8)))
    db.session.commit()
    assert send(owner, destination['id']).status_code == 201


@pytest.mark.parametrize('window', list(groups.WINDOWS))
def test_each_rolling_window_includes_exact_boundary_and_crosses_midnight(owner, monkeypatch, window):
    values = {'name': f'Window {window}', 'quotaMode': 'unlimited', 'quotaBytes': None,
              'maxUploadBytes': None, 'maxConcurrentUploads': None,
              'uploadRateLimits': {name: (1 if name == window else None) for name in groups.WINDOWS},
              'allowedFormats': ['PNG'], 'storageLocationIds': [1], 'defaultStorageLocationId': 1}
    created = owner.post(API + '/admin/groups', json=values)
    assert created.status_code == 201, created.json
    user_id = owner.get(API + '/session').json['user']['id']
    assert owner.patch(f'{API}/admin/users/{user_id}', json={'groupId': created.json['id']}).status_code == 200
    destination = album(owner)
    first = send(owner, destination['id'])
    assert first.status_code == 201, first.json
    fixed = datetime(2026, 10, 25, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(groups, 'now', lambda: fixed)
    boundary = fixed - groups.WINDOWS[window]
    for created_at, expected in ((boundary + timedelta(microseconds=1), 429),
                                 (boundary, 429),
                                 (boundary - timedelta(microseconds=1), 201)):
        db.session.execute(sa.update(Media).where(Media.post_id == first.json['id'])
                           .values(status='ready', created_at=created_at))
        db.session.commit()
        response = send(owner, destination['id'])
        assert response.status_code == expected, (window, created_at, response.json)


def simultaneous_uploads(app, targets):
    barrier = Barrier(len(targets) + 1)

    def upload(name, album_id):
        browser = client(app)
        try:
            assert browser.post(API + '/login', json={'name': name, 'password': 'testing-password'}).status_code == 200
            barrier.wait(timeout=5)
            return send(browser, album_id).status_code
        finally:
            db.session.remove()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(upload, name, album_id) for name, album_id in targets]
        barrier.wait(timeout=5)
        return sorted(future.result(timeout=15) for future in futures)


def test_parallel_uploads_obey_account_rate_limit(owner, app):
    values = {'name': 'One per minute', 'quotaMode': 'unlimited', 'quotaBytes': None,
              'maxUploadBytes': None, 'maxConcurrentUploads': None,
              'uploadRateLimits': {'minute': 1, 'hour': None, 'day': None, 'week': None, 'month': None},
              'allowedFormats': ['PNG'], 'storageLocationIds': [1], 'defaultStorageLocationId': 1}
    created = owner.post(API + '/admin/groups', json=values)
    assert created.status_code == 201, created.json
    user_id = owner.get(API + '/session').json['user']['id']
    assert owner.patch(f'{API}/admin/users/{user_id}', json={'groupId': created.json['id']}).status_code == 200
    destination = album(owner)
    assert simultaneous_uploads(app, [('owner', destination['id'])] * 2) == [201, 429]
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Media)) == 1


def test_parallel_uploads_obey_storage_capacity_lock(owner, other, app):
    owner_album = album(owner)
    other_album = album(other)
    listing = owner.get(API + '/admin/storage').json
    local = next(item for item in listing['locations'] if item['id'] == 1)
    changed = owner.patch(API + '/admin/storage/locations/1', json={
        'version': local['version'], 'values': {
            'name': local['name'], 'description': local['description'],
            'capacityBytes': len(picture()), 'enabled': True}})
    assert changed.status_code == 200, changed.json
    assert simultaneous_uploads(app, [('owner', owner_album['id']),
                                      ('other', other_album['id'])]) == [201, 409]
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Media)) == 1
