from io import BytesIO
from pathlib import Path

from PIL import Image

from szurubooru import config
from workers.runner import run_one
from test_flow import API, upload


def image_bytes(fmt='PNG', size=(20, 30)):
    stream = BytesIO()
    Image.new('RGB', size, 'blue').save(stream, fmt)
    return stream.getvalue()


def send(owner, album_id, fmt='PNG', size=(20, 30)):
    return owner.post(f'{API}/albums/{album_id}/media', data={
        'file': (BytesIO(image_bytes(fmt, size)), f'image.{fmt.lower()}'), 'duplicateAction': 'keep'})


def test_upload_settings_change_actual_upload_album_and_variant_behavior(owner, guest, other):
    url = API + '/admin/settings/upload'
    original = owner.get(url).json
    assert original['values']['defaultVisibility'] == 'private'
    assert guest.get(url).status_code == 401
    assert other.get(url).status_code == 403
    values = {**original['values'], 'allowedFormats': ['PNG'], 'maxPixels': 1000,
              'thumbnailEdge': 128, 'previewEdge': 480, 'webpQuality': 50,
              'defaultVisibility': 'public', 'listPageSize': 12}
    for changed in ({'allowedFormats': []}, {'maxPixels': True}, {'thumbnailEdge': 1000},
                    {'previewEdge': 100}, {'webpQuality': 100}, {'listPageSize': 0}):
        assert owner.patch(url, json={'version': original['version'], 'values': {**values, **changed}}).status_code == 400
    saved = owner.patch(url, json={'version': original['version'], 'values': values})
    assert saved.status_code == 200 and saved.json['values'] == values
    assert owner.get(url).json['values'] == values
    assert owner.patch(url, json={'version': original['version'], 'values': values}).status_code == 409
    assert guest.get(API + '/site').json['upload'] == values

    created = owner.post(API + '/albums', json={'name': 'configured default'})
    assert created.status_code == 201 and created.json['visibility'] == 'public'
    album_id = created.json['id']
    assert send(owner, album_id, 'JPEG').status_code == 400
    assert send(owner, album_id, 'PNG', (900, 600)).status_code == 400
    assert send(owner, album_id).status_code == 201

    updated = {**values, 'maxPixels': 1_000_000}
    assert owner.patch(url, json={'version': saved.json['version'], 'values': updated}).status_code == 200
    photo = upload(owner, album_id)
    assert run_one(config.config['data_dir'])
    assert run_one(config.config['data_dir'])
    from szurubooru import db
    from database.models import Media
    item = db.session.get(Media, photo['id'])
    folder = Path(config.config['data_dir']) / item.variant_key
    with Image.open(folder / 'thumb.webp') as thumb, Image.open(folder / 'preview.webp') as preview:
        assert max(thumb.size) == 128
        assert max(preview.size) == 480
    db.session.remove()
    for _ in range(11):
        assert send(owner, album_id).status_code == 201
    page = owner.get(f'{API}/albums/{album_id}/media').json
    assert len(page['items']) == 12 and page['next'] is not None

    stopped = {**updated, 'enabled': False}
    current = owner.get(url).json
    assert owner.patch(url, json={'version': current['version'], 'values': stopped}).status_code == 200
    assert send(owner, album_id).status_code == 403
