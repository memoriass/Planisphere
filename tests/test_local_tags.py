"""Independent local-tag workflow, real relations, and visible-scope search."""
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from zoneinfo import ZoneInfo

import sqlalchemy as sa
import pytest
from sqlalchemy.orm import Session
from PIL import Image

from szurubooru import config, db
from szurubooru.model.post import PostTag
from szurubooru.model.tag import TagName
from szurubooru.model.tag_category import TagCategory
import app.metadata.local_tagger as local_tagger
import app.metadata.local_tag_review as local_tag_review
from app.metadata.local_tag_worker import run_one as run_local_tags
from database.models import LocalTagCandidate, LocalTagJob, LocalTagRejection, MetadataJob, now
from workers.runner import run_one as run_thumbnail
from test_flow import API, album, upload

BASE = API + '/admin/local-tags'
pytestmark = pytest.mark.usefixtures('local_model_ready')


def activate(owner, roots, **changes):
    current = owner.get(BASE).json
    draft = {**current['draft'], 'scope': {'albums': roots}, **changes}
    saved = owner.patch(BASE, json={'version': current['version'], 'draft': draft})
    assert saved.status_code == 200, saved.json
    preview = owner.post(BASE+'/activation-preview', json={'version': saved.json['version']})
    assert preview.status_code == 200, preview.json
    active = owner.post(BASE+'/activate', json={'previewId': preview.json['previewId'], 'confirm': True})
    assert active.status_code == 200, active.json
    return active.json


def choice(root, descendants=False):
    return {'albumId': root['id'], 'includeDescendants': descendants}


def test_local_manual_review_search_alias_categories_and_private_acl(owner, other, guest, monkeypatch):
    root = album(owner)
    photo = upload(owner, root['id'], 'private artwork.png')
    activate(owner, [choice(root)], reviewMode='all_manual')
    monkeypatch.setattr(local_tagger, 'infer', lambda *_args: [
        {'name': 'blue_eyes', 'category': 'general', 'score': 0.91},
        {'name': '1girl', 'category': 'general', 'score': 0.88},
        {'name': 'reimu_(touhou)', 'category': 'character', 'score': 0.94}])
    # Historical items require a separately confirmed backfill.
    assert run_thumbnail(config.config['data_dir'])
    preview = owner.post(BASE+'/backfill/preview', json={'version': 2})
    assert preview.status_code == 200 and preview.json['readyCount'] == 1
    task = owner.post(BASE+'/backfill', json={'previewId': preview.json['previewId'], 'confirm': True})
    assert task.status_code == 202
    assert run_local_tags()  # dispatch
    assert run_local_tags()  # inference
    assert owner.get(BASE+'/backfill').json['status'] == 'completed'
    pending = owner.get(f'{BASE}/media/{photo["id"]}').json
    assert len(pending['candidates']) == 3 and pending['tags'] == []
    review_tasks = owner.get(BASE+'/tasks', query_string={'state': 'review', 'limit': 20})
    assert review_tasks.status_code == 200, review_tasks.json
    assert [item['mediaId'] for item in review_tasks.json['items']] == [photo['id']]
    assert guest.get(BASE+'/tasks', query_string={'state': 'review'}).status_code == 401
    assert other.get(f'{BASE}/media/{photo["id"]}').status_code == 403
    assert guest.get(f'{BASE}/media/{photo["id"]}').status_code == 401
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataJob)) == 0

    candidates = {item['name']: item['id'] for item in pending['candidates']}
    reviewed = owner.post(BASE+'/candidates/batch', json={'confirm': True, 'actions': [
        {'candidateId': candidates['blue_eyes'], 'decision': 'accept'},
        {'candidateId': candidates['1girl'], 'decision': 'accept'},
        {'candidateId': candidates['reimu_(touhou)'], 'decision': 'reject'}]})
    assert reviewed.status_code == 200, reviewed.json
    assert [item['status'] for item in reviewed.json['items']] == ['applied', 'applied', 'rejected']
    assert owner.get(BASE+'/tasks', query_string={'state': 'review'}).json['items'] == []
    assert [item['mediaId'] for item in owner.get(BASE+'/tasks', query_string={
        'state': 'recent'}).json['items']] == [photo['id']]
    assert db.session.scalar(sa.select(sa.func.count()).select_from(LocalTagRejection)) == 1
    details = owner.get(f'{API}/media/{photo["id"]}/details').json
    assert set(details['tags']) == {'blue_eyes', '1girl'}
    assert guest.get(f'{API}/media/{photo["id"]}/details').status_code == 404
    assert [item['id'] for item in owner.get(API+'/explore', query_string={
        'scope': 'mine', 'q': 'tag:blue_eyes tag:1girl'}).json['items']] == [photo['id']]
    assert owner.get(API+'/explore', query_string={
        'scope': 'mine', 'q': 'tag:blue_eyes -tag:1girl'}).json['items'] == []
    assert guest.get(API+'/explore', query_string={'q': 'tag:blue_eyes'}).json['items'] == []
    assert guest.get(API+'/explore', query_string={'scope': 'mine'}).status_code == 401

    blue_id = db.session.scalar(sa.select(TagName.tag_id).where(TagName.name == 'blue_eyes'))
    alias_name = 'azure_' + uuid4().hex[:8]
    alias = TagName(alias_name, 1)
    alias.tag_id = blue_id
    db.session.add(alias)
    db.session.commit()
    assert [item['id'] for item in owner.get(API+'/explore', query_string={
        'scope': 'mine', 'q': f'tag:{alias_name}'}).json['items']] == [photo['id']]
    suggestion = owner.get(API+'/tags/suggest', query_string={'q': alias_name, 'scope': 'mine'}).json
    assert suggestion['items'][0]['name'] == 'blue_eyes'
    assert alias_name in suggestion['items'][0]['aliases']
    assert guest.get(API+'/tags/suggest', query_string={'q': alias_name}).json['items'] == []
    category_id = suggestion['items'][0]['categoryId']
    assert [item['id'] for item in owner.get(API+'/explore', query_string={
        'scope': 'mine', 'q': f'tagCategory:{category_id}'}).json['items']] == [photo['id']]


def test_auto_general_keeps_character_for_review_and_rejection_survives_rerun(owner, monkeypatch):
    root = album(owner)
    activate(owner, [choice(root)], reviewMode='auto_general')
    monkeypatch.setattr(local_tagger, 'infer', lambda *_args: [
        {'name': 'red_hair', 'category': 'general', 'score': 0.9},
        {'name': 'known_character', 'category': 'character', 'score': 0.95}])
    photo = upload(owner, root['id'], 'new artwork.png')
    assert run_thumbnail(config.config['data_dir'])
    assert run_local_tags()
    first = owner.get(f'{BASE}/media/{photo["id"]}').json
    assert {item['name'] for item in first['tags']} == {'red_hair'}
    statuses = {item['name']: item['status'] for item in first['candidates']}
    assert statuses == {'red_hair': 'applied', 'known_character': 'pending'}
    character = next(item for item in first['candidates'] if item['category'] == 'character')
    denied = owner.post(BASE+'/candidates/batch', json={'confirm': True, 'actions': [
        {'candidateId': character['id'], 'decision': 'reject'}]})
    assert denied.status_code == 200 and denied.json['items'][0]['status'] == 'rejected'
    current = owner.get(BASE).json
    activate(owner, [choice(root)], reviewMode='all_manual', generalThreshold=0.4)
    preview = owner.post(BASE+'/backfill/preview', json={'version': current['version'] + 1})
    assert preview.status_code == 200
    assert owner.post(BASE+'/backfill', json={'previewId': preview.json['previewId'],
                                            'confirm': True}).status_code == 202
    assert run_local_tags()
    assert run_local_tags()
    latest = owner.get(f'{BASE}/media/{photo["id"]}').json
    assert len([item for item in latest['candidates'] if item['name'] == 'known_character'
                and item['status'] == 'rejected']) == 2
    assert set(item['name'] for item in latest['tags']) == {'red_hair'}


def test_alpha_preparation_composites_white_without_changing_original():
    picture = Image.new('RGBA', (10, 6), (0, 0, 0, 0))
    picture.putpixel((5, 3), (20, 80, 200, 255))
    before = picture.tobytes()
    batch = local_tagger.prepare(picture, 16)
    assert batch.shape == (1, 16, 16, 3)
    assert tuple(batch[0, 0, 0]) == (255, 255, 255)
    assert picture.tobytes() == before


def test_local_tag_scope_delay_and_pause_are_independent(owner, monkeypatch):
    selected = album(owner, 'selected')
    sibling = album(owner, 'sibling')
    activate(owner, [choice(selected)], readyDelaySeconds=60)
    one = upload(owner, selected['id'], 'selected.png')
    two = upload(owner, sibling['id'], 'sibling.png')
    assert run_thumbnail(config.config['data_dir'])
    assert run_thumbnail(config.config['data_dir'])
    jobs = list(db.session.scalars(sa.select(LocalTagJob)))
    assert len(jobs) == 1 and jobs[0].media_id == one['id']
    assert 55 <= (jobs[0].next_at - now()).total_seconds() <= 61
    assert run_local_tags() is False
    assert owner.post(BASE+'/pause', json={'confirm': True}).json['paused']
    assert owner.get(BASE).json['summary']['queued'] == 1
    assert not owner.post(BASE+'/resume', json={'confirm': True}).json['paused']
    assert two['id'] not in {job.media_id for job in db.session.scalars(sa.select(LocalTagJob))}


def test_local_tag_worker_waits_for_its_daily_window(owner, monkeypatch):
    root = album(owner)
    local = now().astimezone(ZoneInfo('Asia/Taipei'))
    start = (local + timedelta(hours=2)).strftime('%H:%M')
    end = (local + timedelta(hours=3)).strftime('%H:%M')
    activate(owner, [choice(root)], schedule={'mode': 'daily', 'timezone': 'Asia/Taipei',
        'start': start, 'end': end, 'weekdays': []})
    photo = upload(owner, root['id'], 'windowed.png')
    assert run_thumbnail(config.config['data_dir'])
    monkeypatch.setattr(local_tagger, 'infer', lambda *_args: (_ for _ in ()).throw(
        AssertionError('inference started outside window')))
    assert run_local_tags()
    job = db.session.scalar(sa.select(LocalTagJob).where(LocalTagJob.media_id == photo['id']))
    assert job.status == 'queued' and job.next_at > now() + timedelta(hours=1)


def test_concurrent_character_review_reuses_one_controlled_category(owner, monkeypatch):
    root = album(owner)
    activate(owner, [choice(root)], reviewMode='all_manual')
    monkeypatch.setattr(local_tagger, 'infer', lambda *_args: [
        {'name': 'character_' + str(_args[1].post_id), 'category': 'character', 'score': 0.95}])
    photos = [upload(owner, root['id'], f'character-{index}.png') for index in range(2)]
    for _ in photos:
        assert run_thumbnail(config.config['data_dir'])
        assert run_local_tags()
    ids = [owner.get(f'{BASE}/media/{item["id"]}').json['candidates'][0]['id'] for item in photos]
    owner_id = owner.get(API+'/session').json['user']['id']

    def approve(candidate_id):
        with Session(bind=db._engine) as session:
            candidate = session.get(LocalTagCandidate, candidate_id)
            result = local_tag_review.apply_one(session, owner_id, candidate)
            session.commit()
            return result['status']

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(approve, ids)) == ['applied', 'applied']
    assert db.session.scalar(sa.select(sa.func.count()).select_from(TagCategory).where(
        TagCategory.name == '角色')) == 1


def test_local_model_failure_is_visible_not_an_empty_result(owner, monkeypatch):
    root = album(owner)
    activate(owner, [choice(root)])
    monkeypatch.setattr(local_tagger, 'infer', lambda *_args: (_ for _ in ()).throw(
        MemoryError('synthetic memory failure')))
    photo = upload(owner, root['id'], 'failure.png')
    assert run_thumbnail(config.config['data_dir'])
    assert run_local_tags()
    result = owner.get(f'{BASE}/media/{photo["id"]}').json
    assert result['tasks'][0]['status'] == 'failed'
    assert 'MemoryError' in result['tasks'][0]['error']
    assert result['candidates'] == []
