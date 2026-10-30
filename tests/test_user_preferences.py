from io import BytesIO

import sqlalchemy as sa

from test_flow import API, album
from test_groups import picture
from szurubooru import db
from database.models import UserUploadPreferences


def test_personal_defaults_are_validated_and_used(owner, other, guest):
    url = API + '/me/upload-preferences'
    assert guest.get(url).status_code == 401
    initial = owner.get(url).json
    assert initial['version'] == 0 and initial['values']['pasteMode'] == 'wait'
    assert initial['availableStorageLocations'] == [{'id': 1, 'name': '本机媒体', 'kind': 'local'}]
    assert initial['effectiveUploadLimits']['groupId'] == 1
    assert 'PNG' in initial['effectiveUploadLimits']['allowedFormats']
    assert initial['fieldState']['pasteMode']['effective'] == 'immediate'
    assert initial['fieldState']['clearPreviewAfterUpload']['effective'] == 'immediate'
    parent = album(owner, 'private parent')
    foreign = album(other, 'foreign')
    values = {'defaultAlbumId': parent['id'], 'defaultStorageLocationId': 1,
              'defaultVisibility': 'public', 'pasteMode': 'direct',
              'clearPreviewAfterUpload': True}
    denied = owner.patch(url, json={'version': 0, 'values': {**values,
                               'defaultAlbumId': foreign['id']}})
    assert denied.status_code == 400 and '默认相册须属于当前账号' in denied.json['error']
    saved = owner.patch(url, json={'version': 0, 'values': values})
    assert saved.status_code == 200, saved.json
    assert saved.json['effective']['defaultAlbumId'] == parent['id']
    assert saved.json['effective']['defaultStorageLocationId'] == 1
    assert owner.patch(url, json={'version': 0, 'values': values}).status_code == 409
    root = owner.post(API + '/albums', json={'name': 'default public', 'parentId': None})
    assert root.status_code == 201 and root.json['visibility'] == 'public'
    child = owner.post(API + '/albums', json={'name': 'under private', 'parentId': parent['id']})
    assert child.status_code == 201 and child.json['visibility'] == 'private'
    uploaded = owner.post(API + '/media/default', data={
        'file': (BytesIO(picture()), 'default.png')})
    assert uploaded.status_code == 201 and uploaded.json['albumId'] == parent['id']
    user_id = owner.get(API + '/session').json['user']['id']
    db.session.execute(sa.update(UserUploadPreferences).where(UserUploadPreferences.user_id == user_id)
                       .values(default_album_id=999999))
    db.session.commit()
    stale = owner.get(url).json
    assert stale['invalidFields'] == ['defaultAlbumId']
    assert stale['effective']['defaultAlbumId'] is None
    assert owner.post(API + '/media/default', data={
        'file': (BytesIO(picture()), 'default.png')}).status_code == 409
