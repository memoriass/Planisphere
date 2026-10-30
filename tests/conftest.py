"""Integration tests use a dedicated empty database, never the user's gallery."""
import os
import secrets
from pathlib import Path
import sys

import pytest
import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from szurubooru import config

test_database = os.environ.get("GALLERY_TEST_DATABASE")
test_name = sa.engine.make_url(test_database).database if test_database else None
if not test_name or not (test_name == "gallery_test" or test_name.startswith("gallery_test_")):
    raise RuntimeError("Set GALLERY_TEST_DATABASE to a dedicated gallery_test database")
config.config["database"] = test_database
config.config["secret"] = secrets.token_urlsafe(48)
from szurubooru import db
from szurubooru.model.base import Base
import database.models as models
from database.library_models import TRANSPARENCY_DEFAULTS, TransparencySettings
from database.maintenance_models import WatermarkSettings
from routes.web import create_app
from database.migrations import upgrade


@pytest.fixture
def local_model_ready(monkeypatch):
    """Workflow tests stub inference and readiness; no developer model cache required."""
    from app.metadata import local_tagger
    monkeypatch.setattr(local_tagger, 'verified_paths', lambda: [])


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('GALLERY_INSTANCE_ROOT', str(tmp_path / 'instance'))
    # The integration suite shares the previously verified local model cache;
    # instance paths remain isolated for tokens, media and site assets.
    from app.metadata.local_tagger import MODEL_REVISION
    monkeypatch.setenv('GALLERY_WD_MODEL_DIR', str(
        Path(__file__).resolve().parents[1] / '.runtime' / 'wd-vit-tagger-v3' / MODEL_REVISION))
    db.session.remove()
    Base.metadata.create_all(db._engine)
    upgrade(db._engine)
    with db._engine.begin() as connection:
        # Deliberately restricted to the named test database, checked above.
        connection.execute(sa.text('TRUNCATE "user" RESTART IDENTITY CASCADE'))
        connection.execute(sa.text('TRUNCATE pool_post, pool_name, pool, pool_category RESTART IDENTITY CASCADE'))
        connection.execute(sa.text('INSERT INTO pool_category (version,name,color,"default") VALUES (1,\'Gallery\',\'#6b7280\',true)'))
        connection.execute(sa.delete(models.MetadataProvider))
        for provider, interval in (('vision', 5), ('danbooru', 5), ('saucenao', 15)):
            connection.execute(sa.insert(models.MetadataProvider).values(
                provider=provider, minimum_interval_seconds=interval))
        connection.execute(sa.delete(models.AuthAttempt))
        connection.execute(sa.delete(models.TokenRateBucket))
        connection.execute(sa.delete(models.StylePreview))
        connection.execute(sa.delete(models.StyleTag))
        for style_id, name in enumerate(('二次元', '写实', '像素', '线稿', '水彩', '3D'), 1):
            connection.execute(sa.update(models.Style).where(models.Style.id == style_id)
                               .values(name=name, enabled=False, order=style_id, version=1))
        connection.execute(sa.delete(models.SiteSettings))
        connection.execute(sa.insert(models.SiteSettings).values(id=1))
        connection.execute(sa.update(TransparencySettings).where(TransparencySettings.id == 1)
                           .values(version=1, values=TRANSPARENCY_DEFAULTS))
        connection.execute(sa.update(WatermarkSettings).where(WatermarkSettings.id == 1)
                           .values(version=1, enabled=False, text='', position='bottom_right',
                                   opacity=45, font_size=24))
        connection.execute(sa.delete(models.SiteContentSettings))
        connection.execute(sa.insert(models.SiteContentSettings).values(id=1))
        connection.execute(sa.delete(models.SiteAppearance))
        connection.execute(sa.insert(models.SiteAppearance).values(id=1))
        connection.execute(sa.delete(models.HomepageSettings))
        connection.execute(sa.insert(models.HomepageSettings).values(id=1))
        connection.execute(sa.delete(models.ProxySettings))
        connection.execute(sa.insert(models.ProxySettings).values(id=1))
        connection.execute(sa.delete(models.UploadSettings))
        connection.execute(sa.insert(models.UploadSettings).values(id=1))
        connection.execute(sa.delete(models.SiteBranding))
        connection.execute(sa.insert(models.SiteBranding).values(id=1))
        connection.execute(sa.delete(models.EmailSettings))
        connection.execute(sa.insert(models.EmailSettings).values(id=1))
        connection.execute(sa.delete(models.GroupLocation))
        connection.execute(sa.update(models.GroupPolicy).values(default_group_id=1, guest_group_id=2, version=1))
        connection.execute(sa.delete(models.UploadGroup).where(models.UploadGroup.id > 2))
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id.in_([1, 2])).values(
            version=1, quota_mode='inherit', quota_bytes=None, max_upload_bytes=None,
            max_concurrent_uploads=None,
            upload_rate_limits={'minute': None, 'hour': None, 'day': None, 'week': None, 'month': None},
            allowed_formats=['JPEG', 'PNG', 'WEBP', 'GIF'], default_location_id=None))
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id == 1).values(name='一般用户'))
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id == 2).values(name='访客'))
        connection.execute(sa.text("SELECT setval(pg_get_serial_sequence('gallery_upload_group','id'), 2)"))
        connection.execute(sa.update(models.StoragePolicy).values(default_location_id=1, version=1))
        connection.execute(sa.delete(models.StorageLocation).where(models.StorageLocation.id != 1))
        connection.execute(sa.update(models.StorageLocation).where(models.StorageLocation.id == 1)
                           .values(name='本机媒体', last_tested_at=None, version=1, enabled=True,
                                   description='', capacity_bytes=None))
        connection.execute(sa.text("SELECT setval(pg_get_serial_sequence('gallery_storage_location','id'), 1)"))
    config.config["data_dir"] = str(tmp_path)
    application = create_app()
    application.config["TESTING"] = True
    yield application
    db.session.remove()


def client(app):
    result = app.test_client()
    token = result.get('/api/gallery/session').json['csrf']
    result.environ_base['HTTP_X_CSRF_TOKEN'] = token
    return result


@pytest.fixture
def owner(app):
    result = client(app)
    from app.accounts.bootstrap import issue
    token = issue(db._engine)
    assert result.post('/api/gallery/setup', json={
        'siteName':'Planisphere', 'name':'owner', 'password':'testing-password', 'confirm':True},
        headers={'X-Gallery-Setup-Token':token}).status_code == 200
    return result


@pytest.fixture
def other(app, owner):
    assert owner.post('/api/gallery/users', json={'name':'other','password':'testing-password'}).status_code == 201
    result = client(app)
    assert result.post('/api/gallery/login', json={'name':'other','password':'testing-password'}).status_code == 200
    return result


@pytest.fixture
def guest(app):
    return client(app)
