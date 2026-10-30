from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
import pytest

from szurubooru import db, config
from szurubooru.model import Post, Tag, TagCategory
from szurubooru.model.tag import TagName
from szurubooru.model.post import PostTag
from database.models import Style, StyleTag
from workers.runner import run_one
import app.media.artwork as artwork
import app.search.metadata_search as metadata_search
from test_flow import API, album, upload, update


def test_material_context_operators_and_tag_aliases(owner, guest):
    root = album(owner, '遊戲素材', visibility='public')
    leaf = album(owner, '場景', root['id'], 'public')
    hidden = album(owner, '私密草稿', root['id'])
    wanted = upload(owner, leaf['id'], 'Blue harbor.png')
    draft = upload(owner, leaf['id'], 'Blue harbor draft.png')
    private = upload(owner, hidden['id'], 'Blue harbor.png')
    for _ in range(3):
        assert run_one(config.config['data_dir'])
    category = db.session.execute(sa.insert(TagCategory).values(name='search-' + uuid4().hex[:12],
        color='#333333', default=False, order=1, version=1).returning(TagCategory.tag_category_id)).scalar_one()
    tag_id = db.session.execute(sa.insert(Tag).values(category_id=category, version=1,
        creation_time=datetime.now(timezone.utc).replace(tzinfo=None)).returning(Tag.tag_id)).scalar_one()
    label = 'scenery-' + uuid4().hex[:8]
    alias = '風景-' + uuid4().hex[:8]
    db.session.execute(sa.insert(TagName).values(tag_id=tag_id, name=label, order=0))
    db.session.execute(sa.insert(TagName).values(tag_id=tag_id, name=alias, order=1))
    for photo in (wanted, private):
        db.session.execute(sa.insert(PostTag).values(post_id=photo['id'], tag_id=tag_id))
    db.session.execute(sa.update(Post).where(Post.post_id == wanted['id']).values(source='https://example.test/artwork/123'))
    db.session.commit()
    details = guest.get(f'{API}/media/{wanted["id"]}/details').json
    assert details['tags'] == [label] and details['source'] == 'https://example.test/artwork/123'
    assert details['preview'] == f'{API}/media/{wanted["id"]}/preview'
    assert guest.get(f'{API}/media/{private["id"]}/details').status_code == 404

    def find(q, **params):
        response = guest.get(API + '/explore', query_string={'q': q, **params})
        assert response.status_code == 200, response.json
        return response.json

    assert [p['id'] for p in find('遊戲素材 場景 blue -draft')['items']] == [wanted['id']]
    assert [p['id'] for p in find('name:"Blue harbor" -name:draft')['items']] == [wanted['id']]
    result = find(f'path:遊戲素材 user:owner tag:{alias} width:>=900 height:600')['items']
    assert len(result) == 1 and result[0]['id'] == wanted['id']
    assert result[0]['tags'] == [label] and result[0]['albumPath'] == '遊戲素材 / 場景'
    assert result[0]['ownerName'] == 'owner'
    assert [p['id'] for p in find(f'-tag:{label}')['items']] == [draft['id']]
    first = find(f'album:{root["id"]}', limit=1, order='oldest')
    second = find(f'album:{root["id"]}', limit=1, order='oldest', before=first['next'])
    assert first['items'][0]['id'] == wanted['id'] and second['items'][0]['id'] == draft['id']
    assert second['next'] is None
    assert [p['id'] for p in find(f'album:{root["id"]}')['items']] == [
        p['id'] for p in find('', albumId=root['id'])['items']]
    assert find(f'-album:{root["id"]}')['items'] == []
    assert find(f'album:{root["id"]} -album:{leaf["id"]}')['items'] == []
    assert find(f'album:{hidden["id"]}')['items'] == []
    today = datetime.now(timezone.utc).date().isoformat()
    assert len(find(f'after:{today} before:{today}')['items']) == 2
    assert find('before:2000-01-01')['items'] == []
    assert find('width:>900')['items'] == []
    assert len(find('height:<=600')['items']) == 2
    unclosed = guest.get(API + '/explore', query_string={'q': 'name:"unfinished'})
    assert unclosed.status_code == 400 and '搜索词的引号' in unclosed.json['error']
    for invalid in ('album:0', 'album:999999999999', 'tag:',
                    'width:abc', 'width:0', 'after:2026-13-01', 'unknown:value'):
        assert guest.get(API + '/explore', query_string={'q': invalid}).status_code == 400
    update(owner, root, visibility='private')
    assert find(f'tag:{alias}')['items'] == []


def test_home_sample_wraps_and_never_exposes_private_media(owner, guest, monkeypatch):
    root = album(owner, 'public', visibility='public')
    leaf = album(owner, 'nested', root['id'], 'public')
    private = album(owner, 'private')
    concealed = album(owner, 'public leaf', private['id'], 'public')
    public_ids = set()
    for target in (root, leaf, concealed):
        photo = upload(owner, target['id'])
        assert run_one(config.config['data_dir'])
        if target != concealed:
            public_ids.add(photo['id'])
    upload(owner, root['id'], 'pending.png')
    monkeypatch.setattr('app.search.search.random.randint', lambda low, high: high)
    result = guest.get(API + '/explore/sample?limit=18')
    assert result.status_code == 200
    assert {p['id'] for p in result.json['items']} == public_ids
    assert len(result.json['items']) == 2 and result.json['next'] is None
    assert all(p['albumPath'].startswith('public') for p in result.json['items'])
    assert len(guest.get(API + '/explore/sample?limit=1').json['items']) == 1
    assert guest.get(API + '/explore/sample?limit=49').status_code == 400
    update(owner, root, visibility='private')
    assert guest.get(API + '/explore/sample').json == {'items': [], 'next': None}


def test_artwork_metadata_filters_share_acl_counts_and_cursor(owner, guest):
    public = album(owner, 'metadata public', visibility='public')
    private = album(owner, 'metadata private')
    first = upload(owner, public['id'], 'first.png')
    second = upload(owner, public['id'], 'second.png')
    hidden = upload(owner, private['id'], 'hidden.png')
    pending = upload(owner, public['id'], 'pending.png')
    for _ in range(3):
        assert run_one(config.config['data_dir'])
    for photo, title, creator, source_id in (
        (first, '星图 Alpha', 'Alice', '123'),
        (second, '星图 Beta', 'Bob', '456'),
        (hidden, '星图 Hidden', 'Alice', '123'),
        (pending, '星图 Pending', 'Alice', '123'),
    ):
        current = owner.get(f'{API}/media/{photo["id"]}/details').json
        result = owner.patch(f'{API}/media/{photo["id"]}/metadata', json={
            'version': current['metadataVersion'], 'title': title, 'creatorName': creator,
            'sourceProvider': 'pixiv', 'sourceId': source_id,
            'sourceUrl': f'https://www.pixiv.net/artworks/{source_id}',
            'pageIndex': None, 'sourcePublishedAt': None})
        assert result.status_code == 200, result.json
    category = db.session.execute(sa.insert(TagCategory).values(
        name='metadata-' + uuid4().hex[:12], color='#333333', default=False,
        order=1, version=1).returning(TagCategory.tag_category_id)).scalar_one()
    tag_id = db.session.execute(sa.insert(Tag).values(category_id=category, version=1,
        creation_time=datetime.now(timezone.utc).replace(tzinfo=None)).returning(Tag.tag_id)).scalar_one()
    db.session.execute(sa.insert(TagName).values(tag_id=tag_id, name='stellar-' + uuid4().hex[:8], order=0))
    for photo in (first, second, hidden, pending):
        db.session.execute(sa.insert(PostTag).values(post_id=photo['id'], tag_id=tag_id))
    db.session.execute(sa.update(Style).where(Style.id == 3).values(enabled=True))
    db.session.execute(sa.insert(StyleTag).values(style_id=3, tag_id=tag_id))
    db.session.commit()

    def ids(client, **filters):
        response = client.get(API + '/explore', query_string=filters)
        assert response.status_code == 200, response.json
        return [item['id'] for item in response.json['items']]

    assert ids(guest, title='星图') == [second['id'], first['id']]
    assert ids(owner, scope='mine', title='星图') == [hidden['id'], second['id'], first['id']]
    assert ids(guest, title='星图', creator='Alice') == [first['id']]
    assert ids(guest, title='星图', source='PIXIV') == [second['id'], first['id']]
    assert ids(guest, pixivId='123') == [first['id']]
    assert ids(guest, pixivId='https://www.pixiv.net/artworks/123') == [first['id']]
    assert ids(guest, q='title:星图 -creator:Alice') == [second['id']]
    assert ids(guest, source='artworks/123') == [first['id']]
    assert ids(owner, scope='mine', albumId=private['id'], pixivId='123') == [hidden['id']]
    assert guest.get(API + '/explore', query_string={'albumId': private['id'], 'title': '星图'}).status_code == 404
    page = guest.get(API + '/explore', query_string={'title': '星图', 'limit': 1}).json
    assert [item['id'] for item in page['items']] == [second['id']]
    assert ids(guest, title='星图', before=page['next'], limit=1) == [first['id']]
    for path, query in (
        ('/tags/suggest', {'q': 'stellar', 'title': '星图'}),
        ('/tags/categories', {'title': '星图'}),
        ('/styles', {'title': '星图'}),
    ):
        result = guest.get(API + path, query_string=query)
        assert result.status_code == 200, result.json
        assert result.json['items'][0]['usageCount'] == 2
        mine = owner.get(API + path, query_string={**query, 'scope': 'mine'})
        assert mine.status_code == 200 and mine.json['items'][0]['usageCount'] == 3
    for bad in ('0', 'https://example.test/artworks/123', 'abc'):
        assert guest.get(API + '/explore', query_string={'pixivId': bad}).status_code == 400
    assert guest.get(API + '/explore?title=one&title=two').status_code == 400


def test_filename_artwork_fields_match_search_until_saved_metadata_overrides(owner, guest):
    public = album(owner, 'filename public', visibility='public')
    private = album(owner, 'filename private')
    filename = '12-34 - Alias Author - Celestial Night[pid=68109037].png'
    visible = upload(owner, public['id'], filename)
    concealed = upload(owner, private['id'], filename)
    malformed = upload(owner, public['id'],
                       '12-34 - Alias Author - bad - Celestial Night[pid=68109038].png')
    for _ in range(3):
        assert run_one(config.config['data_dir'])
    detail = guest.get(f'{API}/media/{visible["id"]}/details').json
    assert detail['metadataOrigin'] == 'filename' and detail['sourceId'] == '68109037'
    assert guest.get(f'{API}/media/{malformed["id"]}/details').json['title'] is None

    def ids(client, **filters):
        response = client.get(API + '/explore', query_string=filters)
        assert response.status_code == 200, response.json
        return [item['id'] for item in response.json['items']]

    for filters in ({'title': 'Celestial'}, {'creator': 'alias author'},
                    {'source': 'artworks/68109037'}, {'pixivId': '68109037'},
                    {'q': 'pixiv:68109037'}):
        assert ids(guest, **filters) == [visible['id']]
        assert ids(owner, scope='mine', **filters) == [concealed['id'], visible['id']]
    assert ids(guest, pixivId='68109038') == []
    assert guest.get(API + '/explore', query_string={
        'albumId': private['id'], 'title': 'Celestial'}).status_code == 404
    updated = owner.patch(f'{API}/media/{visible["id"]}/metadata', json={
        'version': 0, 'title': 'Manual title', 'creatorName': None,
        'sourceProvider': None, 'sourceId': None, 'sourceUrl': None,
        'pageIndex': None, 'sourcePublishedAt': None})
    assert updated.status_code == 200, updated.json
    assert ids(guest, title='Celestial') == []
    assert ids(guest, title='Manual') == [visible['id']]
    assert ids(guest, pixivId='68109037') == []


@pytest.mark.parametrize('filename', [
    '12-34 - A.Name - Title.v2[pid=123].png',
    '12-34 - A.Name - Title.v2[PID=123].PNG',
    '12-34 - A.Name - Title.v2[pid=123]',
    '12-34 - A.Name - Title.v2[pid=123].render.png',
    '12-34 - A - x - y[pid=123].png',
    '12-34 - A -  [pid=123].png',
    '12 - A - X[pid=123].png',
    'unparsed.png',
])
def test_filename_sql_pattern_matches_display_parser(filename):
    parsed = artwork.parse(filename)
    groups = db.session.scalar(sa.select(sa.func.regexp_match(
        sa.func.regexp_replace(filename, r'\.[^.]+$', ''),
        metadata_search.FILENAME_ARTWORK, 'i')))
    sql_valid = bool(groups and groups[0].strip() and groups[1].strip() and
                     ' - ' not in groups[1].strip())
    assert sql_valid == (parsed['metadataOrigin'] == 'filename')
    if sql_valid:
        assert [groups[0].strip(), groups[1].strip(), groups[2]] == [
            parsed['creatorName'], parsed['title'], parsed['sourceId']]
