import ipaddress

import sqlalchemy as sa

from test_flow import API
from szurubooru import db
from database.models import SiteSettings, UploadSettings


def test_proxy_settings_validate_persist_and_apply_headers(owner, guest, other):
    url = API + '/admin/settings/proxy'
    original = owner.get(url).json
    assert original['values']['allowedHosts'] == ['localhost', '127.0.0.1']
    assert guest.get(url).status_code == 401
    assert other.get(url).status_code == 403
    values = {**original['values'], 'externalBaseUrl': 'https://example.test',
              'allowedHosts': ['localhost', '127.0.0.1', 'example.test'],
              'trustedProxyCidrs': ['127.0.0.1/32'], 'forwardedFor': 'one',
              'forwardedProto': 'one', 'forwardedHost': 'ignore',
              'requireHttps': True, 'secureCookie': True}
    for changed in ({'allowedHosts': ['evil; return 200;']}, {'trustedProxyCidrs': ['not-a-network']},
                    {'externalBaseUrl': 'file:///etc/passwd'}, {'externalBaseUrl': 'https://unlisted.test'},
                    {'externalBaseUrl': 'https://example.test:bad'},
                    {'externalBaseUrl': 'https://example.test\n'},
                    {'forwardedFor': 'all'}):
        assert owner.patch(url, json={'version': original['version'], 'values': {**values, **changed}}).status_code == 400
    saved = owner.patch(url, json={'version': original['version'], 'values': values})
    assert saved.status_code == 200 and saved.json['values'] == values
    assert saved.json['effectiveValues']['trustedProxyCidrs'] == ['127.0.0.1/32']
    assert saved.json['effectiveValues']['secureCookie'] is True
    assert owner.get(url).json['values'] == values
    assert owner.patch(url, json={'version': original['version'], 'values': values}).status_code == 409
    snippets = owner.get(url + '/snippets').json
    assert 'server_name example.test' in snippets['nginx']
    assert 'REPLACE_VM_PRIVATE_IP:8787' in snippets['openresty']
    assert ':8088' not in snippets['openresty']
    assert 'proxy_cache off;' in snippets['openresty']
    assert 'proxy_next_upstream off;' in snippets['openresty']
    assert '127.0.0.1/32' in snippets['environment']
    assert snippets['openresty'].count('proxy_set_header X-Forwarded-Proto $scheme;') == 2
    assert guest.get(API + '/site').json['externalBaseUrl'] == 'https://example.test'
    assert guest.get(API + '/site', headers={'Host': 'evil.test'}).status_code == 403
    trusted = guest.get(API + '/site', headers={'Host': 'example.test', 'X-Forwarded-Proto': 'https',
                                               'X-Forwarded-For': '192.0.2.10'})
    assert trusted.status_code == 200
    diagnosis = owner.get(url, headers={'X-Forwarded-For': '192.0.2.10'}).json['diagnostics']
    assert diagnosis['tcpPeer'] == '127.0.0.1' and diagnosis['trustedProxy'] is True
    assert diagnosis['remoteAddress'] == '192.0.2.10'
    assert diagnosis['clientBodyTimeoutSeconds'] == 60
    assert diagnosis['applicationUploadRequestLimitBytes'] == 102 * 1024**2
    assert diagnosis['applicationBatchRequestLimitBytes'] == 202 * 1024**2
    assert diagnosis['waitressRequestLimitBytes'] == 202 * 1024**2
    assert diagnosis['maxUploadBytesTransport'] == 202 * 1024**2
    assert diagnosis['externalProxyStatus'] == 'not_detected'
    assert diagnosis['transportValuesSource'] == 'generated_snippet_example'
    assert 'client_max_body_size 211812352;' in owner.get(url + '/snippets').json['nginx']
    db.session.execute(sa.update(SiteSettings).values(max_upload_bytes=5 * 1024**2))
    db.session.execute(sa.update(UploadSettings).values(max_batch_bytes=8 * 1024**2))
    db.session.commit()
    adjusted = owner.get(url).json['diagnostics']
    assert adjusted['applicationUploadRequestLimitBytes'] == 7 * 1024**2
    assert adjusted['applicationBatchRequestLimitBytes'] == 10 * 1024**2
    assert adjusted['maxUploadBytesTransport'] == 10 * 1024**2
    assert 'client_max_body_size 10485760;' in owner.get(url + '/snippets').json['nginx']
    untrusted = guest.get(API + '/site', headers={'Host': 'example.test', 'X-Forwarded-Proto': 'https'},
                          environ_overrides={'REMOTE_ADDR': '192.0.2.9'})
    assert untrusted.status_code == 403
    assert guest.get(API + '/session', headers={'Host': 'example.test', 'X-Forwarded-Proto': 'https'}).headers['Set-Cookie'].find('Secure') >= 0


def test_proxy_defaults_can_be_saved_and_cookie_override_is_reported(owner, monkeypatch):
    url = API + '/admin/settings/proxy'
    original = owner.get(url).json
    values = {**original['values'], 'externalBaseUrl': 'https://example.test',
              'allowedHosts': ['localhost', '127.0.0.1', 'example.test'], 'secureCookie': True}
    saved = owner.patch(url, json={'version': original['version'], 'values': values})
    assert saved.status_code == 200
    monkeypatch.setenv('GALLERY_COOKIE_SECURE', 'false')
    details = owner.get(url).json
    assert details['fieldState']['secureCookie']['source'] == 'environment'
    assert details['values']['secureCookie'] is True
    assert details['effectiveValues']['secureCookie'] is False
    assert details['diagnostics']['secureCookieEffective'] is False
    monkeypatch.setenv('GALLERY_COOKIE_SECURE', '')
    empty_override = owner.get(url).json
    assert empty_override['fieldState']['secureCookie']['source'] == 'database'
    assert empty_override['effectiveValues']['secureCookie'] is True


def test_proxy_effective_values_follow_runtime_network_override(owner):
    url = API + '/admin/settings/proxy'
    owner.application.wsgi_app.networks = [ipaddress.ip_network('198.51.100.0/24')]
    details = owner.get(url).json
    assert details['values']['trustedProxyCidrs'] == []
    assert details['effectiveValues']['trustedProxyCidrs'] == ['198.51.100.0/24']
    assert details['fieldState']['trustedProxyCidrs']['source'] == 'environment'


def test_deep_spa_path_does_not_expose_reserved_routes(guest):
    assert guest.get('/gallery/public/deep').status_code == 200
    assert guest.get('/api/posts').status_code == 404
    assert guest.get('/data/secret').status_code == 404
