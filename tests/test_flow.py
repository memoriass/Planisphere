from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import sqlalchemy as sa
from PIL import Image

from szurubooru import db, config
from database.models import Album, Media, now
from workers.runner import run_one
from conftest import client

API = '/api/gallery'


def album(owner, name='root', parent=None, visibility='private'):
    result = owner.post(API+'/albums', json={'name':name,'parentId':parent,'visibility':visibility})
    assert result.status_code == 201, result.json
    return result.json


def upload(owner, album_id, name='alpha.png'):
    stream = BytesIO()
    Image.new('RGBA', (900, 600), (40, 120, 180, 100)).save(stream, 'PNG')
    stream.seek(0)
    response = owner.post(f'{API}/albums/{album_id}/media', data={'file':(stream,name), 'duplicateAction':'keep'})
    assert response.status_code == 201, response.json
    return response.json


def update(owner, item, **kwargs):
    return owner.patch(f'{API}/albums/{item["id"]}', json={**item, **kwargs})


def test_nested_navigation_names_and_cycle(owner):
    root = album(owner)
    child = album(owner, 'same', root['id'])
    leaf = album(owner, 'same', child['id'])
    result = owner.get(f'{API}/albums?parent={leaf["id"]}').json
    assert [a['id'] for a in result['path']] == [root['id'],child['id'],leaf['id']]
    assert result['items'] == []
    duplicate = owner.post(API+'/albums', json={'name':'same','parentId':root['id']})
    assert duplicate.status_code == 409
    assert update(owner, root, parentId=leaf['id']).status_code == 409
    assert update(owner, child, parentId=child['id']).status_code == 409
    another = album(owner,'other root')
    moved = update(owner,child,parentId=another['id'])
    assert moved.status_code == 200
    path = owner.get(f'{API}/albums?parent={leaf["id"]}').json['path']
    assert [a['id'] for a in path] == [another['id'],child['id'],leaf['id']]
    assert update(owner,child,name='stale').status_code == 409


def test_permission_inheritance_and_all_media_variants(owner, other, guest):
    root = album(owner)
    child = album(owner,'public child',root['id'],'public')
    photo = upload(owner,child['id'])
    assert photo['status'] == 'pending'
    assert run_one(config.config['data_dir'])
    cover = owner.get(f'{API}/albums?parent={root["id"]}').json['items'][0]['cover']
    assert cover == f'{API}/media/{photo["id"]}/thumb'
    for viewer in (other, guest):
        assert all(a['id'] != root['id'] for a in viewer.get(API+'/albums').json['items'])
        assert viewer.get(f'{API}/albums?parent={child["id"]}').status_code == 404
        assert viewer.get(f'{API}/albums/{child["id"]}/media').status_code == 404
        for variant in ('thumb','preview','original'):
            assert viewer.get(f'{API}/media/{photo["id"]}/{variant}').status_code == 404
        assert viewer.get(photo['original'] + '?inline=1').status_code == 404
    root = update(owner, root, visibility='public').json
    assert guest.get(f'{API}/albums?parent={root["id"]}').json['items'][0]['cover'] == cover
    thumb_etag = None
    for variant in ('thumb','preview','original'):
        response = guest.get(f'{API}/media/{photo["id"]}/{variant}')
        assert response.status_code == 200
        if variant == 'original':
            assert 'no-store' in response.headers['Cache-Control']
        else:
            if variant == 'thumb':
                thumb_etag = response.headers['ETag']
            assert response.headers['Cache-Control'] == 'private, no-cache, must-revalidate'
            assert response.headers['ETag']
            cached = guest.get(f'{API}/media/{photo["id"]}/{variant}',
                               headers={'If-None-Match': response.headers['ETag']})
            assert cached.status_code == 304 and not cached.data
            assert cached.headers['Cache-Control'] == 'private, no-cache, must-revalidate'
    original = guest.get(photo['original'])
    inline = guest.get(photo['original'] + '?inline=1')
    assert inline.status_code == 200 and inline.data == original.data
    assert inline.headers['Content-Type'] == original.headers['Content-Type']
    assert inline.headers['Content-Disposition'].startswith('inline;')
    assert original.headers['Content-Disposition'].startswith('attachment;')
    assert 'no-store' in inline.headers['Cache-Control']
    db.session.execute(sa.update(Media).where(Media.post_id == photo['id']).values(status='pending'))
    db.session.commit()
    assert run_one(config.config['data_dir'])
    replaced = guest.get(cover, headers={'If-None-Match': thumb_etag})
    assert replaced.status_code == 200 and replaced.headers['ETag'] != thumb_etag
    thumb_etag = replaced.headers['ETag']
    root = update(owner,root,visibility='private').json
    denied = guest.get(f'{API}/media/{photo["id"]}/thumb',
                       headers={'If-None-Match': thumb_etag})
    assert denied.status_code == 404 and 'no-store' in denied.headers['Cache-Control']
    assert guest.get(photo['original'] + '?inline=1').status_code == 404
    assert other.post(f'{API}/albums/{child["id"]}/media',data={}).status_code in (400,404)
    assert update(other,child,name='stolen').status_code == 404
    assert guest.get('/data/posts/1.png').status_code == 404
    assert guest.get('/api/posts').status_code == 404


def test_private_children_counts_not_leaked(owner, other, guest):
    root = album(owner,visibility='public')
    album(owner,'public',root['id'],'public')
    album(owner,'secret',root['id'])
    for viewer in (other,guest):
        listing = viewer.get(API+'/albums').json['items']
        assert listing[0]['childCount'] == 1
        children = viewer.get(f'{API}/albums?parent={root["id"]}&scope=public').json['items']
        assert [a['name'] for a in children] == ['public']
    assert owner.get(API+'/albums?scope=mine').json['items'][0]['childCount'] == 2


def test_nested_covers_follow_visibility_and_moves(owner, guest):
    root = album(owner, 'root', visibility='public')
    branch = album(owner, 'branch', root['id'], 'public')
    leaf = album(owner, 'leaf', branch['id'])
    photo = upload(owner, leaf['id'])
    assert run_one(config.config['data_dir'])
    cover = f'{API}/media/{photo["id"]}/thumb'

    def root_cover(browser, album_id):
        return next(a['cover'] for a in browser.get(API+'/albums?scope=public').json['items']
                    if a['id'] == album_id)

    assert root_cover(owner, root['id']) is None
    assert root_cover(guest, root['id']) is None
    leaf = update(owner, leaf, visibility='public').json
    assert root_cover(guest, root['id']) == cover
    assert guest.get(cover).status_code == 200
    destination = album(owner, 'destination', visibility='public')
    branch = update(owner, branch, parentId=destination['id']).json
    assert root_cover(owner, root['id']) is None
    assert root_cover(guest, destination['id']) == cover
    branch = update(owner, branch, visibility='private').json
    assert root_cover(owner, destination['id']) is None
    assert root_cover(guest, destination['id']) is None
    assert guest.get(cover).status_code == 404


def test_worker_alpha_restart_and_failure(owner):
    root = album(owner)
    photo = upload(owner,root['id'])
    item = db.session.get(Media,photo['id'])
    item.status, item.claim, item.lease_until = 'processing','old-claim',now()-timedelta(seconds=1)
    db.session.commit()
    assert run_one(config.config['data_dir'])
    response = owner.get(f'{API}/media/{photo["id"]}/thumb')
    with Image.open(BytesIO(response.data)) as image:
        assert max(image.size) <= 480
        assert image.mode == 'RGBA'
        assert image.getextrema()[3][0] < 255
    assert not run_one(config.config['data_dir'])
    broken = upload(owner,root['id'])
    item = db.session.get(Media,broken['id'])
    from app.storage.keys import original_path
    path = original_path(config.config['data_dir'], item.storage_key)
    original = path.read_bytes()
    path.write_bytes(b'broken')
    db.session.remove()
    assert run_one(config.config['data_dir'])
    assert owner.get(f'{API}/albums/{root["id"]}/media').json['items'][0]['status'] == 'failed'
    path.write_bytes(original)
    assert owner.post(f'{API}/media/{broken["id"]}/retry').json['status'] == 'pending'
    assert run_one(config.config['data_dir'])
    assert owner.get(f'{API}/media/{broken["id"]}/preview').status_code == 200


def test_cursor_pages_are_bounded_and_disjoint(owner):
    root = album(owner)
    for i in range(26):
        album(owner,f'child {i}',root['id'])
    first = owner.get(f'{API}/albums?parent={root["id"]}&limit=24').json
    second = owner.get(f'{API}/albums?parent={root["id"]}&limit=24&after={first["next"]}').json
    assert len(first['items']) == 24 and len(second['items']) == 2
    assert not ({a['id'] for a in first['items']} & {a['id'] for a in second['items']})
    for i in range(5):
        upload(owner,root['id'],f'{i}.png')
    first = owner.get(f'{API}/albums/{root["id"]}/media?limit=3').json
    upload(owner,root['id'],'new while paging.png')
    second = owner.get(f'{API}/albums/{root["id"]}/media?limit=3&before={first["next"]}').json
    assert len(first['items']) == 3 and len(second['items']) == 2
    assert not ({a['id'] for a in first['items']} & {a['id'] for a in second['items']})
    newer = owner.get(f'{API}/albums/{root["id"]}/media?limit=2&after={second["items"][0]["id"]}').json
    assert [item['id'] for item in newer['items']] == [item['id'] for item in first['items'][1:]]
    assert newer['previous'] == newer['items'][0]['id']
    newest = owner.get(f'{API}/albums/{root["id"]}/media?limit=2&after={newer["previous"]}').json
    assert newest['previous'] is None and len(newest['items']) == 2
    assert owner.get(f'{API}/albums/{root["id"]}/media?before=5&after=2').status_code == 400
    assert owner.get(f'{API}/albums?limit=10000').status_code == 400


def test_concurrent_moves_cannot_create_cycle(app, owner):
    a,b = album(owner,'a'),album(owner,'b')
    def move(item, parent):
        browser = client(app)
        browser.post(API+'/login',json={'name':'owner','password':'testing-password'})
        return update(browser,item,parentId=parent).status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(move,a,b['id'])
        second = executor.submit(move,b,a['id'])
        assert sorted([first.result(),second.result()]) == [200,409]


def test_csrf_login_logout_and_bad_upload(app, owner, guest):
    raw = app.test_client()
    assert raw.post(API+'/albums',json={'name':'no csrf'}).status_code == 403
    assert guest.post(API+'/albums',json={'name':'no auth'}).status_code == 401
    assert guest.post(API+'/setup',json={}).status_code == 409
    assert guest.post(API+'/login',json={'name':'owner','password':'wrong'}).status_code == 401
    root = album(owner)
    response = owner.post(f'{API}/albums/{root["id"]}/media',data={'file':(BytesIO(b'not-image'),'x.png')})
    assert response.status_code == 400
    assert owner.get(f'{API}/albums/{root["id"]}/media').json['items'] == []
    photo = upload(owner,root['id'])
    assert owner.post(API+'/logout').status_code == 200
    assert owner.get(f'{API}/media/{photo["id"]}/original').status_code == 404
