"""Automation uses synthetic uploads and the dedicated gallery_test database."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Thread

import sqlalchemy as sa

from szurubooru import config, db
import app.metadata.metadata_automation as metadata_automation
import app.metadata.metadata_backfill as metadata_backfill
import app.metadata.metadata_providers as metadata_providers
from database.models import ArtworkMetadata, MetadataAppliedChange, MetadataAutomationRun, MetadataCandidate, MetadataJob, MetadataJobItem, MetadataProvider
from app.metadata.metadata_worker import run_one as run_metadata
from workers.runner import run_one as run_thumbnail
from test_flow import API, album, upload
from conftest import client

BASE = API + '/admin/metadata/automation'


def activate(owner, root, providers=None, **changes):
    state = owner.get(BASE).json
    draft = {**state['draft'], 'scope': {'albumId': root['id'], 'includeDescendants': True},
             'providers': providers or ['filename'], **changes}
    saved = owner.patch(BASE, json={'version': state['version'], 'draft': draft})
    assert saved.status_code == 200, saved.json
    preview = owner.post(BASE+'/activation-preview', json={'version': saved.json['version']})
    assert preview.status_code == 200, preview.json
    result = owner.post(BASE+'/activate', json={'previewId': preview.json['previewId'], 'confirm': True})
    assert result.status_code == 200, result.json
    return result.json


def test_pause_keeps_new_upload_and_manual_fields(owner):
    root = album(owner)
    sibling = album(owner, 'sibling')
    activate(owner, root)
    assert owner.post(BASE+'/pause', json={'confirm': True}).status_code == 200
    photo = upload(owner, root['id'], '1-2 - Alice - Demo[pid=123].png')
    outside = upload(owner, sibling['id'], '1-2 - Alice - Outside[pid=124].png')
    assert run_thumbnail(config.config['data_dir'])
    assert run_thumbnail(config.config['data_dir'])
    run = db.session.scalar(sa.select(MetadataAutomationRun).where(MetadataAutomationRun.media_id == photo['id']))
    assert run and db.session.get(MetadataJob, run.job_id).policy_owner_id is not None
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataAutomationRun).where(
        MetadataAutomationRun.media_id == outside['id'])) == 0
    assert not run_metadata()
    manual = owner.patch(f'{API}/media/{photo["id"]}/metadata', json={
        'version': 0, 'title': 'Keep this title', 'creatorName': None,
        'sourceProvider': None, 'sourceId': None, 'sourceUrl': None,
        'pageIndex': None, 'sourcePublishedAt': None})
    assert manual.status_code == 200, manual.json
    assert owner.post(BASE+'/resume', json={'confirm': True}).status_code == 200
    assert run_metadata()
    record = db.session.get(ArtworkMetadata, photo['id'], populate_existing=True)
    assert record.title == 'Keep this title' and record.creator_name == 'Alice'
    assert record.manually_edited is True and record.source_id == '123'
    change = db.session.scalar(sa.select(MetadataAppliedChange).where(
        MetadataAppliedChange.media_id == photo['id'], MetadataAppliedChange.automatic.is_(True)))
    assert change.provider == 'filename' and 'creatorName' in change.fields
    candidate = db.session.scalar(sa.select(MetadataCandidate).where(MetadataCandidate.media_id == photo['id']))
    assert candidate.status == 'pending'
    assert not run_metadata()


def test_future_descendants_in_scope_but_other_owner_private_is_not(owner, other):
    root = album(owner)
    activate(owner, root)
    child = album(owner, 'future child', root['id'])
    grandchild = album(owner, 'future grandchild', child['id'])
    selected = upload(owner, grandchild['id'], '1-2 - Alice - Descendant.png')
    assert run_thumbnail(config.config['data_dir'])
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataAutomationRun).where(
        MetadataAutomationRun.media_id == selected['id'])) == 1
    outsider = album(other, 'private to other')
    outsider_photo = upload(other, outsider['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataAutomationRun).where(
        MetadataAutomationRun.media_id == outsider_photo['id'])) == 0
    from szurubooru.model import User
    stranger = db.session.get(User, other.get(API+'/session').json['user']['id'])
    stranger.rank = User.RANK_ADMINISTRATOR
    db.session.commit()
    state = owner.get(BASE).json
    forbidden = owner.patch(BASE, json={'version': state['version'], 'draft': {
        **state['draft'], 'scope': {'albumId': outsider['id'], 'includeDescendants': True}}})
    assert forbidden.status_code == 404


def test_backfill_cursor_over_twenty_and_two_provider_image_counts(owner):
    root = album(owner)
    for index in range(23):
        upload(owner, root['id'], f'archive-{index}.png')
        assert run_thumbnail(config.config['data_dir'])
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.enabled = True
    db.session.commit()
    activate(owner, root, ['filename', 'danbooru'], processNewUploads=False)
    preview = owner.post(BASE+'/backfill/preview', json={'version': owner.get(BASE).json['version']})
    assert preview.status_code == 200, preview.json
    assert preview.json['readyCount'] == 23
    created = owner.post(BASE+'/backfill', json={'previewId': preview.json['previewId'], 'confirm': True})
    assert created.status_code == 202, created.json
    task_id = created.json['id']
    assert metadata_backfill.dispatch_one(db.session)
    db.session.commit()
    first = owner.get(BASE+'/backfill').json
    assert first['queued'] == 20 and first['status'] == 'running'
    assert owner.post(f'{BASE}/backfill/{task_id}/pause', json={'confirm': True}).status_code == 200
    assert not metadata_backfill.dispatch_one(db.session)
    db.session.rollback()
    assert not run_metadata()
    assert owner.post(f'{BASE}/backfill/{task_id}/resume', json={'confirm': True}).status_code == 200
    assert metadata_backfill.dispatch_one(db.session)
    db.session.commit()
    result = owner.get(BASE+'/backfill').json
    assert result['queued'] == 23 and result['status'] == 'draining'
    assert result['total'] == 23 and result['completed'] == 0
    ids = sa.select(MetadataJob.id).where(MetadataJob.backfill_id == task_id)
    db.session.execute(sa.update(MetadataJobItem).where(MetadataJobItem.job_id.in_(ids)).values(status='ready'))
    metadata_backfill.finish_if_drained(db.session, db.session.scalar(ids.limit(1)))
    db.session.commit()
    result = owner.get(BASE+'/backfill').json
    assert result['status'] == 'completed' and result['completed'] == 23 and result['empty'] == 23


def test_backfill_cancel_drops_queued_external_work(owner, monkeypatch):
    root = album(owner)
    upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.enabled = True
    db.session.commit()
    activate(owner, root, ['danbooru'], processNewUploads=False)
    preview = owner.post(BASE+'/backfill/preview', json={'version': owner.get(BASE).json['version']}).json
    created = owner.post(BASE+'/backfill', json={'previewId': preview['previewId'], 'confirm': True}).json
    assert metadata_backfill.dispatch_one(db.session)
    db.session.commit()
    assert owner.get(BASE+'/backfill').json['status'] == 'draining'
    assert owner.post(f'{BASE}/backfill/{created["id"]}/pause', json={'confirm': True}).status_code == 200
    monkeypatch.setattr(metadata_providers, 'request', lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(AssertionError('paused/cancelled work transmitted')))
    assert not run_metadata()
    cancelled = owner.post(f'{BASE}/backfill/{created["id"]}/cancel', json={'confirm': True})
    assert cancelled.status_code == 200 and cancelled.json['status'] == 'cancelled'
    assert not run_metadata()
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataJobItem).where(
        MetadataJobItem.status == 'cancelled')) == 1


def test_backfill_counts_already_processed_new_upload(owner):
    root = album(owner)
    activate(owner, root)
    upload(owner, root['id'], '1-2 - Alice - Already Processed.png')
    assert run_thumbnail(config.config['data_dir'])
    assert run_metadata()
    preview = owner.post(BASE+'/backfill/preview', json={'version': owner.get(BASE).json['version']}).json
    created = owner.post(BASE+'/backfill', json={'previewId': preview['previewId'], 'confirm': True})
    assert created.status_code == 202, created.json
    assert metadata_backfill.dispatch_one(db.session)
    db.session.commit()
    result = owner.get(BASE+'/backfill').json
    assert result['status'] == 'completed' and result['total'] == 1
    assert result['queued'] == 0 and result['completed'] == 1


def test_backfill_snapshot_excludes_media_ready_after_preview(owner):
    root = album(owner)
    earlier = upload(owner, root['id'], 'old.png')
    assert run_thumbnail(config.config['data_dir'])
    later = upload(owner, root['id'], 'pending.png')
    activate(owner, root, processNewUploads=False)
    preview = owner.post(BASE+'/backfill/preview', json={'version': owner.get(BASE).json['version']}).json
    assert preview['matchedCount'] == 2 and preview['readyCount'] == 1
    created = owner.post(BASE+'/backfill', json={'previewId': preview['previewId'], 'confirm': True})
    assert created.status_code == 202, created.json
    assert run_thumbnail(config.config['data_dir'])
    assert metadata_backfill.dispatch_one(db.session)
    db.session.commit()
    runs = list(db.session.scalars(sa.select(MetadataAutomationRun.media_id)))
    assert runs == [earlier['id']]
    result = owner.get(BASE+'/backfill').json
    assert result['total'] == 1 and result['queued'] == 1
    assert later['id'] not in runs


def test_parallel_backfill_confirmation_allows_one_active(app, owner):
    root = album(owner)
    activate(owner, root, processNewUploads=False)
    browsers = [client(app), client(app)]
    for browser in browsers:
        assert browser.post(API+'/login', json={'name': 'owner', 'password': 'testing-password'}).status_code == 200
    version = owner.get(BASE).json['version']
    previews = []
    for browser in browsers:
        response = browser.post(BASE+'/backfill/preview', json={'version': version})
        assert response.status_code == 200, response.json
        previews.append(response.json['previewId'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda pair: pair[0].post(BASE+'/backfill', json={
            'previewId': pair[1], 'confirm': True}), zip(browsers, previews)))
    assert sorted(response.status_code for response in responses) == [202, 409]


def test_failed_automatic_job_retries_without_manual_allowlist(owner, monkeypatch):
    root = album(owner)
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.enabled = True
    db.session.commit()
    activate(owner, root, ['danbooru'])
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    monkeypatch.setattr(metadata_providers, 'request', lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(metadata_providers.ProviderError('synthetic failure')))
    assert run_metadata()
    run = db.session.scalar(sa.select(MetadataAutomationRun).where(MetadataAutomationRun.media_id == photo['id']))
    job = db.session.get(MetadataJob, run.job_id, populate_existing=True)
    assert job.status == 'failed'
    retried = owner.post(f'{API}/admin/metadata/jobs/{job.id}/retry', json={'confirm': True})
    assert retried.status_code == 200, retried.json
    assert retried.json['status'] == 'queued'


def test_provider_destination_reconfirmation_gets_new_run_version(owner):
    root = album(owner)
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.enabled = True
    db.session.commit()
    first = activate(owner, root, ['danbooru'])
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    old_run = db.session.scalar(sa.select(MetadataAutomationRun).where(
        MetadataAutomationRun.media_id == photo['id']))
    assert old_run.policy_version == first['activeVersion']
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.consent_revision += 1
    db.session.commit()
    current = owner.get(BASE).json
    assert current['needsConfirmation'] is True
    preview = owner.post(BASE+'/activation-preview', json={'version': current['version']})
    assert preview.status_code == 200, preview.json
    renewed = owner.post(BASE+'/activate', json={'previewId': preview.json['previewId'], 'confirm': True})
    assert renewed.status_code == 200, renewed.json
    assert renewed.json['activeVersion'] == first['activeVersion'] + 1
    backfill = owner.post(BASE+'/backfill/preview', json={'version': renewed.json['version']}).json
    created = owner.post(BASE+'/backfill', json={'previewId': backfill['previewId'], 'confirm': True})
    assert created.status_code == 202, created.json
    assert metadata_backfill.dispatch_one(db.session)
    db.session.commit()
    versions = list(db.session.scalars(sa.select(MetadataAutomationRun.policy_version).where(
        MetadataAutomationRun.media_id == photo['id']).order_by(MetadataAutomationRun.policy_version)))
    assert versions == [first['activeVersion'], renewed.json['activeVersion']]


def test_vision_loopback_auto_tags_and_destination_revision(owner):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            data = json.dumps({'choices': [{'message': {'content': json.dumps(
                {'title': 'Review title', 'tags': ['automatic_blue']})}}]}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        root = album(owner)
        provider = next(x for x in owner.get(API+'/admin/metadata/providers').json['items'] if x['provider'] == 'vision')
        configured = owner.patch(API+'/admin/metadata/providers/vision', json={
            'version': provider['version'], 'enabled': True,
            'baseUrl': f'http://127.0.0.1:{server.server_port}/v1', 'model': 'loopback',
            'apiKeyAction': 'replace', 'apiKey': 'synthetic', 'minimumIntervalSeconds': 1,
            'shortWindowBudget': 5, 'dailyBudget': 20, 'timeoutSeconds': 5,
            'maxRetries': 0, 'cooldownSeconds': 1, 'allowedAlbumIds': [], 'allowedUserIds': []})
        assert configured.status_code == 200, configured.json
        activate(owner, root, ['vision'])
        photo = upload(owner, root['id'], 'synthetic.png')
        assert run_thumbnail(config.config['data_dir'])
        assert run_metadata()
        assert len(seen) == 1
        assert seen[0]['messages'][0]['content'][1]['image_url']['url'].startswith('data:image/png;base64,')
        details = owner.get(f'{API}/media/{photo["id"]}/details').json
        assert 'automatic_blue' in details['tags']
        assert details['title'] is None
        activity = owner.get(BASE+'/activity?state=review').json
        assert len(activity['items']) == 1
        assert owner.get(BASE).json['summary']['review'] == 1
        changed = owner.patch(API+'/admin/metadata/providers/vision', json={
            'version': configured.json['version'], 'enabled': True,
            'baseUrl': f'http://127.0.0.1:{server.server_port}/v1', 'model': 'changed',
            'apiKeyAction': 'keep', 'minimumIntervalSeconds': 1,
            'shortWindowBudget': 5, 'dailyBudget': 20, 'timeoutSeconds': 5,
            'maxRetries': 0, 'cooldownSeconds': 1, 'allowedAlbumIds': [], 'allowedUserIds': []})
        assert changed.status_code == 200
        assert owner.get(BASE).json['needsConfirmation'] is True
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_pause_during_claimed_request_requeues_without_writing(owner, monkeypatch):
    root = album(owner)
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.enabled = True
    db.session.commit()
    activate(owner, root, ['danbooru'])
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    calls = []

    def request(*_args, **_kwargs):
        calls.append(1)
        if len(calls) == 1:
            paused = owner.post(BASE+'/pause', json={'confirm': True})
            assert paused.status_code == 200, paused.json
        return [metadata_providers.candidate('danbooru', 'md5', 1.0,
            sourceProvider='pixiv', sourceId='123', sourceUrl='https://www.pixiv.net/artworks/123')]

    monkeypatch.setattr(metadata_providers, 'request', request)
    assert run_metadata()
    assert len(calls) == 1
    assert owner.get(BASE).json['summary']['queued'] == 1
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataCandidate).where(
        MetadataCandidate.media_id == photo['id'])) == 0
    assert not run_metadata()
    assert owner.post(BASE+'/resume', json={'confirm': True}).status_code == 200
    setting = db.session.get(MetadataProvider, 'danbooru')
    setting.next_allowed_at = None
    setting.busy_until = None
    db.session.execute(sa.update(MetadataJobItem).where(MetadataJobItem.media_id == photo['id'])
                       .values(next_at=None))
    db.session.commit()
    assert run_metadata()
    assert len(calls) == 2
    assert db.session.scalar(sa.select(sa.func.count()).select_from(MetadataAppliedChange).where(
        MetadataAppliedChange.media_id == photo['id'])) == 1
