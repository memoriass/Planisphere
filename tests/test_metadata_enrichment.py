"""Only synthetic files and loopback providers are used here."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from threading import Thread
from concurrent.futures import ThreadPoolExecutor
from time import sleep
from datetime import datetime, timezone
import uuid

import sqlalchemy as sa
from szurubooru import config, db
from szurubooru.model.post import PostTag
from szurubooru.model.tag import Tag, TagName
from szurubooru.model.tag_category import TagCategory
from szurubooru.model import User
import app.metadata.metadata_providers as metadata_providers
from database.models import MetadataCandidate
from app.metadata.metadata_worker import run_one as run_metadata
from workers.runner import run_one as run_thumbnail
from conftest import client
from test_flow import API, album, upload

BASE = API + '/admin/metadata'


def preview_and_queue(owner, media_id, providers):
    preview = owner.post(BASE+'/preview', json={
        'scope': {'mediaIds':[media_id]}, 'providers': providers})
    assert preview.status_code == 200, preview.json
    result = owner.post(BASE+'/jobs', json={'previewId': preview.json['previewId'], 'confirm':True})
    assert result.status_code == 202, result.json
    return result.json['jobId']


def test_filename_candidate_admin_gate_and_version(owner, other, guest):
    root = album(owner)
    photo = upload(owner, root['id'], '1-2 - Alice - Demo[pid=123].png')
    assert run_thumbnail(config.config['data_dir'])
    assert guest.get(BASE+'/providers').status_code == 401
    assert other.get(BASE+'/providers').status_code == 403
    assert other.post(BASE+'/preview', json={
        'scope':{'mediaIds':[photo['id']]}, 'providers':['filename']}).status_code == 403
    job_id = preview_and_queue(owner, photo['id'], ['filename'])
    assert run_metadata()
    assert owner.get(BASE+'/jobs/'+job_id).json['status'] == 'ready'
    candidate = owner.get(f'{BASE}/media/{photo["id"]}/candidates').json['items'][0]
    assert candidate['provider'] == 'filename'
    assert candidate['title'] == 'Demo' and candidate['sourceId'] == '123'
    assert other.get(f'{BASE}/media/{photo["id"]}/candidates').status_code == 403
    outsider = db.session.get(User, other.get(API+'/session').json['user']['id'])
    outsider.rank = User.RANK_ADMINISTRATOR
    db.session.commit()
    assert other.get(BASE+'/providers').status_code == 200
    assert other.get(f'{BASE}/media/{photo["id"]}/candidates').status_code == 404
    assert other.post(BASE+'/preview', json={
        'scope':{'mediaIds':[photo['id']]}, 'providers':['filename']}).status_code == 404
    url = f'{BASE}/media/{photo["id"]}/candidates/{candidate["id"]}/apply'
    assert owner.post(url, json={'version':9,'fields':['title'],'confirm':True}).status_code == 409
    applied = owner.post(url, json={
        'version':0, 'fields':['title','creatorName','sourceProvider','sourceId','sourceUrl'],
        'confirm':True})
    assert applied.status_code == 200, applied.json
    assert applied.json['metadataVersion'] == 1
    assert owner.get(f'{API}/media/{photo["id"]}/details').json['title'] == 'Demo'
    assert owner.post(url, json={'version':1,'fields':['title'],'confirm':True}).status_code == 409


def test_loopback_vision_candidate_tags_are_searchable(owner):
    requests_seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers['Content-Length'])
            data = json.loads(self.rfile.read(length))
            requests_seen.append((data, self.headers.get('Authorization')))
            payload = {'choices':[{'message':{'content':json.dumps({
                'title':'Blue synthetic card', 'tags':['blue_card','abstract_test']})}}]}
            encoded = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *_args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        root = album(owner, visibility='public')
        photo = upload(owner, root['id'], 'synthetic.png')
        assert run_thumbnail(config.config['data_dir'])
        uid = owner.get(API+'/session').json['user']['id']
        setting = next(item for item in owner.get(BASE+'/providers').json['items'] if item['provider'] == 'vision')
        result = owner.patch(BASE+'/providers/vision', json={
            'version':setting['version'], 'enabled':True,
            'baseUrl':f'http://127.0.0.1:{server.server_port}/v1', 'model':'loopback-vision',
            'apiKeyAction':'replace', 'apiKey':'synthetic-secret', 'minimumIntervalSeconds':1,
            'shortWindowBudget':3, 'dailyBudget':5, 'timeoutSeconds':5,
            'maxRetries':1, 'cooldownSeconds':1,
            'allowedAlbumIds':[root['id']], 'allowedUserIds':[uid]})
        assert result.status_code == 200, result.json
        assert result.json['apiKeyConfigured'] is True and 'apiKey' not in result.json
        connection = owner.post(BASE+'/providers/vision/test', json={'confirmTransmission':True})
        assert connection.status_code == 200, connection.json
        assert requests_seen[0][0]['messages'][0]['content'][1]['image_url']['url'].startswith('data:image/png;base64,')
        sleep(1.1)
        job_id = preview_and_queue(owner, photo['id'], ['vision'])
        assert run_metadata()
        assert owner.get(BASE+'/jobs/'+job_id).json['status'] == 'ready'
        candidate = owner.get(f'{BASE}/media/{photo["id"]}/candidates').json['items'][0]
        assert candidate['title'] == 'Blue synthetic card'
        assert candidate['creatorName'] is None and candidate['sourceId'] is None
        assert requests_seen[1][0]['messages'][0]['content'][1]['image_url']['url'].startswith('data:image/png;base64,')
        assert requests_seen[1][1] == 'Bearer synthetic-secret'
        assert owner.post(BASE+'/providers/vision/test', json={'confirmTransmission':True}).status_code == 429
        applied = owner.post(f'{BASE}/media/{photo["id"]}/candidates/{candidate["id"]}/apply',
                             json={'version':0, 'fields':['title','tags'], 'confirm':True})
        assert applied.status_code == 200, applied.json
        assert 'tags' in applied.json['appliedFields']
        details = owner.get(f'{API}/media/{photo["id"]}/details').json
        assert 'blue_card' in details['tags']
        found = owner.get(f'{API}/explore?q=tag:blue_card').json
        assert any(item['id'] == photo['id'] for item in found['items'])
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_provider_adapters_use_exact_md5_and_image_post(monkeypatch):
    calls = []

    class Response:
        status_code = 200
        headers = {}

        def __init__(self, payload):
            self.payload = payload

        def json(self):
            return self.payload

    def fake_get(url, **kwargs):
        calls.append(('get', url, kwargs))
        return Response({'md5':'a'*32, 'source':'https://www.pixiv.net/artworks/123',
                         'tag_string_general':'blue_sky solo'})

    def fake_post(url, **kwargs):
        calls.append(('post', url, kwargs))
        return Response({'header':{'status':0}, 'results':[
            {'header':{'similarity':'88.2'}, 'data':{'title':'Reported title',
             'ext_urls':['https://www.pixiv.net/artworks/456']}}]})

    monkeypatch.setattr(metadata_providers.requests, 'get', fake_get)
    monkeypatch.setattr(metadata_providers.requests, 'post', fake_post)
    setting = type('Setting', (), {'timeout_seconds':5})()
    danbooru = metadata_providers.request('danbooru', setting, digest='a'*32)
    assert danbooru[0]['values']['sourceId'] == '123'
    assert danbooru[0]['values']['creatorName'] is None
    assert calls[0][2]['params'] == {'md5':'a'*32}
    sauce = metadata_providers.request('saucenao', setting, key='synthetic-key', image=b'fake-png')
    assert sauce[0]['values']['title'] == 'Reported title'
    assert sauce[0]['score'] == 0.882
    assert calls[1][1] == 'https://saucenao.com/search.php'
    assert calls[1][2]['data']['api_key'] == 'synthetic-key'
    assert calls[1][2]['files']['file'][0] == 'query.png'


def test_preview_version_binding_and_queued_revalidation(owner, monkeypatch):
    root = album(owner)
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    uid = owner.get(API+'/session').json['user']['id']

    def configure(model):
        current = next(item for item in owner.get(BASE+'/providers').json['items']
                       if item['provider'] == 'vision')
        response = owner.patch(BASE+'/providers/vision', json={
            'version':current['version'], 'enabled':True,
            'baseUrl':'http://127.0.0.1:9/v1', 'model':model, 'apiKeyAction':'keep',
            'minimumIntervalSeconds':1, 'shortWindowBudget':3, 'dailyBudget':5,
            'timeoutSeconds':2, 'maxRetries':0, 'cooldownSeconds':1,
            'allowedAlbumIds':[root['id']], 'allowedUserIds':[uid]})
        assert response.status_code == 200, response.json

    configure('model-a')
    first = owner.post(BASE+'/preview', json={'scope':{'mediaIds':[photo['id']]},
                                               'providers':['vision']}).json['previewId']
    configure('model-b')
    assert owner.post(BASE+'/jobs', json={'previewId':first, 'confirm':True}).status_code == 409
    job_id = preview_and_queue(owner, photo['id'], ['vision'])
    configure('model-c')
    monkeypatch.setattr(metadata_providers, 'request', lambda *_args, **_kwargs:
                        (_ for _ in ()).throw(AssertionError('must not transmit')))
    assert run_metadata()
    assert owner.get(BASE+'/jobs/'+job_id).json['status'] == 'failed'


def test_parallel_confirmation_deduplicates_and_cancel(app, owner):
    root = album(owner)
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    browsers = [client(app), client(app)]
    for browser in browsers:
        assert browser.post(API+'/login', json={'name':'owner','password':'testing-password'}).status_code == 200
    previews = []
    for browser in browsers:
        result = browser.post(BASE+'/preview', json={
            'scope':{'mediaIds':[photo['id']]}, 'providers':['filename']})
        assert result.status_code == 200, result.json
        previews.append(result.json['previewId'])
    def confirm(pair):
        browser, preview_id = pair
        return browser.post(BASE+'/jobs', json={'previewId':preview_id,'confirm':True})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(confirm, zip(browsers, previews)))
    assert all(result.status_code == 202 for result in results)
    assert results[0].json['jobId'] == results[1].json['jobId']
    job_id = results[0].json['jobId']
    cancelled = owner.post(BASE+'/jobs/'+job_id+'/cancel')
    assert cancelled.status_code == 200
    assert cancelled.json['status'] == 'cancelled'
    assert not run_metadata()


def test_retry_after_keeps_failure_distinct_from_no_match(owner, monkeypatch):
    root = album(owner)
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    uid = owner.get(API+'/session').json['user']['id']
    setting = next(item for item in owner.get(BASE+'/providers').json['items'] if item['provider'] == 'vision')
    response = owner.patch(BASE+'/providers/vision', json={
        'version':setting['version'], 'enabled':True,
        'baseUrl':'http://127.0.0.1:9/v1', 'model':'retry-test', 'apiKeyAction':'keep',
        'minimumIntervalSeconds':1, 'shortWindowBudget':3, 'dailyBudget':5,
        'timeoutSeconds':2, 'maxRetries':1, 'cooldownSeconds':1,
        'allowedAlbumIds':[root['id']], 'allowedUserIds':[uid]})
    assert response.status_code == 200
    attempts = []

    def mock_request(*_args, **_kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise metadata_providers.ProviderError('provider rate limited', retry_after=1, retryable=True)
        return []

    monkeypatch.setattr(metadata_providers, 'request', mock_request)
    job_id = preview_and_queue(owner, photo['id'], ['vision'])
    assert run_metadata()
    first = owner.get(BASE+'/jobs/'+job_id).json
    assert first['status'] == 'queued' and first['nextAllowedAt']
    assert first['error'] == 'provider rate limited'
    assert not run_metadata()
    sleep(1.1)
    assert run_metadata()
    assert owner.get(BASE+'/jobs/'+job_id).json['status'] == 'ready'
    assert owner.get(f'{BASE}/media/{photo["id"]}/candidates').json['items'] == []


def test_aliases_add_one_real_tag_and_mismatched_source_is_rejected(owner):
    root = album(owner)
    photo = upload(owner, root['id'], 'synthetic.png')
    assert run_thumbnail(config.config['data_dir'])
    category = TagCategory(name='通用')
    category.default, category.color, category.order = True, '#808080', 1
    db.session.add(category)
    db.session.flush()
    tag = Tag()
    tag.category_id, tag.creation_time, tag.version = category.tag_category_id, datetime.now(timezone.utc).replace(tzinfo=None), 1
    db.session.add(tag)
    db.session.flush()
    suffix = uuid.uuid4().hex[:8]
    first_name, second_name = f'qa_blue_{suffix}', f'qa_azure_{suffix}'
    for name in (first_name, second_name):
        alias = TagName(name, 0)
        alias.tag_id = tag.tag_id
        db.session.add(alias)
    candidate = MetadataCandidate(id='a'*32, media_id=photo['id'], provider='vision',
                                  matched_by='vision', score=None,
                                  values={'title':None,'creatorName':None,'sourceProvider':None,
                                          'sourceId':None,'sourceUrl':None,
                                          'tags':[{'name':first_name,'category':'general'},
                                                  {'name':second_name,'category':'general'}]},
                                  provenance={'tags':{'provider':'vision','matchedBy':'vision'}})
    db.session.add(candidate)
    db.session.commit()
    url = f'{BASE}/media/{photo["id"]}/candidates/{candidate.id}/apply'
    result = owner.post(url, json={'version':0,'fields':['tags'],'confirm':True})
    assert result.status_code == 200, result.json
    assert db.session.scalar(sa.select(sa.func.count()).select_from(PostTag).where(
        PostTag.post_id == photo['id'])) == 1

    edited = owner.patch(f'{API}/media/{photo["id"]}/metadata', json={
        'version':0, 'title':None, 'creatorName':None, 'sourceProvider':'pixiv',
        'sourceId':'123', 'sourceUrl':'https://www.pixiv.net/artworks/123',
        'pageIndex':None, 'sourcePublishedAt':None})
    assert edited.status_code == 200, edited.json
    conflict = MetadataCandidate(id='b'*32, media_id=photo['id'], provider='saucenao',
                                 matched_by='image', score=0.9,
                                 values={'title':None,'creatorName':None,'sourceProvider':'pixiv',
                                         'sourceId':'456','sourceUrl':'https://www.pixiv.net/artworks/456',
                                         'tags':[]},
                                 provenance={'sourceId':{'provider':'saucenao','matchedBy':'image'}})
    db.session.add(conflict)
    db.session.commit()
    response = owner.post(f'{BASE}/media/{photo["id"]}/candidates/{conflict.id}/apply', json={
        'version':1,'fields':['sourceProvider','sourceId','sourceUrl'],'confirm':True})
    assert response.status_code == 409
    details = owner.get(f'{API}/media/{photo["id"]}/details').json
    assert details['sourceId'] == '123'


def test_auth_failure_pauses_provider_before_next_photo(owner, monkeypatch):
    root = album(owner)
    photos = [upload(owner, root['id'], f'synthetic-{index}.png') for index in range(2)]
    assert run_thumbnail(config.config['data_dir'])
    assert run_thumbnail(config.config['data_dir'])
    uid = owner.get(API+'/session').json['user']['id']
    setting = next(item for item in owner.get(BASE+'/providers').json['items'] if item['provider'] == 'vision')
    saved = owner.patch(BASE+'/providers/vision', json={
        'version':setting['version'], 'enabled':True,
        'baseUrl':'http://127.0.0.1:9/v1', 'model':'auth-test',
        'apiKeyAction':'replace','apiKey':'wrong-synthetic-key',
        'minimumIntervalSeconds':1,'shortWindowBudget':3,'dailyBudget':5,
        'timeoutSeconds':2,'maxRetries':1,'cooldownSeconds':1,
        'allowedAlbumIds':[root['id']],'allowedUserIds':[uid]})
    assert saved.status_code == 200

    calls = []

    class Denied:
        status_code = 401
        headers = {}

    def denied(_url, **_kwargs):
        calls.append(1)
        return Denied()

    monkeypatch.setattr(metadata_providers.requests, 'post', denied)
    preview = owner.post(BASE+'/preview', json={
        'scope':{'mediaIds':[item['id'] for item in photos]}, 'providers':['vision']})
    assert preview.status_code == 200
    job = owner.post(BASE+'/jobs', json={'previewId':preview.json['previewId'],'confirm':True}).json
    assert run_metadata()
    status = next(item for item in owner.get(BASE+'/providers').json['items'] if item['provider'] == 'vision')
    assert status['state'] == 'paused' and status['authPaused'] is True
    assert run_metadata()
    assert len(calls) == 1
    assert owner.get(BASE+'/jobs/'+job['jobId']).json['status'] == 'failed'
    fixed = owner.patch(BASE+'/providers/vision', json={
        'version':status['version'], 'enabled':True,
        'baseUrl':status['baseUrl'], 'model':status['model'],
        'apiKeyAction':'replace','apiKey':'new-synthetic-key',
        'minimumIntervalSeconds':status['minimumIntervalSeconds'],
        'shortWindowBudget':status['shortWindowBudget'],'dailyBudget':status['dailyBudget'],
        'timeoutSeconds':status['timeoutSeconds'],'maxRetries':status['maxRetries'],
        'cooldownSeconds':status['cooldownSeconds'],
        'allowedAlbumIds':status['allowedAlbumIds'],'allowedUserIds':status['allowedUserIds']})
    assert fixed.status_code == 200 and fixed.json['authPaused'] is False
