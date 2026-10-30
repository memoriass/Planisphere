"""Formal tag dictionary edits and merge references stay consistent."""
from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa

from szurubooru import db, config
from szurubooru.model import Tag
from szurubooru.model.post import PostTag
from szurubooru.model.tag import TagName, TagSuggestion, TagImplication
from database.models import Style, StyleTag
import app.metadata.metadata_apply as metadata_apply
from workers.runner import run_one
from test_flow import API, album, upload


def category(owner):
    response = owner.post(API + '/admin/tag-categories', json={
        'name': 'governance-' + uuid4().hex[:8], 'color': '#123abc', 'order': 5,
        'default': False, 'confirm': True})
    assert response.status_code == 201, response.json
    return response.json


def tag(owner, category_id, name, suggestions=(), implications=(), published=False):
    response = owner.post(API + '/admin/tags', json={
        'names': [name], 'categoryId': category_id, 'description': '',
        'suggestionIds': list(suggestions), 'implicationIds': list(implications),
        'published': published, 'confirm': True})
    assert response.status_code == 201, response.json
    return response.json


def test_category_names_alias_conflicts_and_relation_cycle(owner, other, guest):
    assert guest.get(API + '/admin/tag-categories').status_code == 401
    assert other.get(API + '/admin/tags').status_code == 403
    item = category(owner)
    assert item['name'].startswith('governance-') and item['color'] == '#123abc'
    changed = owner.patch(f'{API}/admin/tag-categories/{item["id"]}', json={
        'version': item['version'], 'name': item['name'] + '-new',
        'color': '#456def', 'order': 6, 'default': False, 'confirm': True})
    assert changed.status_code == 200 and changed.json['version'] == item['version'] + 1
    assert owner.patch(f'{API}/admin/tag-categories/{item["id"]}', json={
        'version': item['version'], 'name': 'stale', 'color': '#123abc',
        'order': 1, 'default': False, 'confirm': True}).status_code == 409
    leaf = tag(owner, item['id'], 'leaf_' + uuid4().hex[:8], published=True)
    parent = tag(owner, item['id'], 'parent_' + uuid4().hex[:8],
                 suggestions=[leaf['id']], implications=[leaf['id']])
    assert parent['suggestionIds'] == [leaf['id']]
    assert owner.patch(f'{API}/admin/tags/{leaf["id"]}', json={
        'version': leaf['version'], 'names': leaf['names'], 'categoryId': item['id'],
        'description': '', 'suggestionIds': [parent['id']],
        'implicationIds': [], 'published': True, 'confirm': True}).status_code == 400
    duplicate_case = owner.post(API + '/admin/tags', json={
        'names': [parent['names'][0].upper()], 'categoryId': item['id'],
        'description': '', 'suggestionIds': [], 'implicationIds': [],
        'published': False, 'confirm': True})
    assert duplicate_case.status_code == 409
    legacy = db.session.execute(sa.insert(Tag).values(category_id=item['id'], version=1,
        creation_time=datetime.now(timezone.utc).replace(tzinfo=None)).returning(Tag.tag_id)).scalar_one()
    suffix = uuid4().hex[:8]
    db.session.execute(sa.insert(TagName).values(tag_id=legacy, name='legacy space ' + suffix, order=0))
    db.session.commit()
    assert owner.post(API + '/admin/tags', json={
        'names': ['legacy_space_' + suffix], 'categoryId': item['id'], 'description': '',
        'suggestionIds': [], 'implicationIds': [], 'published': False,
        'confirm': True}).status_code == 409
    assert owner.get(API + '/admin/tags', query_string={'q': parent['names'][0]}).json['items'][0]['id'] == parent['id']
    assert owner.delete(f'{API}/admin/tag-categories/{item["id"]}', json={
        'version': changed.json['version'], 'confirm': True}).status_code == 409


def test_default_category_switch_and_guarded_deletion(owner):
    original_id = category(owner)['id']
    selected = category(owner)
    made_default = owner.patch(f'{API}/admin/tag-categories/{selected["id"]}', json={
        'version': selected['version'], 'name': selected['name'], 'color': selected['color'],
        'order': selected['order'], 'default': True, 'confirm': True})
    assert made_default.status_code == 200 and made_default.json['default'] is True
    categories = owner.get(API + '/admin/tag-categories').json['items']
    assert [item['id'] for item in categories if item['default']] == [selected['id']]
    assert owner.delete(f'{API}/admin/tag-categories/{selected["id"]}', json={
        'version': made_default.json['version'], 'confirm': True}).status_code == 409
    original = next(item for item in categories if item['id'] == original_id)
    restored = owner.patch(f'{API}/admin/tag-categories/{original["id"]}', json={
        'version': original['version'], 'name': original['name'], 'color': original['color'],
        'order': original['order'], 'default': True, 'confirm': True})
    assert restored.status_code == 200, restored.json
    updated = next(item for item in owner.get(API + '/admin/tag-categories').json['items']
                   if item['id'] == selected['id'])
    deleted = owner.delete(f'{API}/admin/tag-categories/{selected["id"]}', json={
        'version': updated['version'], 'confirm': True})
    assert deleted.status_code == 200 and deleted.json['deletedId'] == selected['id']


def test_tag_deletion_requires_no_references(owner):
    cat = category(owner)
    empty = tag(owner, cat['id'], 'delete_empty_' + uuid4().hex[:8])
    assert owner.delete(f'{API}/admin/tags/{empty["id"]}', json={
        'version': empty['version'] + 1, 'confirm': True}).status_code == 409
    assert owner.delete(f'{API}/admin/tags/{empty["id"]}', json={
        'version': empty['version'], 'confirm': True}).json == {'deletedId': empty['id']}
    child = tag(owner, cat['id'], 'delete_child_' + uuid4().hex[:8], published=True)
    parent = tag(owner, cat['id'], 'delete_parent_' + uuid4().hex[:8],
                 implications=[child['id']])
    for item in (child, parent):
        assert owner.delete(f'{API}/admin/tags/{item["id"]}', json={
            'version': item['version'], 'confirm': True}).status_code == 409


def test_merge_preview_rewrites_posts_styles_names_and_edges(owner, guest):
    root = album(owner, 'merge public', visibility='public')
    first = upload(owner, root['id'], 'first.png')
    second = upload(owner, root['id'], 'second.png')
    for _ in range(2):
        assert run_one(config.config['data_dir'])
    cat = category(owner)
    leaf = tag(owner, cat['id'], 'merge_leaf_' + uuid4().hex[:8], published=True)
    incoming = tag(owner, cat['id'], 'merge_incoming_' + uuid4().hex[:8])
    source = tag(owner, cat['id'], 'merge_source_' + uuid4().hex[:8],
                 suggestions=[leaf['id']], implications=[leaf['id']])
    target = tag(owner, cat['id'], 'merge_target_' + uuid4().hex[:8],
                 suggestions=[leaf['id']], implications=[leaf['id']])
    for model in (TagSuggestion, TagImplication):
        db.session.execute(sa.insert(model).values(parent_id=incoming['id'], child_id=source['id']))
        db.session.execute(sa.insert(model).values(parent_id=incoming['id'], child_id=target['id']))
    db.session.execute(sa.insert(TagSuggestion).values(parent_id=source['id'], child_id=target['id']))
    for post_id, tag_id in ((first['id'], source['id']), (second['id'], source['id']),
                            (first['id'], target['id'])):
        db.session.execute(sa.insert(PostTag).values(post_id=post_id, tag_id=tag_id))
    db.session.execute(sa.insert(StyleTag).values(style_id=3, tag_id=source['id']))
    db.session.execute(sa.insert(StyleTag).values(style_id=3, tag_id=target['id']))
    db.session.execute(sa.update(Style).where(Style.id == 3).values(enabled=True))
    db.session.commit()
    proposal = {'sourceId': source['id'], 'targetId': target['id'],
                'sourceVersion': source['version'], 'targetVersion': target['version']}
    preview = owner.post(API + '/admin/tags/merge-preview', json=proposal)
    assert preview.status_code == 200, preview.json
    assert preview.json['sourcePostCount'] == 2 and preview.json['duplicatePostCount'] == 1
    assert preview.json['styleIds'] == [3] and preview.json['duplicateStyleCount'] == 1
    assert preview.json['relationCounts'] == {'suggestions': 3, 'implications': 2}
    for kind in ('suggestions', 'implications'):
        changes = preview.json['relationEdges'][kind]
        assert {(item['fromId'], item['toId'], item['resultFromId'], item['resultToId'],
                 item['action']) for item in changes if item['action'] != 'removeSelfEdge'} == {
            (source['id'], leaf['id'], target['id'], leaf['id'], 'deduplicate'),
            (incoming['id'], source['id'], incoming['id'], target['id'], 'deduplicate')}
    removed = preview.json['relationEdges']['suggestions'][-1]
    assert (removed['fromId'], removed['toId'], removed['resultFromId'],
            removed['resultToId'], removed['action']) == (
        source['id'], target['id'], None, None, 'removeSelfEdge')
    assert removed['fromName'] == source['names'][0]
    db.session.execute(sa.insert(PostTag).values(post_id=second['id'], tag_id=target['id']))
    db.session.commit()
    assert owner.post(API + '/admin/tags/merge', json={
        'previewId': preview.json['previewId'], 'confirm': True}).status_code == 409
    refreshed = owner.post(API + '/admin/tags/merge-preview', json=proposal)
    assert refreshed.status_code == 200, refreshed.json
    merged = owner.post(API + '/admin/tags/merge', json={
        'previewId': refreshed.json['previewId'], 'confirm': True})
    assert merged.status_code == 200, merged.json
    assert source['names'][0] in merged.json['target']['names']
    assert owner.get(f'{API}/admin/tags/{source["id"]}').status_code == 404
    assert db.session.scalar(sa.select(sa.func.count()).select_from(PostTag).where(PostTag.tag_id == source['id'])) == 0
    assert db.session.scalar(sa.select(sa.func.count()).select_from(PostTag).where(PostTag.tag_id == target['id'])) == 2
    assert db.session.scalar(sa.select(sa.func.count()).select_from(StyleTag).where(StyleTag.tag_id == source['id'])) == 0
    assert db.session.scalar(sa.select(sa.func.count()).select_from(StyleTag).where(StyleTag.tag_id == target['id'])) == 1
    for model in (TagSuggestion, TagImplication):
        assert set(db.session.execute(sa.select(model.parent_id, model.child_id).where(
            model.parent_id.in_([target['id'], incoming['id']])))) == {
            (target['id'], leaf['id']), (incoming['id'], target['id'])}
    found = guest.get(API + '/explore', query_string={'q': 'tag:' + source['names'][0]})
    assert found.status_code == 200 and {item['id'] for item in found.json['items']} == {first['id'], second['id']}
    old_link = guest.get(API + '/explore', query_string={'includeTagIds': source['id']})
    assert old_link.status_code == 200 and {item['id'] for item in old_link.json['items']} == {first['id'], second['id']}


def test_merge_rejects_new_relation_cycle(owner):
    cat = category(owner)
    source = tag(owner, cat['id'], 'cycle_source_' + uuid4().hex[:8], published=True)
    middle = tag(owner, cat['id'], 'cycle_middle_' + uuid4().hex[:8],
                 implications=[source['id']], published=True)
    target = tag(owner, cat['id'], 'cycle_target_' + uuid4().hex[:8], implications=[middle['id']])
    proposal = {'sourceId': source['id'], 'targetId': target['id'],
                'sourceVersion': source['version'], 'targetVersion': target['version']}
    assert owner.post(API + '/admin/tags/merge-preview', json=proposal).status_code == 409


def test_merge_preview_rejects_alias_overflow(owner):
    cat = category(owner)
    source = tag(owner, cat['id'], 'aliases_source_' + uuid4().hex[:8])
    target = tag(owner, cat['id'], 'aliases_target_' + uuid4().hex[:8])
    for item in (source, target):
        names = [item['names'][0], *(item['names'][0] + '_' + str(i) for i in range(10))]
        changed = owner.patch(f'{API}/admin/tags/{item["id"]}', json={
            'version': item['version'], 'names': names, 'categoryId': cat['id'],
            'description': '', 'suggestionIds': [], 'implicationIds': [],
            'published': False, 'confirm': True})
        assert changed.status_code == 200, changed.json
        item.update(changed.json)
    response = owner.post(API + '/admin/tags/merge-preview', json={
        'sourceId': source['id'], 'targetId': target['id'],
        'sourceVersion': source['version'], 'targetVersion': target['version']})
    assert response.status_code == 409 and '20' in response.json['error']


def test_implications_apply_to_manual_and_candidate_writes_with_acl(owner, other):
    cat = category(owner)
    child = tag(owner, cat['id'], 'implied_' + uuid4().hex[:8], published=True)
    parent = tag(owner, cat['id'], 'parent_' + uuid4().hex[:8], implications=[child['id']])
    assert owner.patch(f'{API}/admin/tags/{child["id"]}', json={
        'version': child['version'], 'names': child['names'], 'categoryId': cat['id'],
        'description': '', 'suggestionIds': [], 'implicationIds': [],
        'published': False, 'confirm': True}).status_code == 409
    public = album(owner, 'available tags', visibility='public')
    sample = upload(owner, public['id'], 'sample.png')
    assert run_one(config.config['data_dir'])
    for tag_id in (parent['id'], child['id']):
        db.session.execute(sa.insert(PostTag).values(post_id=sample['id'], tag_id=tag_id))
    db.session.commit()
    own_album = album(other, 'private tags')
    own_photo = upload(other, own_album['id'], 'own.png')
    assert run_one(config.config['data_dir'])
    applied = other.post(f'{API}/media/{own_photo["id"]}/tags', json={
        'tagIds': [parent['id']], 'confirm': True})
    assert applied.status_code == 200 and set(applied.json['addedTagIds']) == {parent['id'], child['id']}
    alias = parent['names'][0] + '_alias'
    renamed = owner.patch(f'{API}/admin/tags/{parent["id"]}', json={
        'version': parent['version'], 'names': [parent['names'][0], alias],
        'categoryId': cat['id'], 'description': '', 'suggestionIds': [],
        'implicationIds': [child['id']], 'published': False, 'confirm': True})
    assert renamed.status_code == 200, renamed.json
    candidate_photo = upload(owner, public['id'], 'candidate.png')
    assert run_one(config.config['data_dir'])
    added = metadata_apply.append_tags(db.session, candidate_photo['id'],
                                       [{'name': alias.upper()}])
    db.session.commit()
    assert set(added) == {parent['id'], child['id']}
    hidden_child = tag(owner, cat['id'], 'private_implied_' + uuid4().hex[:8])
    changed = owner.patch(f'{API}/admin/tags/{parent["id"]}', json={
        'version': renamed.json['version'], 'names': renamed.json['names'],
        'categoryId': cat['id'], 'description': '', 'suggestionIds': [],
        'implicationIds': [child['id'], hidden_child['id']],
        'published': False, 'confirm': True})
    assert changed.status_code == 400
    published = owner.patch(f'{API}/admin/tags/{hidden_child["id"]}', json={
        'version': hidden_child['version'], 'names': hidden_child['names'],
        'categoryId': cat['id'], 'description': '', 'suggestionIds': [],
        'implicationIds': [], 'published': True, 'confirm': True})
    assert published.status_code == 200
    changed = owner.patch(f'{API}/admin/tags/{parent["id"]}', json={
        'version': renamed.json['version'], 'names': renamed.json['names'],
        'categoryId': cat['id'], 'description': '', 'suggestionIds': [],
        'implicationIds': [child['id'], hidden_child['id']],
        'published': False, 'confirm': True})
    assert changed.status_code == 200
    blocked_photo = upload(other, own_album['id'], 'blocked.png')
    assert run_one(config.config['data_dir'])
    result = other.post(f'{API}/media/{blocked_photo["id"]}/tags', json={
        'tagIds': [parent['id']], 'confirm': True})
    assert result.status_code == 200 and hidden_child['id'] in result.json['addedTagIds']


def test_batch_preview_add_remove_keeps_implied_child_and_rejects_stale(owner, other):
    cat = category(owner)
    child = tag(owner, cat['id'], 'batch_child_' + uuid4().hex[:8], published=True)
    parent = tag(owner, cat['id'], 'batch_parent_' + uuid4().hex[:8],
                 implications=[child['id']], published=True)
    root = album(owner, 'batch private')
    first = upload(owner, root['id'], 'first.png')
    second = upload(owner, root['id'], 'second.png')
    for _ in range(2):
        assert run_one(config.config['data_dir'])
    proposal = {'mediaIds': [first['id'], second['id']],
                'addTagIds': [parent['id']], 'removeTagIds': []}
    preview = owner.post(API + '/media/tags/batch-preview', json=proposal)
    assert preview.status_code == 200 and preview.json['willAddCount'] == 4
    assert other.post(API + '/media/tags/batch-preview', json=proposal).status_code == 404
    applied = owner.post(API + '/media/tags/batch', json={
        'previewId': preview.json['previewId'], 'confirm': True})
    assert applied.status_code == 200 and applied.json['mediaCount'] == 2
    for photo in (first, second):
        assert set(owner.get(f'{API}/media/{photo["id"]}/details').json['tagIds']) == {parent['id'], child['id']}
    remove = owner.post(API + '/media/tags/batch-preview', json={
        'mediaIds': [first['id'], second['id']], 'addTagIds': [],
        'removeTagIds': [parent['id']]})
    assert remove.status_code == 200 and remove.json['willRemoveCount'] == 2
    assert owner.post(API + '/media/tags/batch', json={
        'previewId': remove.json['previewId'], 'confirm': True}).status_code == 200
    for photo in (first, second):
        assert owner.get(f'{API}/media/{photo["id"]}/details').json['tagIds'] == [child['id']]
    stale = owner.post(API + '/media/tags/batch-preview', json={
        'mediaIds': [first['id'], second['id']], 'addTagIds': [],
        'removeTagIds': [child['id']]})
    assert stale.status_code == 200
    db.session.execute(sa.insert(PostTag).values(post_id=first['id'], tag_id=parent['id']))
    db.session.commit()
    assert owner.post(API + '/media/tags/batch', json={
        'previewId': stale.json['previewId'], 'confirm': True}).status_code == 409
    assert child['id'] in owner.get(f'{API}/media/{second["id"]}/details').json['tagIds']
