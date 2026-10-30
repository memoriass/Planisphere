from szurubooru import config
from workers.runner import run_one
from test_flow import API, album, upload, update


def test_homepage_settings_change_public_sample_and_survive_reload(owner, guest, other):
    public = album(owner, visibility='public')
    child = album(owner, parent=public['id'], visibility='public')
    private = album(owner, 'secret')
    direct = upload(owner, public['id'])
    nested = upload(owner, child['id'])
    upload(owner, private['id'])
    for _ in range(3):
        assert run_one(config.config['data_dir'])
    url = API + '/admin/settings/homepage'
    original = owner.get(url).json
    assert guest.get(url).status_code == 401
    assert other.get(url).status_code == 403
    values = {**original['values'], 'headline': 'New headline', 'primaryLabel': 'Open gallery',
              'primaryAction': 'public', 'sourceAlbumId': public['id'],
              'includeDescendants': False, 'photoCount': 6, 'speedPixelsPerSecond': 40, 'autoplay': False}
    saved = owner.patch(url, json={'version': original['version'], 'values': values})
    assert saved.status_code == 200 and saved.json['version'] == original['version'] + 1
    assert owner.get(url).json['values'] == values
    assert guest.get(API + '/site').json['homepage'] == values
    assert [p['id'] for p in guest.get(API + '/explore/sample?limit=18').json['items']] == [direct['id']]
    assert owner.patch(url, json={'version': original['version'], 'values': values}).status_code == 409
    assert owner.patch(url, json={'version': saved.json['version'], 'values': {**values, 'photoCount': 49}}).status_code == 400
    assert owner.patch(url, json={'version': saved.json['version'], 'values': {**values, 'sourceAlbumId': private['id']}}).status_code == 404
    values.update(includeDescendants=True)
    assert owner.patch(url, json={'version': saved.json['version'], 'values': values}).status_code == 200
    assert {p['id'] for p in guest.get(API + '/explore/sample').json['items']} == {direct['id'], nested['id']}
    update(owner, public, visibility='private')
    assert guest.get(API + '/explore/sample').json['items'] == []
