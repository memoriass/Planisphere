"""Queue health is based on each worker group's heartbeat and actual job rows."""
import os
import time

from config.paths import resource_dirs
from test_flow import API, album, upload
from workers.runner import run_one
from szurubooru import config


def test_groups_are_independent_and_cover_queues(owner, guest):
    root = album(owner)
    upload(owner, root['id'])
    cache = resource_dirs()['cache']
    cache.mkdir(parents=True, exist_ok=True)
    for name in ('general', 'local-tags', 'all', 'analysis'):
        (cache / f'worker-heartbeat-{name}').touch()
    old = time.time() - 120
    for name in ('all', 'analysis'):
        os.utime(cache / f'worker-heartbeat-{name}', (old, old))
    response = owner.get(API + '/admin/resources')
    assert response.status_code == 200
    health = response.json['queues']
    assert health['heartbeatExpirySeconds'] == 60
    queues = {item['id']: item for item in health['items']}
    assert queues['thumbnail']['status'] == 'ready' and queues['thumbnail']['pendingCount'] == 1
    assert queues['thumbnail']['oldestPendingAgeSeconds'] is not None
    assert queues['metadata']['status'] == 'stale'
    assert queues['local_tags']['status'] == 'ready'
    assert queues['import']['status'] == 'ready'
    assert run_one(config.config['data_dir'])
    queues = {item['id']: item for item in owner.get(API + '/admin/resources').json['queues']['items']}
    assert queues['thumbnail']['pendingCount'] == 0 and queues['thumbnail']['lastSuccessfulAt']
    (cache / 'worker-heartbeat-analysis').touch()
    queues = {item['id']: item for item in owner.get(API + '/admin/resources').json['queues']['items']}
    assert queues['metadata']['status'] == 'ready' and 'analysis' in queues['metadata']['activeGroups']
    for name in ('general', 'local-tags', 'analysis'):
        os.utime(cache / f'worker-heartbeat-{name}', (old, old))
    (cache / 'worker-heartbeat-all').touch()
    queues = {item['id']: item for item in owner.get(API + '/admin/resources').json['queues']['items']}
    assert all(queues[name]['status'] == 'ready' and 'all' in queues[name]['activeGroups']
               for name in ('thumbnail', 'metadata', 'local_tags', 'import'))
    assert guest.get(API + '/admin/resources').status_code == 401
    assert 'queues' not in guest.get(API + '/bootstrap/status').json


def test_email_success_timestamp_only_after_delivery(owner, monkeypatch):
    from app.accounts import email_auth, email_settings
    from test_email_auth import enabled_smtp
    enabled_smtp()
    monkeypatch.setattr(email_settings, 'send_message', lambda *args: None)
    queued = owner.post(API + '/me/email/verification', json={
        'email': 'demo@example.test', 'currentPassword': 'testing-password', 'confirm': True})
    assert queued.status_code == 202
    before = {row['id']: row for row in owner.get(API + '/admin/resources').json['queues']['items']}
    assert before['email']['pendingCount'] == 1 and before['email']['lastSuccessfulAt'] is None
    assert email_auth.run_one()
    after = {row['id']: row for row in owner.get(API + '/admin/resources').json['queues']['items']}
    assert after['email']['pendingCount'] == 0 and after['email']['lastSuccessfulAt'] is not None
