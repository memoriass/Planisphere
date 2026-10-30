"""New-instance site files remain separate from private media and old DB blobs."""
from io import BytesIO

from PIL import Image
from szurubooru import config, db

from database.models import SiteAppearance, SiteBranding
from app.settings.site_assets import asset_path
from test_flow import API


def picture():
    output = BytesIO()
    Image.new('RGB', (320, 240), 'blue').save(output, 'PNG')
    return output.getvalue()


def test_site_assets_use_private_instance_files_and_public_routes(owner, guest, monkeypatch):
    monkeypatch.setitem(config.config, 'gallery_site_asset_storage', 'file')
    source = picture()
    background = owner.patch(API + '/admin/appearance', data={
        'color': '#123456', 'image': (BytesIO(source), 'background.png')})
    assert background.status_code == 200
    saved = owner.patch(API + '/admin/settings/branding', data={
        'version': '1', 'defaultLocale': 'en-US', 'timeZone': 'UTC',
        'overlayOpacity': '20', 'logo': (BytesIO(source), 'logo.png')})
    assert saved.status_code == 200
    appearance = db.session.get(SiteAppearance, 1)
    branding = db.session.get(SiteBranding, 1)
    assert appearance.image_data is None and branding.logo_data is None
    assert asset_path('background', appearance.image_digest).is_file()
    assert asset_path('logo', branding.logo_digest).is_file()
    assert guest.get(background.json['image']).status_code == 200
    assert guest.get(saved.json['values']['logo']).status_code == 200
