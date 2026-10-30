"""Confirmed, resumable directory imports use only a dedicated test database."""
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
import sqlalchemy as sa
from PIL import Image

from app.maintenance import directory_import_worker as worker
from app.media import media
from app.storage.keys import original_path
from database.core import Album, Media
from szurubooru import config, db
from test_flow import API, album, update, upload
from conftest import client


@pytest.fixture(autouse=True)
def allowed_test_sources(monkeypatch, tmp_path_factory):
    import json
    monkeypatch.setenv('GALLERY_IMPORT_ROOTS', json.dumps([str(tmp_path_factory.getbasetemp())]))


def test_isolated_instance_can_use_its_own_session_cookie(app, monkeypatch):
    from routes.web import create_app
    monkeypatch.setenv('GALLERY_SESSION_COOKIE_NAME', 'gallery_p1_test_session')
    isolated = create_app().test_client()
    response = isolated.get(API + '/session')
    assert response.status_code == 200
    assert 'gallery_p1_test_session=' in response.headers['Set-Cookie']


def png(color):
    out = BytesIO()
    Image.new('RGB', (20, 15), color).save(out, 'PNG')
    return out.getvalue()


def preview(owner, source, parent, visibility='private', policy='keep'):
    response = owner.post(API + '/admin/directory-imports/preview', json={
        'source': str(source), 'parentId': parent, 'visibility': visibility, 'duplicatePolicy': policy})
    assert response.status_code == 201, response.json
    return response.json


def act(owner, job, action, data=None):
    return owner.post(f'{API}/admin/directory-imports/{job}/{action}', json=data or {'confirm': True})


def items(owner, job):
    return owner.get(f'{API}/admin/directory-imports/{job}/items?limit=100').json['items']


def drain():
    for _ in range(100):
        if not worker.run_one():
            return
    pytest.fail('import queue did not drain')


def test_scan_confirm_hash_acl_pause_retry_and_nested_mapping(owner, other, guest, tmp_path_factory):
    root = album(owner, 'import target', visibility='private')
    source = tmp_path_factory.mktemp('import-src')
    nested = source
    for index in range(12):
        nested = nested / f'level-{index}'
    nested.mkdir(parents=True)
    original = png('red')
    (nested / 'one.png').write_bytes(original)
    (nested / 'two.png').write_bytes(original)
    (source / 'changed.png').write_bytes(png('blue'))
    (source / 'ignored.txt').write_text('ignored')
    before = db.session.scalar(sa.select(sa.func.count()).select_from(Media))
    snapshot = preview(owner, source, root['id'], visibility='private', policy='skip')
    job = snapshot['id']
    assert snapshot['status'] == 'preview' and snapshot['ignoredFiles'] == 1
    assert snapshot['duplicateEarlierCount'] == 1 and snapshot['effectivePublic'] is False
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Media)) == before
    assert guest.get(f'{API}/admin/directory-imports/{job}').status_code == 401
    assert other.get(f'{API}/admin/directory-imports/{job}').status_code == 403
    assert act(owner, job, 'confirm', {'confirm': True, 'visibility': 'public'}).status_code == 400
    assert act(owner, job, 'confirm', {'confirm': True, 'visibility': 'private'}).status_code == 200
    assert act(owner, job, 'pause').json['status'] == 'paused'
    assert not worker.run_one()
    assert act(owner, job, 'resume').json['status'] == 'queued'
    (source / 'changed.png').write_bytes(png('green'))
    drain()
    final = owner.get(f'{API}/admin/directory-imports/{job}').json
    rows = items(owner, job)
    assert final['status'] == 'failed'
    assert sorted(row['status'] for row in rows) == ['failed', 'imported', 'skipped']
    changed = next(row for row in rows if row['path'] == 'changed.png')
    assert '变化' in changed['error'] and changed['mediaId'] is None
    imported = next(row for row in rows if row['status'] == 'imported')
    media_row = db.session.get(Media, imported['mediaId'])
    assert original_path(config.config['data_dir'], media_row.storage_key).read_bytes() == original
    assert guest.get(f'{API}/media/{imported["mediaId"]}/original').status_code == 404
    folder_rows = owner.get(f'{API}/admin/directory-imports/{job}/folders?limit=100').json['items']
    assert len(folder_rows) == 12 and all(row['status'] == 'ready' for row in folder_rows)
    (source / 'changed.png').write_bytes(png('blue'))
    failed = owner.get(f'{API}/admin/directory-imports/{job}/items?status=failed').json['items']
    assert len(failed) == 1 and failed[0]['cursor'] == changed['cursor']
    assert owner.post(f'{API}/admin/directory-imports/{job}/items/{changed["cursor"]}/retry',
                      json={'confirm': True}).status_code == 200
    drain()
    assert owner.get(f'{API}/admin/directory-imports/{job}').json['status'] == 'completed'
    assert sorted(row['status'] for row in items(owner, job)) == ['imported', 'imported', 'skipped']


def test_existing_duplicates_are_owner_scoped(owner, other, tmp_path_factory):
    own = album(owner, 'own')
    other_album = album(other, 'other', visibility='public')
    foreign = png('orange')
    assert other.post(f'{API}/albums/{other_album["id"]}/media',
                      data={'file': (BytesIO(foreign), 'foreign.png'), 'duplicateAction': 'keep'}).status_code == 201
    existing = upload(owner, own['id'])
    source = tmp_path_factory.mktemp('import-owner')
    (source / 'foreign.png').write_bytes(foreign)
    row = db.session.get(Media, existing['id'])
    (source / 'own.png').write_bytes(original_path(config.config['data_dir'], row.storage_key).read_bytes())
    job = preview(owner, source, own['id'], policy='skip')
    assert job['duplicateOwnerCount'] == 1
    assert act(owner, job['id'], 'confirm', {'confirm': True, 'visibility': 'private'}).status_code == 200
    drain()
    rows = items(owner, job['id'])
    assert {row['path']: row['status'] for row in rows} == {'foreign.png': 'imported', 'own.png': 'skipped'}


def test_receipt_is_atomic_across_rollback_and_interruption(owner, tmp_path_factory, monkeypatch):
    target = album(owner, 'atomic')
    source = tmp_path_factory.mktemp('import-atomic')
    (source / 'one.png').write_bytes(png('purple'))
    job = preview(owner, source, target['id'])['id']
    assert act(owner, job, 'confirm', {'confirm': True, 'visibility': 'private'}).status_code == 200
    original = media.accept_upload

    def fail_before_commit(*args, **kwargs):
        receipt = kwargs['before_commit']
        def fail(session, item):
            receipt(session, item)
            raise ValueError('simulated before commit')
        kwargs['before_commit'] = fail
        return original(*args, **kwargs)

    monkeypatch.setattr(media, 'accept_upload', fail_before_commit)
    assert worker.run_one()
    assert items(owner, job)[0]['status'] == 'failed'
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Media)) == 0
    drain()
    assert act(owner, job, 'retry').status_code == 200

    def stop_after_commit(*args, **kwargs):
        original(*args, **kwargs)
        raise SystemExit('simulated process termination')

    monkeypatch.setattr(media, 'accept_upload', stop_after_commit)
    with pytest.raises(SystemExit):
        worker.run_one()
    monkeypatch.setattr(media, 'accept_upload', original)
    assert items(owner, job)[0]['status'] == 'imported'
    drain()
    assert owner.get(f'{API}/admin/directory-imports/{job}').json['status'] == 'completed'
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Media)) == 1


def test_cancel_resume_and_changed_ancestor(owner, tmp_path_factory):
    parent = album(owner, 'parent', visibility='public')
    child = album(owner, 'child', parent=parent['id'], visibility='public')
    source = tmp_path_factory.mktemp('unicode source 中文')
    (source / '图片.png').write_bytes(png('red'))
    wrong = owner.post(API + '/admin/directory-imports/preview', json={
        'source': str(source), 'parentId': child['id'], 'visibility': 'private', 'duplicatePolicy': 'keep'})
    assert wrong.status_code == 409
    public_preview = preview(owner, source, child['id'], visibility='public')
    assert public_preview['rootFileCount'] == 1 and public_preview['rootEffectivePublic'] is True
    first = public_preview['id']
    changed = update(owner, parent, visibility='private')
    assert changed.status_code == 200
    assert act(owner, first, 'confirm', {'confirm': True, 'visibility': 'public'}).status_code == 409
    second = preview(owner, source, child['id'], visibility='private')['id']
    assert act(owner, second, 'confirm', {'confirm': True, 'visibility': 'private'}).status_code == 200
    assert act(owner, second, 'cancel').json['status'] == 'cancelled'
    assert not worker.run_one()
    assert act(owner, second, 'resume').json['status'] == 'queued'
    drain()
    assert items(owner, second)[0]['status'] == 'imported'
    assert owner.get(f'{API}/admin/directory-imports/{second}/items?status=invalid').status_code == 400


def test_nested_names_and_symlink_are_not_followed(owner, tmp_path_factory):
    target = album(owner, 'unicode target')
    source = tmp_path_factory.mktemp('中文 directory')
    outside = tmp_path_factory.mktemp('outside-dir')
    (outside / 'outside.png').write_bytes(png('yellow'))
    for branch in ('甲', '乙'):
        folder = source / branch / '同名'
        folder.mkdir(parents=True)
        (folder / '图.png').write_bytes(png(branch == '甲' and 'red' or 'blue'))
    try:
        (source / 'outside-link').symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip('Windows symbolic link creation is not available to this user')
    job = preview(owner, source, target['id'])
    assert job['skippedLinks'] == 1
    assert {row['path'] for row in items(owner, job['id'])} == {'甲/同名/图.png', '乙/同名/图.png'}
    assert act(owner, job['id'], 'confirm', {'confirm': True, 'visibility': 'private'}).status_code == 200
    drain()
    assert all(row['status'] == 'imported' for row in items(owner, job['id']))
    folders = owner.get(f'{API}/admin/directory-imports/{job["id"]}/folders?limit=100').json['items']
    assert len([row for row in folders if row['name'] == '同名']) == 2


def test_private_ancestor_masks_public_target_and_changed_acl_stops_job(owner, guest, tmp_path_factory):
    ancestor = album(owner, 'private ancestor', visibility='private')
    target = album(owner, 'public child', parent=ancestor['id'], visibility='public')
    source = tmp_path_factory.mktemp('ancestor-acl')
    (source / 'one.png').write_bytes(png('red'))
    job = preview(owner, source, target['id'], visibility='public')
    assert job['rootFileCount'] == 1
    assert job['rootEffectivePublic'] is False and job['subfolderEffectivePublic'] is False
    assert act(owner, job['id'], 'confirm', {'confirm': True, 'visibility': 'public'}).status_code == 200
    assert update(owner, ancestor, visibility='public').status_code == 200
    assert worker.run_one()
    assert owner.get(f'{API}/admin/directory-imports/{job["id"]}').json['status'] == 'failed'
    assert items(owner, job['id'])[0]['status'] == 'pending'
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Media)) == 0
    assert guest.get(f'{API}/albums/{target["id"]}/media?scope=public').json['items'] == []


def test_acl_change_waits_for_receipt_transaction(app, owner, guest, tmp_path_factory, monkeypatch):
    target = album(owner, 'lock target', visibility='public')
    owner_id = db.session.get(Album, target['id']).owner_id
    source = tmp_path_factory.mktemp('acl-lock')
    (source / 'one.png').write_bytes(png('red'))
    job = preview(owner, source, target['id'], visibility='public')['id']
    assert act(owner, job, 'confirm', {'confirm': True, 'visibility': 'public'}).status_code == 200
    browser = client(app)
    assert browser.post(API + '/login', json={'name': 'owner', 'password': 'testing-password'}).status_code == 200
    reached, release, mutation_started = Event(), Event(), Event()
    original = worker.imports.check_parent
    calls = [0]

    def checked(session, item):
        original(session, item)
        calls[0] += 1
        if calls[0] == 2:
            reached.set()
            assert release.wait(10)

    def make_private():
        mutation_started.set()
        return update(browser, target, visibility='private').status_code

    monkeypatch.setattr(worker.imports, 'check_parent', checked)
    with ThreadPoolExecutor(max_workers=2) as pool:
        work = pool.submit(worker.run_one)
        assert reached.wait(10)
        try:
            with db._engine.begin() as connection:
                assert not connection.scalar(sa.text('SELECT pg_try_advisory_xact_lock(78124, :owner)'),
                                             {'owner': owner_id})
            change = pool.submit(make_private)
            assert mutation_started.wait(10)
            assert not change.done()
        finally:
            release.set()
        assert work.result(timeout=10)
        assert change.result(timeout=10) == 200
    row = items(owner, job)[0]
    assert row['status'] == 'imported'
    assert guest.get(f'{API}/media/{row["mediaId"]}/original').status_code == 404
