from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier

import sqlalchemy as sa
from PIL import Image

from szurubooru import config, db
from database.models import Account, Invitation, Media
from workers.runner import run_one
from conftest import client
from test_flow import API, album, update, upload


def site(owner, **values):
    settings = owner.get(API + '/admin/settings').json
    response = owner.patch(API + '/admin/settings', json={**settings, **values})
    assert response.status_code == 200, response.json
    return response.json


def uid(browser):
    return browser.get(API + '/session').json['user']['id']


def patch_user(owner, user_id, **values):
    return owner.patch(f'{API}/admin/users/{user_id}', json=values)


def png():
    stream = BytesIO()
    Image.new('RGB', (20, 30), 'blue').save(stream, 'PNG')
    return stream.getvalue()


def send_png(browser, album_id):
    return browser.post(f'{API}/albums/{album_id}/media', data={
        'file': (BytesIO(png()), 'real.png'), 'duplicateAction': 'keep'})


def test_site_validation_and_admin_access(owner, other, guest):
    public = guest.get(API + '/site').json
    assert all(public[key] == value for key, value in {
        'name': 'Planisphere', 'description': '', 'registrationMode': 'invite', 'maxUploadBytes': 100 * 1024**2,
        'appearance': {'color': '#f5f4ef', 'image': None}}.items())
    assert public['homepage']['photoCount'] == 18
    for viewer in (other, guest):
        expected = 403 if viewer is other else 401
        assert viewer.get(API + '/admin/settings').status_code == expected
        assert viewer.get(API + '/admin/users').status_code == expected
        assert viewer.post(API + '/admin/invitations', json={}).status_code == expected
        assert patch_user(viewer, uid(owner), admin=False).status_code == expected
    original = owner.get(API + '/admin/settings').json
    for values in ({'maxUploadBytes': 0}, {'maxUploadBytes': True}, {'defaultQuotaBytes': -1},
                   {'defaultQuotaBytes': 1.5}, {'maxUploadBytes': 2**53}, {'registrationMode': 'bad'},
                   {'name': []}, {'description': None}, {'maxUploadBytes': 100 * 1024**2 + 1}):
        assert owner.patch(API + '/admin/settings', json={**original, **values}).status_code == 400
    assert owner.patch(API + '/admin/settings', json={'name': 'partial'}).status_code == 400
    assert owner.get(API + '/admin/settings').json == original
    site(owner, name='Testing', description='Real site', defaultQuotaBytes=None)
    created = owner.post(API + '/users', json={'name': 'unlimited', 'password': 'testing-password'})
    assert created.status_code == 201
    assert next(u for u in owner.get(API + '/admin/users').json['items'] if u['name'] == 'unlimited')['quotaBytes'] is None
    assert owner.post(API + '/users', json={'name': [], 'password': 'testing-password'}).status_code == 400


def test_registration_modes_and_hashed_single_use_invites(app, owner, guest):
    site(owner, registrationMode='closed')
    assert guest.post(API + '/register', json={'name': 'new', 'password': 'testing-password'}).status_code == 403
    site(owner, registrationMode='invite', defaultQuotaBytes=12345)
    assert guest.post(API + '/register', json={'name': 'new', 'password': 'testing-password'}).status_code == 400
    code = owner.post(API + '/admin/invitations', json={}).json['code']
    stored = db.session.scalar(sa.select(Invitation))
    assert stored.digest != code and len(stored.digest) == 64
    db.session.remove()
    invalid = guest.post(API + '/register', json={'name': 'new', 'password': 'short', 'inviteCode': code})
    assert invalid.status_code == 400
    result = guest.post(API + '/register', json={'name': 'new', 'password': 'testing-password', 'inviteCode': code, 'quotaBytes': None, 'admin': True})
    assert result.status_code == 200 and result.json['user']['admin'] is False
    assert guest.get(API + '/me').json['quotaBytes'] == 12345
    second = client(app)
    assert second.post(API + '/register', json={'name': 'again', 'password': 'testing-password', 'inviteCode': code}).status_code == 400
    site(owner, registrationMode='open', defaultQuotaBytes=0)
    assert second.post(API + '/register', json={'name': 'open', 'password': 'testing-password'}).status_code == 200
    assert second.get(API + '/me').json['quotaBytes'] == 0


def test_invitation_concurrency(app, owner):
    code = owner.post(API + '/admin/invitations', json={}).json['code']
    browsers = [client(app), client(app)]
    barrier = Barrier(2)
    def register(index):
        barrier.wait()
        return browsers[index].post(API + '/register', json={
            'name': f'person{index}', 'password': 'testing-password', 'inviteCode': code}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(register, range(2))) == [200, 400]
    assert len(owner.get(API + '/admin/users').json['items']) == 2


def test_usage_quota_failure_and_concurrent_uploads(app, owner):
    root = album(owner)
    user_id = uid(owner)
    size = len(png())
    assert patch_user(owner, user_id, quotaBytes=size).status_code == 200
    browsers = [client(app), client(app)]
    for browser in browsers:
        assert browser.post(API + '/login', json={'name': 'owner', 'password': 'testing-password'}).status_code == 200
    barrier = Barrier(2)
    def upload_at_once(browser):
        barrier.wait()
        return send_png(browser, root['id']).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(upload_at_once, browsers)) == [201, 409]
    profile = owner.get(API + '/me').json
    assert (profile['usedBytes'], profile['photoCount'], profile['albumCount']) == (size, 1, 1)
    assert len([path for path in (Path(config.config['data_dir']) / 'originals').rglob('*') if path.is_file()]) == 1
    assert patch_user(owner, user_id, quotaBytes=0).status_code == 200
    assert send_png(owner, root['id']).status_code == 409
    assert owner.get(API + '/me').json['photoCount'] == 1
    photo = owner.get(f'{API}/albums/{root["id"]}/media').json['items'][0]
    assert owner.get(photo['original']).status_code == 200
    assert patch_user(owner, user_id, quotaBytes=None).status_code == 200
    assert send_png(owner, root['id']).status_code == 201
    before = owner.get(API + '/me').json['usedBytes']
    site(owner, maxUploadBytes=size - 1)
    assert send_png(owner, root['id']).status_code == 413
    site(owner, maxUploadBytes=100000)
    assert owner.post(f'{API}/albums/{root["id"]}/media', data={'file': (BytesIO(b'bad'), 'bad.png')}).status_code == 400
    assert owner.get(API + '/me').json['usedBytes'] == before


def test_disabled_sessions_password_reset_and_paging(app, owner, other):
    other_id = uid(other)
    private = album(other)
    photo = upload(other, private['id'])
    assert patch_user(owner, other_id, enabled=False).status_code == 200
    assert other.get(API + '/me').status_code == 401
    assert other.get(photo['original']).status_code == 404
    assert other.post(API + '/login', json={'name': 'other', 'password': 'testing-password'}).status_code == 401
    assert patch_user(owner, other_id, enabled=True).status_code == 200
    assert other.get(API + '/me').status_code == 401
    assert other.post(API + '/login', json={'name': 'other', 'password': 'testing-password'}).status_code == 200
    duplicate = client(app)
    duplicate.post(API + '/login', json={'name': 'other', 'password': 'testing-password'})
    assert other.patch(API + '/me/password', json={'currentPassword': 'bad', 'newPassword': 'changed-password'}).status_code == 400
    assert other.patch(API + '/me/password', json={'currentPassword': 'testing-password', 'newPassword': 'changed-password'}).status_code == 200
    assert other.get(API + '/me').status_code == 200
    assert duplicate.get(API + '/me').status_code == 401
    assert patch_user(owner, other_id, password='reset-password').status_code == 200
    assert other.get(API + '/me').status_code == 401
    assert other.post(API + '/login', json={'name': 'other', 'password': 'changed-password'}).status_code == 401
    assert other.post(API + '/login', json={'name': 'other', 'password': 'reset-password'}).status_code == 200
    assert patch_user(owner, other_id, admin=True).status_code == 200
    assert other.get(API + '/admin/settings').status_code == 200
    assert patch_user(owner, other_id, admin=False).status_code == 200
    assert other.get(API + '/admin/settings').status_code == 403
    first = owner.get(API + '/admin/users?limit=1').json
    second = owner.get(f'{API}/admin/users?limit=1&after={first["next"]}').json
    assert first['items'][0]['id'] != second['items'][0]['id'] and second['next'] is None
    assert not ({'password', 'password_hash', 'password_salt'} & first['items'][0].keys())


def test_failed_database_commit_does_not_consume_quota(owner, monkeypatch):
    root = album(owner)
    from sqlalchemy.orm import Session
    from sqlalchemy.exc import OperationalError
    def fail_commit(session):
        raise OperationalError('simulated commit failure', None, Exception('unavailable'))
    with monkeypatch.context() as patch:
        patch.setattr(Session, 'commit', fail_commit)
        response = send_png(owner, root['id'])
        assert response.status_code == 503 and 'error' in response.json
    assert owner.get(API + '/me').json['usedBytes'] == 0
    assert owner.get(API + '/me').json['photoCount'] == 0
    assert [path for path in (Path(config.config['data_dir']) / 'originals').rglob('*') if path.is_file()] == []


def test_last_admin_and_concurrent_demotion(app, owner, other):
    owner_id, other_id = uid(owner), uid(other)
    assert patch_user(owner, owner_id, enabled=False).status_code == 409
    assert patch_user(owner, owner_id, admin=False).status_code == 409
    assert patch_user(owner, other_id, enabled='false').status_code == 400
    assert patch_user(owner, other_id, quotaBytes=True).status_code == 400
    assert patch_user(owner, other_id, admin=True).status_code == 200
    barrier = Barrier(2)
    def modify(args):
        browser, user_id, data = args
        barrier.wait()
        return patch_user(browser, user_id, **data).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(modify, [(owner, owner_id, {'enabled': False}), (other, other_id, {'admin': False})]))
    assert sorted(statuses) == [200, 409]
    with db._engine.connect() as connection:
        assert connection.scalar(sa.text('SELECT count(*) FROM "user" u JOIN gallery_account a ON a.user_id=u.id WHERE u.rank=\'administrator\' AND a.enabled')) == 1


def test_explore_details_inherit_ancestor_acl_and_ready_only(owner, guest):
    root = album(owner, visibility='private')
    branch = album(owner, 'public leaf', root['id'], 'public')
    photo = upload(owner, branch['id'], 'real-name.png')
    assert guest.get(API + '/explore').json == {'items': [], 'next': None}
    assert guest.get(f'{API}/media/{photo["id"]}/details').status_code == 404
    assert run_one(config.config['data_dir'])
    assert owner.get(API + '/explore').json['items'] == []
    root = update(owner, root, visibility='public').json
    details = guest.get(f'{API}/media/{photo["id"]}/details').json
    assert details['name'] == 'real-name.png' and details['ownerName'] == 'owner'
    assert details['sizeBytes'] > 0 and details['mime'] == 'image/png' and details['width'] == 900
    assert details['createdAt'] and details['albumId'] == branch['id']
    assert details['albumPath'] == [{'id': root['id'], 'name': root['name']},
                                    {'id': branch['id'], 'name': branch['name']}]
    assert guest.get(API + '/explore').json['items'][0]['createdAt'] == details['createdAt']
    assert owner.get(f'{API}/albums/{branch["id"]}/media').json['items'][0]['createdAt'] == details['createdAt']
    second = upload(owner, branch['id'])
    assert [p['id'] for p in guest.get(API + '/explore').json['items']] == [photo['id']]
    assert run_one(config.config['data_dir'])
    first = guest.get(API + '/explore?limit=1').json
    last = guest.get(f'{API}/explore?before={first["next"]}&limit=1').json
    assert first['items'][0]['id'] == second['id'] and last['items'][0]['id'] == photo['id'] and last['next'] is None
    update(owner, root, visibility='private')
    assert guest.get(API + '/explore').json['items'] == []
    assert guest.get(f'{API}/media/{photo["id"]}/details').status_code == 404


def test_explore_search_filters_and_cursor(owner, guest):
    public = album(owner, '星空精選', visibility='public')
    private = album(owner, '星空私密')
    hidden = album(owner, '星空精選', private['id'], 'public')
    ids = []
    for target, name, size, fmt in [
        (public, 'Night-100%.png', (90, 60), 'PNG'),
        (public, 'night-portrait.jpg', (60, 90), 'JPEG'),
        (public, 'night-square.png', (60, 60), 'PNG'),
        (hidden, 'night-private.png', (90, 60), 'PNG'),
    ]:
        stream = BytesIO()
        Image.new('RGB', size, 'navy').save(stream, fmt)
        stream.seek(0)
        response = owner.post(f'{API}/albums/{target["id"]}/media', data={
            'file': (stream, name), 'duplicateAction': 'keep'})
        assert response.status_code == 201
        ids.append(response.json['id'])
        assert run_one(config.config['data_dir'])
    def find(**params):
        response = guest.get(API + '/explore', query_string=params)
        assert response.status_code == 200
        return response.json
    assert [p['id'] for p in find(q='NIGHT')['items']] == ids[2::-1]
    assert [p['id'] for p in find(q='星空精選')['items']] == ids[2::-1]
    assert [p['id'] for p in find(q='100%')['items']] == [ids[0]]
    assert find(q='_')['items'] == []  # SQL wildcard characters are literal search text.
    for orientation, photo_id in zip(('landscape', 'portrait', 'square'), ids):
        assert [p['id'] for p in find(orientation=orientation)['items']] == [photo_id]
    result = find(q='night', format='jpeg', orientation='portrait')['items']
    assert len(result) == 1 and result[0]['mime'] == 'image/jpeg'
    assert result[0]['albumName'] == '星空精選'
    first = find(q='night', format='png', order='oldest', limit=1)
    second = find(q='night', format='png', order='oldest', limit=1, before=first['next'])
    assert first['items'][0]['id'] == ids[0]
    assert second['items'][0]['id'] == ids[2] and second['next'] is None
    assert find(q='absent')['items'] == []
    for params in ({'q': 'x' * 201}, {'orientation': 'bad'}, {'format': 'svg'}, {'order': 'bad'}):
        assert guest.get(API + '/explore', query_string=params).status_code == 400
    update(owner, public, visibility='private')
    assert find(q='night')['items'] == []


def test_auth_rate_limit_csrf_and_proxy(app, owner, guest):
    for _ in range(10):
        assert guest.post(API + '/login', json={'name': 'owner', 'password': 'wrong'}).status_code == 401
    assert guest.post(API + '/login', json={'name': 'owner', 'password': 'testing-password'}).status_code == 429
    raw = app.test_client()
    for path in ('/register', '/admin/invitations'):
        assert raw.post(API + path, json={}).status_code == 403
    assert raw.patch(API + '/me/password', json={}).status_code == 403
    # Forwarded headers from arbitrary clients cannot alter their rate identity.
    assert guest.post(API + '/login', json={'name': 'owner', 'password': 'wrong'},
                      headers={'X-Forwarded-For': '192.0.2.100'}).status_code == 429


def test_proxy_allowlist_and_secure_cookie(app, monkeypatch):
    from routes.web import create_app
    monkeypatch.setenv('GALLERY_TRUSTED_PROXIES', '127.0.0.1/32')
    monkeypatch.setenv('GALLERY_COOKIE_SECURE', 'true')
    application = create_app()
    from flask import request
    @application.get('/proxy-test')
    def probe():
        return {'remote': request.remote_addr, 'secure': request.is_secure}
    browser = application.test_client()
    headers = {'X-Forwarded-For': '192.0.2.1', 'X-Forwarded-Proto': 'https'}
    assert browser.get('/proxy-test', headers=headers).json == {'remote': '192.0.2.1', 'secure': True}
    assert browser.get('/proxy-test', headers=headers, environ_overrides={'REMOTE_ADDR': '192.0.2.9'}).json == {'remote': '192.0.2.9', 'secure': False}
    cookie = browser.get(API + '/session').headers['Set-Cookie']
    assert all(value in cookie for value in ('Secure', 'HttpOnly', 'SameSite=Strict'))
