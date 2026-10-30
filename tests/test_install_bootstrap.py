"""First-admin authorization and resource paths on the isolated test database."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import sqlalchemy as sa

from szurubooru import db
from database.models import SiteSettings
from app.accounts.bootstrap import issue, token_file
from app.metadata.local_tagger import MODEL_REVISION, model_dir
from config.paths import PROJECT_ROOT, instance_root
from conftest import client


SETUP = '/api/gallery/setup'
DATA = {'siteName': 'New Gallery', 'name': 'first-admin',
        'password': 'testing-password', 'confirm': True}


def test_bootstrap_requires_local_token_then_closes(app):
    browser = client(app)
    assert browser.get('/api/gallery/bootstrap/status').json['needsSetup'] is True
    assert browser.post(SETUP, json=DATA).status_code == 403
    token = issue(db._engine)
    assert browser.post(SETUP, json=DATA, headers={'X-Gallery-Setup-Token': 'wrong'}).status_code == 403
    assert browser.post(SETUP, json=DATA, headers={'X-Gallery-Setup-Token': token},
                        environ_overrides={'REMOTE_ADDR': '192.0.2.10'}).status_code == 403
    saved = browser.post(SETUP, json=DATA, headers={'X-Gallery-Setup-Token': token})
    assert saved.status_code == 200 and saved.json['user']['admin'] is True
    assert db.session.get(SiteSettings, 1).name == 'New Gallery'
    assert not token_file().exists()
    assert browser.get('/api/gallery/bootstrap/status').json['needsSetup'] is False
    assert browser.post(SETUP, json=DATA, headers={'X-Gallery-Setup-Token': token}).status_code == 409
    assert browser.get('/api/gallery/admin/resources').status_code == 200
    assert client(app).get('/api/gallery/admin/resources').status_code == 401


def test_open_registration_cannot_preempt_first_administrator(app):
    db.session.execute(sa.update(SiteSettings).where(SiteSettings.id == 1).values(registration_mode='open'))
    db.session.commit()
    browser = client(app)
    attempted = browser.post('/api/gallery/register', json={
        'name': 'ordinary', 'password': 'testing-password'})
    assert attempted.status_code == 403
    token = issue(db._engine)
    assert browser.post(SETUP, json=DATA, headers={'X-Gallery-Setup-Token': token}).status_code == 200


def test_concurrent_first_administrator_has_one_winner(app):
    token = issue(db._engine)
    browsers = [client(app), client(app)]
    barrier = Barrier(2)

    def create(index):
        barrier.wait()
        return browsers[index].post(SETUP, json={**DATA, 'name': f'admin-{index}'},
                                    headers={'X-Gallery-Setup-Token': token}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(create, range(2))) == [200, 409]


def test_model_path_is_independent_of_cwd_and_supports_spaced_instance(tmp_path, monkeypatch):
    monkeypatch.delenv('GALLERY_INSTANCE_ROOT', raising=False)
    monkeypatch.delenv('GALLERY_WD_MODEL_DIR', raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr('config.paths.legacy_instance', lambda: True)
    assert model_dir() == PROJECT_ROOT / '.runtime' / 'wd-vit-tagger-v3' / MODEL_REVISION
    chosen = tmp_path / 'gallery instance with spaces'
    monkeypatch.setattr('config.paths.legacy_instance', lambda: False)
    monkeypatch.setenv('GALLERY_INSTANCE_ROOT', str(chosen))
    assert instance_root() == chosen
    assert model_dir() == chosen / 'models' / 'wd-vit-tagger-v3' / MODEL_REVISION
