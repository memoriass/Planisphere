"""Scoped formal-tag discovery, managed styles and cookie-free personal API."""
from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import sqlalchemy as sa
from PIL import Image

from szurubooru import config, db
import app.metadata.metadata_apply as metadata_apply
import app.accounts.personal_tokens as personal_tokens
from database.models import Account, PersonalToken, now
from workers.runner import run_one
from szurubooru.model.tag import TagName
from test_flow import API, album, upload


def token(owner, scopes):
    created = owner.post(API+'/me/tokens', json={
        'name': 'integration', 'scopes': scopes,
        'expiresAt': (now() + timedelta(days=1)).isoformat(), 'confirm': True})
    assert created.status_code == 201, created.json
    return created.json


def auth(secret):
    return {'Authorization': 'Bearer ' + secret}


def image_file(name='api.png'):
    stream = BytesIO()
    Image.new('RGB', (32, 32), (200, 50, 20)).save(stream, 'PNG')
    stream.seek(0)
    return stream, name


def enable_style(owner, style_id, tag_ids, expected_count=None):
    current = next(item for item in owner.get(API+'/admin/styles').json['items'] if item['id'] == style_id)
    proposal = {**{key: current[key] for key in ('version', 'name', 'order')},
                'enabled': True, 'tagIds': tag_ids}
    preview = owner.post(f'{API}/admin/styles/{style_id}/preview', json=proposal)
    assert preview.status_code == 200, preview.json
    if expected_count is not None:
        assert preview.json['matchingMediaCount'] == expected_count
    result = owner.patch(f'{API}/admin/styles/{style_id}', json={
        'previewId': preview.json['previewId'], 'confirm': True})
    assert result.status_code == 200, result.json
    return result.json


def test_hash_tag_context_counts_and_managed_style_union(owner, other, guest):
    root = album(owner)
    child = album(owner, 'child', root['id'])
    one = upload(owner, child['id'], 'one.png')
    two = upload(owner, root['id'], 'two.png')
    three = upload(owner, root['id'], 'three.png')
    assert run_one(config.config['data_dir'])
    assert run_one(config.config['data_dir'])
    assert run_one(config.config['data_dir'])
    metadata_apply.append_tags(db.session, one['id'], [
        {'name': 'lava'}, {'name': 'red_hair'}])
    metadata_apply.append_tags(db.session, two['id'], [{'name': 'lava'}])
    metadata_apply.append_tags(db.session, three['id'], [{'name': 'red_hair'}])
    db.session.commit()
    other_root = album(other, 'other private')
    other_photo = upload(other, other_root['id'], 'other.png')
    assert run_one(config.config['data_dir'])
    metadata_apply.append_tags(db.session, other_photo['id'], [{'name': 'lava'}])
    db.session.commit()
    lava = db.session.scalar(sa.select(TagName.tag_id).where(TagName.name == 'lava'))
    red = db.session.scalar(sa.select(TagName.tag_id).where(TagName.name == 'red_hair'))
    alias_name = 'scarlet_' + uuid4().hex[:8]
    alias = TagName(alias_name, 1)
    alias.tag_id = red
    db.session.add(alias)
    translated = TagName('紅髮_' + uuid4().hex[:8], 2)
    translated.tag_id = red
    db.session.add(translated)
    db.session.commit()

    query = {'scope': 'mine', 'albumId': child['id'], 'q': '#lava'}
    assert [item['id'] for item in owner.get(API+'/explore', query_string=query).json['items']] == [one['id']]
    assert [item['id'] for item in owner.get(API+'/explore', query_string={
        **query, 'q': 'tag:lava'}).json['items']] == [one['id']]
    assert owner.get(API+'/explore', query_string={**query, 'q': '#lava -#red_hair'}).json['items'] == []
    assert guest.get(API+'/explore', query_string={**query, 'scope': 'public'}).status_code == 404
    assert guest.get(API+'/tags/suggest', query_string={'q': 'lav'}).json['items'] == []
    suggestion = owner.get(API+'/tags/suggest', query_string={
        'q': 'lav', 'scope': 'mine', 'albumId': root['id']}).json['items']
    assert suggestion[0]['usageCount'] == 2
    narrowed = owner.get(API+'/tags/suggest', query_string={
        'q': 'lav', 'scope': 'mine', 'albumId': root['id'],
        'contextQ': 'tag:red_hair'}).json['items']
    assert narrowed[0]['usageCount'] == 1
    assert owner.get(API+'/tags/suggest', query_string={
        'q': 'red hair', 'scope': 'mine'}).json['items'][0]['tagId'] == red
    assert owner.get(API+'/tags/suggest', query_string={
        'q': alias_name, 'scope': 'mine'}).json['items'][0]['tagId'] == red
    assert owner.get(API+'/tags/suggest', query_string={
        'q': 'hair', 'scope': 'mine'}).json['items'][0]['tagId'] == red
    assert owner.get(API+'/tags/suggest', query_string={
        'q': '紅髮', 'scope': 'mine'}).json['items'][0]['tagId'] == red
    assert [item['id'] for item in owner.get(API+'/explore', query_string={
        'scope': 'mine', 'includeTagIds': f'{lava},{red}',
        'albumId': root['id']}).json['items']] == [one['id']]
    assert [item['id'] for item in owner.get(API+'/explore', query_string={
        'scope': 'mine', 'includeTagIds': str(lava), 'excludeTagIds': str(red),
        'albumId': root['id']}).json['items']] == [two['id']]
    assert owner.get(API+'/styles', query_string={'scope': 'mine'}).json['items'] == []

    assert enable_style(owner, 1, [lava], expected_count=2)['version'] == 2
    enable_style(owner, 2, [red], expected_count=2)
    listed = owner.get(API+'/styles', query_string={
        'scope': 'mine', 'albumId': root['id'], 'q': 'tag:lava'}).json['items']
    assert {item['id']: item['usageCount'] for item in listed} == {1: 2, 2: 1}
    with_one = owner.get(API+'/styles', query_string={
        'scope': 'mine', 'albumId': root['id'], 'q': 'tag:lava', 'styleIds': '1'}).json['items']
    assert {item['id']: item['usageCount'] for item in with_one} == {1: 2, 2: 2}
    assert [item['id'] for item in owner.get(API+'/explore', query_string={
        'scope': 'mine', 'styleIds': '2', 'q': '#lava'}).json['items']] == [one['id']]
    assert {item['id'] for item in owner.get(API+'/explore', query_string={
        'scope': 'mine', 'styleIds': '1,2'}).json['items']} == {one['id'], two['id'], three['id']}
    assert owner.get(API+'/styles', query_string={'scope': 'public'}).json['items'][0]['usageCount'] == 0
    assert owner.get(API+'/tags/categories', query_string={
        'scope': 'mine', 'albumId': child['id']}).json['items'][0]['usageCount'] == 1


def test_cookie_free_token_upload_worker_read_and_strict_route_scopes(app, owner, other):
    root = album(owner)
    limited = token(owner, ['read'])
    full = token(owner, ['read', 'upload', 'album:write', 'tag:write'])
    api = app.test_client()
    read = auth(full['token'])
    assert api.get(API+'/explore', query_string={'scope': 'mine'}, headers=read).status_code == 200
    assert api.post(API+'/albums', json={'name': 'nope'}, headers=auth(limited['token'])).status_code == 403
    assert api.post(f'{API}/albums/{root["id"]}/media', data={'file': image_file()},
                    headers=auth(limited['token'])).status_code == 403
    assert api.get(API+'/me/tokens', headers=read).status_code == 403
    assert api.get(API+'/admin/styles', headers=read).status_code == 403
    assert api.get(API+'/explore', headers={'Authorization': 'Bearer invalid'}).status_code == 401
    assert api.get(API+'/explore', headers={'Authorization': 'Basic dummy'}).status_code == 401
    assert owner.get(API+'/explore', headers={'Authorization': 'Bearer invalid'}).status_code == 401

    made = api.post(API+'/albums', json={'name': 'api child', 'parentId': root['id'],
        'visibility': 'private'}, headers=read)
    assert made.status_code == 201, made.json
    child_id = made.json['id']
    uploaded = api.post(f'{API}/albums/{child_id}/media', data={'file': image_file()}, headers=read)
    assert uploaded.status_code == 201, uploaded.json
    media_id = uploaded.json['id']
    assert api.get(f'{API}/media/{media_id}/status', headers=read).json['status'] == 'pending'
    assert run_one(config.config['data_dir'])
    assert api.get(f'{API}/media/{media_id}/status', headers=read).json['status'] == 'ready'
    assert api.get(f'{API}/media/{media_id}/details', headers=read).status_code == 200
    assert api.get(f'{API}/media/{media_id}/original', headers=read).status_code == 200
    assert [item['id'] for item in api.get(API+'/explore', query_string={
        'scope': 'mine', 'albumId': child_id}, headers=read).json['items']] == [media_id]

    source = upload(owner, root['id'], 'tag source.png')
    assert run_one(config.config['data_dir'])
    metadata_apply.append_tags(db.session, source['id'], [{'name': 'api_tag'}])
    db.session.commit()
    tag_id = db.session.scalar(sa.select(TagName.tag_id).where(TagName.name == 'api_tag'))
    applied = api.post(f'{API}/media/{media_id}/tags', json={
        'tagIds': [tag_id], 'confirm': True}, headers=read)
    assert applied.status_code == 200 and applied.json['addedTagIds'] == [tag_id]
    assert [item['id'] for item in api.get(API+'/explore', query_string={
        'scope': 'mine', 'q': '#api_tag', 'albumId': child_id}, headers=read).json['items']] == [media_id]
    private_root = album(other, 'other tags')
    private_photo = upload(other, private_root['id'], 'private.png')
    metadata_apply.append_tags(db.session, private_photo['id'], [{'name': 'only_other_private'}])
    db.session.commit()
    private_tag_id = db.session.scalar(sa.select(TagName.tag_id).where(
        TagName.name == 'only_other_private'))
    assert api.post(f'{API}/media/{media_id}/tags', json={
        'tagIds': [private_tag_id], 'confirm': True}, headers=read).status_code == 400
    assert api.post(f'{API}/media/{media_id}/tags', json={
        'tagIds': [987654321], 'confirm': True}, headers=read).status_code == 400
    other_token = token(other, ['read'])
    assert api.get(f'{API}/media/{media_id}/original', headers=auth(other_token['token'])).status_code == 404
    assert api.get(f'{API}/media/{media_id}/thumb', headers=auth(other_token['token'])).status_code == 404
    assert api.get(API+'/tags/suggest', query_string={'q': 'api_tag', 'scope': 'mine'},
                   headers=auth(other_token['token'])).json['items'] == []
    listing = owner.get(API+'/me/tokens').json['items']
    assert all('token' not in item and 'digest' not in item for item in listing)
    assert next(item for item in listing if item['id'] == full['record']['id'])['lastUsedAt']
    assert owner.delete(API+'/me/tokens/'+full['record']['id']).status_code == 200
    assert api.get(API+'/explore', headers=read).status_code == 401


def test_token_expiry_disabled_account_quota_and_rate_limit(app, owner, monkeypatch):
    root = album(owner)
    created = token(owner, ['read', 'upload'])
    api = app.test_client()
    headers = auth(created['token'])
    account = db.session.get(Account, 1)
    account.quota_inherit, account.quota_bytes = False, 1
    db.session.commit()
    denied = api.post(f'{API}/albums/{root["id"]}/media', data={'file': image_file()}, headers=headers)
    assert denied.status_code == 409
    account = db.session.get(Account, 1)
    account.quota_bytes = None
    db.session.commit()
    monkeypatch.setitem(personal_tokens.RATE_LIMITS, 'read', 2)
    assert api.get(API+'/explore', headers=headers).status_code == 200
    assert api.get(API+'/explore', headers=headers).status_code == 200
    limited = api.get(API+'/explore', headers=headers)
    assert limited.status_code == 429 and int(limited.headers['Retry-After']) > 0
    record = db.session.get(PersonalToken, created['record']['id'])
    record.expires_at = now() - timedelta(seconds=1)
    db.session.commit()
    assert api.get(API+'/explore', headers=headers).status_code == 401
    fresh = token(owner, ['read'])
    account = db.session.get(Account, 1)
    account.enabled = False
    db.session.commit()
    assert api.get(API+'/explore', headers=auth(fresh['token'])).status_code == 401
