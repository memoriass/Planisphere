from io import BytesIO

from PIL import Image
import pytest

from test_flow import API


def png():
    stream = BytesIO()
    Image.new('RGBA', (600, 300), (30, 80, 190, 120)).save(stream, 'PNG')
    return stream.getvalue()


def form(version, **overrides):
    return {'version': str(version), 'defaultLocale': 'en-US', 'timeZone': 'UTC',
            'overlayOpacity': '35', **overrides}


def test_branding_assets_locale_timezone_and_overlay(owner, guest, other):
    url = API + '/admin/settings/branding'
    original = owner.get(url).json
    assert original['values'] == {'defaultLocale': 'zh-TW', 'timeZone': 'Asia/Taipei',
                                  'overlayOpacity': 0, 'logo': None, 'favicon': None}
    assert guest.get(url).status_code == 401
    assert other.get(url).status_code == 403
    for invalid in ({'timeZone': '../etc/passwd'}, {'defaultLocale': '<script>'},
                    {'overlayOpacity': '101'}, {'overlayOpacity': '1.5'}):
        assert owner.patch(url, data=form(original['version'], **invalid)).status_code == 400
    image = png()
    saved = owner.patch(url, data=form(original['version'], logo=(BytesIO(image), 'logo.png'),
                                       favicon=(BytesIO(image), 'favicon.png')))
    assert saved.status_code == 200, saved.json
    values = owner.get(url).json['values']
    assert values['defaultLocale'] == 'en-US' and values['timeZone'] == 'UTC'
    assert values['overlayOpacity'] == 35
    assert values['logo'] and values['favicon']
    assert guest.get(API + '/site').json['branding'] == values
    for name, mime, maximum in (('logo', 'image/webp', 512), ('favicon', 'image/png', 256)):
        result = guest.get(values[name])
        assert result.status_code == 200 and result.content_type == mime
        with Image.open(BytesIO(result.data)) as rendered:
            assert max(rendered.size) == maximum
            assert rendered.mode == 'RGBA'
    assert owner.patch(url, data=form(original['version'])).status_code == 409
    removed = owner.patch(url, data=form(saved.json['version'], removeLogo='true', removeFavicon='true'))
    assert removed.status_code == 200
    assert removed.json['values']['logo'] is None and removed.json['values']['favicon'] is None
    assert guest.get(API + '/site/logo').status_code == 404
    assert guest.get(API + '/site/favicon').status_code == 404


@pytest.mark.parametrize('locale', ['zh-CN', 'zh-Hans'])
def test_simplified_locale_round_trips_to_public_site(owner, guest, locale):
    url = API + '/admin/settings/branding'
    version = owner.get(url).json['version']
    saved = owner.patch(url, data=form(version, defaultLocale=locale))
    assert saved.status_code == 200, saved.json
    assert owner.get(url).json['values']['defaultLocale'] == locale
    assert guest.get(API + '/site').json['branding']['defaultLocale'] == locale
