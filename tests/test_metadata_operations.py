"""Focused tests for multi-scope scheduling, review, and synthetic diagnostics."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from threading import Thread
import uuid
from zoneinfo import ZoneInfo

import sqlalchemy as sa

from szurubooru import config, db
import app.metadata.metadata_schedule as metadata_schedule
import app.metadata.metadata_providers as metadata_providers
from database.models import ArtworkMetadata, MetadataAutomationRun, MetadataCandidate, MetadataJobItem, MetadataProvider, MetadataRejection, now
from app.metadata.metadata_worker import run_one as run_metadata
from workers.runner import run_one as run_thumbnail
from test_flow import API, album, upload
from test_metadata_enrichment import preview_and_queue

BASE = API + '/admin/metadata'
AUTO = BASE + '/automation'


def activate(owner, roots, **changes):
    current = owner.get(AUTO).json
    draft = {**current['draft'], 'scope': {'albums': roots}, **changes}
    saved = owner.patch(AUTO, json={'version': current['version'], 'draft': draft})
    assert saved.status_code == 200, saved.json
    preview = owner.post(AUTO+'/activation-preview', json={'version': saved.json['version']})
    assert preview.status_code == 200, preview.json
    enabled = owner.post(AUTO+'/activate', json={'previewId': preview.json['previewId'], 'confirm': True})
    assert enabled.status_code == 200, enabled.json
    return enabled.json


def choice(root, descendants=False):
    return {'albumId': root['id'], 'includeDescendants': descendants}


def test_multi_album_overlap_deduplicates_and_excludes_sibling(owner):
    root = album(owner, 'root')
    child = album(owner, 'child', root['id'])
    other_root = album(owner, 'other root')
    sibling = album(owner, 'unselected')
    selected = upload(owner, child['id'], 'child.png')
    selected_two = upload(owner, other_root['id'], 'other.png')
    excluded = upload(owner, sibling['id'], 'sibling.png')
    for _ in range(3):
        assert run_thumbnail(config.config['data_dir'])
    active = activate(owner, [choice(root, True), choice(child), choice(other_root), choice(root, True)],
                      processNewUploads=False)
    assert len(active['active']['scope']['albums']) == 3
    preview = owner.post(AUTO+'/backfill/preview', json={'version': active['version']})
    assert preview.status_code == 200 and preview.json['readyCount'] == 2
    created = owner.post(AUTO+'/backfill', json={'previewId': preview.json['previewId'], 'confirm': True})
    assert created.status_code == 202
    import app.metadata.metadata_backfill as metadata_backfill
    assert metadata_backfill.dispatch_one(db.session)
    db.session.commit()
    run_ids = set(db.session.scalars(sa.select(MetadataAutomationRun.media_id)))
    assert run_ids == {selected['id'], selected_two['id']}
    assert excluded['id'] not in run_ids


def test_weekly_cross_midnight_belongs_to_start_day():
    schedule = {'mode': 'weekly', 'timezone': 'Asia/Taipei', 'start': '23:00',
                'end': '02:00', 'weekdays': [1]}
    tz = ZoneInfo('Asia/Taipei')
    monday = datetime(2026, 10, 26, 23, 30, tzinfo=tz).astimezone(timezone.utc)
    tuesday = datetime(2026, 10, 27, 1, 30, tzinfo=tz).astimezone(timezone.utc)
    closed = datetime(2026, 10, 27, 2, 1, tzinfo=tz).astimezone(timezone.utc)
    assert metadata_schedule.window(schedule, monday)[0]
    assert metadata_schedule.window(schedule, tuesday)[0]
    opened, next_at = metadata_schedule.window(schedule, closed)
    assert not opened and next_at.astimezone(tz).date().isoformat() == '2026-11-02'


def test_closed_window_waits_without_processing(owner):
    root = album(owner)
    local = now().astimezone(ZoneInfo('Asia/Taipei'))
    start = (local + timedelta(hours=2)).strftime('%H:%M')
    end = (local + timedelta(hours=3)).strftime('%H:%M')
    activate(owner, [choice(root)], schedule={'mode': 'daily', 'timezone': 'Asia/Taipei',
        'start': start, 'end': end, 'weekdays': []})
    photo = upload(owner, root['id'], '1-2 - Artist - Windowed.png')
    assert run_thumbnail(config.config['data_dir'])
    assert run_metadata()
    work = db.session.scalar(sa.select(MetadataJobItem).where(MetadataJobItem.media_id == photo['id']))
    assert work.status == 'queued' and work.next_at > now() + timedelta(hours=1)
    assert owner.get(AUTO).json['runtime']['waitingReason'] == 'outside_window'
    assert db.session.get(ArtworkMetadata, photo['id']) is None


def test_request_started_in_window_keeps_result_after_window_closes(owner, monkeypatch):
    root = album(owner)
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.enabled = True
    db.session.commit()
    activate(owner, [choice(root)], providers=['danbooru'], schedule={
        'mode': 'daily', 'timezone': 'UTC', 'start': '10:00', 'end': '11:00', 'weekdays': []})
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    current = [datetime(2026, 10, 26, 10, 30, tzinfo=timezone.utc)]
    monkeypatch.setattr(metadata_schedule, 'now', lambda: current[0])
    calls = []

    def request(*_args, **_kwargs):
        calls.append(1)
        current[0] = datetime(2026, 10, 26, 11, 30, tzinfo=timezone.utc)
        return [metadata_providers.candidate('danbooru', 'md5', 1.0,
            sourceProvider='pixiv', sourceId='123', sourceUrl='https://www.pixiv.net/artworks/123')]

    monkeypatch.setattr(metadata_providers, 'request', request)
    assert run_metadata()
    work = db.session.scalar(sa.select(MetadataJobItem).where(MetadataJobItem.media_id == photo['id']))
    assert work.status == 'ready' and len(calls) == 1
    assert db.session.get(ArtworkMetadata, photo['id']).source_id == '123'


def test_ready_delay_and_provider_cooldown_are_visible(owner):
    root = album(owner)
    activate(owner, [choice(root)], readyDelaySeconds=60, readyJitterSeconds=0)
    photo = upload(owner, root['id'], 'delayed.png')
    assert run_thumbnail(config.config['data_dir'])
    work = db.session.scalar(sa.select(MetadataJobItem).where(MetadataJobItem.media_id == photo['id']))
    assert 55 <= (work.next_at - now()).total_seconds() <= 61
    state = owner.get(AUTO).json
    assert state['runtime']['waitingReason'] == 'ready_delay'
    assert state['runtime']['nextRunAt']
    assert not run_metadata()

    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.enabled = True
    db.session.commit()
    current = owner.get(AUTO).json
    draft = {**current['draft'], 'providers': ['danbooru'], 'readyDelaySeconds': 0}
    saved = owner.patch(AUTO, json={'version': current['version'], 'draft': draft})
    assert saved.status_code == 200
    preview = owner.post(AUTO+'/activation-preview', json={'version': saved.json['version']}).json
    assert owner.post(AUTO+'/activate', json={'previewId': preview['previewId'], 'confirm': True}).status_code == 200
    another = upload(owner, root['id'], 'cooldown.png')
    assert run_thumbnail(config.config['data_dir'])
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.next_allowed_at = now() + timedelta(minutes=2)
    db.session.commit()
    state = owner.get(AUTO).json
    assert state['runtime']['waitingReason'] == 'provider_cooldown'
    assert state['runtime']['nextRunAt']
    assert another['id'] != photo['id']


def test_all_manual_batch_partial_and_rejection_persists(owner):
    root = album(owner)
    activate(owner, [choice(root)], reviewMode='all_manual')
    photos = [upload(owner, root['id'], f'1-{index} - Artist - Work{index}[pid={100+index}].png')
              for index in range(3)]
    for _ in photos:
        assert run_thumbnail(config.config['data_dir'])
        assert run_metadata()
    assert all(db.session.get(ArtworkMetadata, photo['id']) is None for photo in photos)
    candidates = [owner.get(f'{BASE}/media/{photo["id"]}/candidates').json for photo in photos]
    assert all(row['mediaName'] and row['current']['version'] == 0 for row in candidates)
    ids = [row['items'][0]['id'] for row in candidates]
    response = owner.post(BASE+'/candidates/batch', json={'confirm': True, 'actions': [
        {'mediaId': photos[0]['id'], 'candidateId': ids[0], 'decision': 'accept',
         'version': 0, 'fields': ['title']},
        {'mediaId': photos[1]['id'], 'candidateId': ids[1], 'decision': 'reject', 'version': 0},
        {'mediaId': photos[2]['id'], 'candidateId': ids[2], 'decision': 'accept',
         'version': 1, 'fields': ['title']} ]})
    assert response.status_code == 200, response.json
    assert [item['status'] for item in response.json['items']] == ['applied', 'rejected', 'failed']
    assert db.session.get(ArtworkMetadata, photos[0]['id']).title == 'Work0'
    assert db.session.get(ArtworkMetadata, photos[1]['id']) is None
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataRejection)) == 1
    preview_and_queue(owner, photos[1]['id'], ['filename'])
    assert run_metadata()
    statuses = list(db.session.scalars(sa.select(MetadataCandidate.status).where(
        MetadataCandidate.media_id == photos[1]['id'])))
    assert statuses.count('rejected') >= 2


def test_reject_blocks_duplicate_pending_candidates_and_stale_apply(owner):
    root = album(owner)
    activate(owner, [choice(root)], reviewMode='all_manual')
    photo = upload(owner, root['id'], '1-1 - Artist - Duplicate.png')
    assert run_thumbnail(config.config['data_dir'])
    assert run_metadata()
    original = db.session.scalar(sa.select(MetadataCandidate).where(
        MetadataCandidate.media_id == photo['id']))
    duplicate = MetadataCandidate(id=uuid.uuid4().hex, media_id=photo['id'],
        provider=original.provider, matched_by=original.matched_by, score=original.score,
        values=original.values, provenance=original.provenance, status='pending',
        fingerprint=original.fingerprint)
    original_id, duplicate_id = original.id, duplicate.id
    db.session.add(duplicate)
    db.session.commit()
    rejected = owner.post(BASE+'/candidates/batch', json={'confirm': True, 'actions': [
        {'mediaId': photo['id'], 'candidateId': original_id, 'decision': 'reject', 'version': 0}]})
    assert rejected.status_code == 200 and rejected.json['items'][0]['status'] == 'rejected'
    assert db.session.get(MetadataCandidate, duplicate_id).status == 'rejected'
    stale = owner.post(f'{BASE}/media/{photo["id"]}/candidates/{duplicate_id}/apply', json={
        'version': 0, 'fields': ['title'], 'confirm': True})
    assert stale.status_code == 409
    repeated = owner.post(BASE+'/candidates/batch', json={'confirm': True, 'actions': [
        {'mediaId': photo['id'], 'candidateId': original_id, 'decision': 'reject', 'version': 0}]})
    assert repeated.status_code == 200 and repeated.json['items'][0]['status'] == 'rejected'


def test_synthetic_vision_diagnostics_use_saved_endpoint_and_shared_budget(owner):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            payload = json.dumps({'choices': [{'message': {'content': json.dumps(
                {'title': 'Synthetic blue card', 'tags': ['blue_card']})}}]}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        current = next(item for item in owner.get(BASE+'/providers').json['items'] if item['provider'] == 'vision')
        saved = owner.patch(BASE+'/providers/vision', json={
            'version': current['version'], 'enabled': False,
            'baseUrl': f'http://127.0.0.1:{server.server_port}/v1', 'model': 'loopback',
            'apiKeyAction': 'replace', 'apiKey': 'synthetic', 'minimumIntervalSeconds': 1,
            'randomExtraSeconds': 0, 'shortWindowBudget': 2, 'dailyBudget': 2,
            'timeoutSeconds': 5, 'maxRetries': 0, 'cooldownSeconds': 1,
            'allowedAlbumIds': [], 'allowedUserIds': []})
        assert saved.status_code == 200, saved.json
        first = owner.post(BASE+'/providers/vision/diagnostics', json={
            'confirmTransmission': True, 'mode': 'connection'})
        assert first.status_code == 200 and first.json['connection'] == 'passed'
        assert first.json['capability'] == 'not_tested'
        setting = db.session.get(MetadataProvider, 'vision')
        setting.next_allowed_at = None
        db.session.commit()
        second = owner.post(BASE+'/providers/vision/diagnostics', json={
            'confirmTransmission': True, 'mode': 'candidate'})
        assert second.status_code == 200 and second.json['capability'] == 'passed'
        assert len(seen) == 2
        assert all(item['messages'][0]['content'][1]['image_url']['url'].startswith('data:image/png;base64,')
                   for item in seen)
        setting = db.session.get(MetadataProvider, 'vision', populate_existing=True)
        assert setting.day_used == 2
        third = owner.post(BASE+'/providers/vision/diagnostics', json={
            'confirmTransmission': True, 'mode': 'candidate'})
        assert third.status_code == 200 and third.json['nextAllowedAt']
        assert len(seen) == 2
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_synthetic_diagnostics_share_retry_after_and_auth_pause(owner, monkeypatch):
    def limited(*_args, **_kwargs):
        raise metadata_providers.ProviderError('rate limited', retry_after=30, retryable=True)

    monkeypatch.setattr(metadata_providers, 'request', limited)
    first = owner.post(BASE+'/providers/danbooru/diagnostics', json={
        'confirmTransmission': True, 'mode': 'candidate'})
    assert first.status_code == 200 and first.json['connection'] == 'failed'
    setting = db.session.get(MetadataProvider, 'danbooru')
    assert setting.busy_until is None and setting.next_allowed_at > now() + timedelta(seconds=25)
    blocked = owner.post(BASE+'/providers/danbooru/diagnostics', json={
        'confirmTransmission': True, 'mode': 'candidate'})
    assert blocked.status_code == 200 and blocked.json['nextAllowedAt']

    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.next_allowed_at = None
    db.session.commit()

    def unauthorized(*_args, **_kwargs):
        raise metadata_providers.ProviderError('auth failed', auth_failure=True)

    monkeypatch.setattr(metadata_providers, 'request', unauthorized)
    failed = owner.post(BASE+'/providers/danbooru/diagnostics', json={
        'confirmTransmission': True, 'mode': 'candidate'})
    assert failed.status_code == 200 and failed.json['connection'] == 'failed' and failed.json['checkedAt'], failed.json
    assert db.session.get(MetadataProvider, 'danbooru').auth_paused
