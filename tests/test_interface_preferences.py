"""Personal UI choices remain per-account and separate from upload defaults."""
from szurubooru import db

from test_flow import API

URL = API + '/me/interface-preferences'


def test_ui_preferences_save_reload_and_account_isolation(owner, other, guest):
    assert guest.get(URL).status_code == 401
    assert guest.patch(URL, json={'version': 0, 'values': {'locale': 'en', 'theme': 'dark'}}).status_code == 401
    defaults = {'version': 0, 'values': {'locale': 'zh-CN', 'theme': 'light'}}
    assert owner.get(URL).json == defaults
    assert other.get(URL).json == defaults
    upload_before = owner.get(API + '/me/upload-preferences').json

    saved = owner.patch(URL, json={'version': 0, 'values': {'locale': 'zh-TW', 'theme': 'dark'}})
    assert saved.status_code == 200 and saved.json == {
        'version': 1, 'values': {'locale': 'zh-TW', 'theme': 'dark'}}
    db.session.remove()
    assert owner.get(URL).json == saved.json
    assert other.get(URL).json == defaults
    assert owner.get(API + '/me/upload-preferences').json == upload_before

    assert owner.post(API + '/logout').status_code == 200
    owner.environ_base['HTTP_X_CSRF_TOKEN'] = owner.get(API + '/session').json['csrf']
    assert owner.post(API + '/login', json={'name': 'other', 'password': 'testing-password'}).status_code == 200
    assert owner.get(URL).json == defaults
    second = owner.patch(URL, json={'version': 0, 'values': {'locale': 'en', 'theme': 'light'}})
    assert second.status_code == 200 and second.json['version'] == 1
    assert owner.post(API + '/logout').status_code == 200
    owner.environ_base['HTTP_X_CSRF_TOKEN'] = owner.get(API + '/session').json['csrf']
    assert owner.post(API + '/login', json={'name': 'owner', 'password': 'testing-password'}).status_code == 200
    assert owner.get(URL).json == saved.json


def test_ui_preferences_reject_invalid_values_and_stale_version(owner):
    for data, code in (
        ({'version': 0, 'values': {'locale': 'fr', 'theme': 'light'}},
         'INTERFACE_PREFERENCES_INVALID_LOCALE'),
        ({'version': 0, 'values': {'locale': 'en', 'theme': 'auto'}},
         'INTERFACE_PREFERENCES_INVALID_THEME'),
        ({'version': True, 'values': {'locale': 'en', 'theme': 'dark'}},
         'INTERFACE_PREFERENCES_INVALID_PAYLOAD'),
        ({'version': 0, 'values': {'locale': 'en'}},
         'INTERFACE_PREFERENCES_INVALID_PAYLOAD'),
    ):
        result = owner.patch(URL, json=data)
        assert result.status_code == 400 and result.json['errorCode'] == code
    assert owner.get(URL).json['version'] == 0
    assert owner.patch(URL, json={'version': 0, 'values': {'locale': 'en', 'theme': 'dark'}}).status_code == 200
    stale = owner.patch(URL, json={'version': 0, 'values': {'locale': 'zh-TW', 'theme': 'light'}})
    assert stale.status_code == 409
    assert stale.json['errorCode'] == 'INTERFACE_PREFERENCES_VERSION_CONFLICT'
    assert owner.get(URL).json == {'version': 1, 'values': {'locale': 'en', 'theme': 'dark'}}
