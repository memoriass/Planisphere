from io import BytesIO

from PIL import Image
import sqlalchemy as sa

from szurubooru import db
import database.models as models
from database.migrations import upgrade, VERSION
from test_flow import API


def picture():
    output = BytesIO()
    Image.new('RGB', (3000, 400), 'blue').save(output, 'PNG')
    output.seek(0)
    return output


def test_background_upload_color_persistence_and_removal(owner, guest):
    saved = owner.patch(API + '/admin/appearance', data={
        'color': '#ABCDEF', 'image': (picture(), 'background.png')})
    assert saved.status_code == 200
    assert saved.json['color'] == '#abcdef'
    db.session.remove()
    assert guest.get(API + '/site').json['appearance'] == saved.json
    response = guest.get(saved.json['image'])
    assert response.status_code == 200 and response.mimetype == 'image/webp'
    with Image.open(BytesIO(response.data)) as image:
        assert image.width == 2560 and image.height < 400
    changed = owner.patch(API + '/admin/appearance', data={'color': '#101010'})
    assert changed.json['image'] == saved.json['image']
    removed = owner.patch(API + '/admin/appearance', data={'color': '#f5f4ef', 'removeImage': 'true'})
    assert removed.json == {'color': '#f5f4ef', 'image': None}
    assert guest.get(saved.json['image']).status_code == 404


def test_background_permissions_validation_and_atomic_failure(app, owner, other, guest):
    original = owner.get(API + '/admin/appearance').json
    for browser, status in ((other, 403), (guest, 401)):
        assert browser.get(API + '/admin/appearance').status_code == status
        assert browser.patch(API + '/admin/appearance', data={'color': '#123456'}).status_code == status
    assert app.test_client().patch(API + '/admin/appearance', data={'color': '#123456'}).status_code == 403
    for data in ({'color': 'url(bad)'}, {'color': '#123456', 'removeImage': 'yes'},
                 {'color': '#123456', 'image': (BytesIO(b'<svg/>'), 'fake.png')},
                 {'color': '#123456', 'removeImage': 'true', 'image': (picture(), 'bg.png')}):
        assert owner.patch(API + '/admin/appearance', data=data).status_code == 400
        assert owner.get(API + '/admin/appearance').json == original
    large = owner.patch(API + '/admin/appearance', data={
        'color': '#123456', 'image': (BytesIO(b'x' * (10 * 1024**2 + 1)), 'large.png')})
    assert large.status_code == 413
    assert owner.get(API + '/admin/appearance').json == original


def test_upgrade_from_v1_preserves_accounts_and_settings(owner):
    user_id = owner.get(API + '/session').json['user']['id']
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.update(models.Account).values(quota_bytes=12345))
        connection.execute(sa.update(models.SiteSettings).values(name='Existing gallery'))
        models.SiteAppearance.__table__.drop(connection)
        # Recreate the v1 shape, not just its version marker on a current schema.
        connection.exec_driver_sql('ALTER TABLE gallery_invitation DROP COLUMN expires_at, DROP COLUMN max_uses, DROP COLUMN use_count')
        connection.exec_driver_sql('ALTER TABLE gallery_account DROP COLUMN storage_location_id, DROP COLUMN group_id, DROP COLUMN quota_inherit')
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN storage_location_id')
        connection.execute(sa.delete(models.SchemaVersion))
        connection.execute(sa.insert(models.SchemaVersion).values(version=1))
    assert upgrade(db._engine) == VERSION
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert connection.scalar(sa.select(models.Account.quota_bytes).where(models.Account.user_id == user_id)) == 12345
        assert connection.scalar(sa.select(models.SiteSettings.name)) == 'Existing gallery'
    assert owner.get(API + '/admin/appearance').json == {'color': '#f5f4ef', 'image': None}
