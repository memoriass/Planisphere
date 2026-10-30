"""M1: conservative source parsing, owner edits and migration behavior."""
import sqlalchemy as sa

from szurubooru import db
from app.media.artwork import parse
import database.models as models
from database.migrations import upgrade, VERSION
from test_flow import API, album, upload


def test_filename_rule_and_ambiguous_fallback():
    parsed = parse('302-12 - ATDAN- - Nightmare shop[pid=78077471].jpg')
    assert parsed['title'] == 'Nightmare shop'
    assert parsed['creatorName'] == 'ATDAN-'
    assert parsed['sourceId'] == '78077471'
    assert parsed['sourceUrl'] == 'https://www.pixiv.net/artworks/78077471'
    assert parsed['sourcePublishedAt'] is None
    assert parse('123456.png')['title'] is None
    assert parse('sunset - character.png')['metadataStatus'] == 'unparsed'
    assert parse('302-12 - person - title - extra[pid=42].png')['metadataStatus'] == 'ambiguous'
    assert parse('302-12 - person - title[pid=abc].png')['metadataStatus'] == 'ambiguous'


def test_artwork_fields_are_consistent_across_list_detail_and_search(owner, guest):
    root = album(owner, visibility='public')
    photo = upload(owner, root['id'], '302-12 - ATDAN- - Nightmare shop[pid=78077471].png')
    listed = owner.get(f'{API}/albums/{root["id"]}/media').json['items'][0]
    detailed = guest.get(f'{API}/media/{photo["id"]}/details').json
    assert all(listed[key] == detailed[key] for key in ('displayTitle', 'creatorName', 'sourceId', 'metadataVersion'))
    assert detailed['name'] == '302-12 - ATDAN- - Nightmare shop[pid=78077471].png'
    assert detailed['ownerName'] == 'owner'
    assert detailed['uploadOwner'] == {'id': owner.get(API + '/session').json['user']['id'], 'name': 'owner'}
    assert detailed['canEdit'] is False
    assert listed['canEdit'] is True


def test_owner_edit_optimistic_lock_and_acl(owner, other, guest):
    root = album(owner)
    photo = upload(owner, root['id'], 'plain name.png')
    url = f'{API}/media/{photo["id"]}/metadata'
    data = {'version': 0, 'title': 'Manual title', 'creatorName': 'Artist',
            'sourceProvider': 'pixiv', 'sourceId': '12345',
            'sourceUrl': 'https://www.pixiv.net/artworks/12345',
            'pageIndex': 2, 'sourcePublishedAt': None}
    assert other.patch(url, json=data).status_code == 404
    assert guest.patch(url, json=data).status_code == 401
    result = owner.patch(url, json=data)
    assert result.status_code == 200, result.json
    assert result.json['metadataVersion'] == 1 and result.json['displayTitle'] == 'Manual title'
    assert result.json['name'] == 'plain name.png' and result.json['metadataOrigin'] == 'manual'
    stale = owner.patch(url, json=data)
    assert stale.status_code == 409 and '作品资料已被修改' in stale.json['error']
    invalid_source = owner.patch(url, json={**data, 'version': 1, 'sourceUrl': 'file:///local'})
    assert invalid_source.status_code == 400 and '来源链接' in invalid_source.json['error']
    assert owner.get(f'{API}/media/{photo["id"]}/details').json['title'] == 'Manual title'
    db.session.remove()
    assert upgrade(db._engine) == VERSION
    assert owner.get(f'{API}/media/{photo["id"]}/details').json['title'] == 'Manual title'


def test_current_upgrade_from_v1_preserves_media(owner):
    root = album(owner)
    photo = upload(owner, root['id'])
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version > 1))
        models.ArtworkMetadata.__table__.drop(connection)
        models.SiteAppearance.__table__.drop(connection)
        connection.exec_driver_sql('ALTER TABLE gallery_invitation DROP COLUMN expires_at, DROP COLUMN max_uses, DROP COLUMN use_count')
        connection.exec_driver_sql('ALTER TABLE gallery_account DROP COLUMN storage_location_id, DROP COLUMN group_id, DROP COLUMN quota_inherit')
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN storage_location_id')
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert connection.scalar(sa.select(models.Media.post_id)) == photo['id']
        assert sa.inspect(connection).has_table('gallery_artwork_metadata')
