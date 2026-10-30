"""Metadata scale probe, not a full disk/network/media throughput benchmark."""
import time
from math import ceil
from statistics import median

import sqlalchemy as sa

from szurubooru import db
from test_flow import album, update, API


def test_deep_cursor_with_100k_images_and_10k_albums(owner, guest):
    root = album(owner, 'scale probe')
    owner_id = owner.get(API+'/session').json['user']['id']
    db.session.execute(sa.text('''
        INSERT INTO gallery_album (owner_id,parent_id,name,visibility,version,created_at)
        SELECT :owner,:parent,'folder ' || n,'private',1,now()
        FROM generate_series(1,10000) AS n
    '''), {'owner':owner_id,'parent':root['id']})
    db.session.execute(sa.text('''
        WITH inserted AS (
            INSERT INTO post (user_id,version,creation_time,safety,type,checksum,"mime-type")
            SELECT :owner,1,now(),'safe','image',md5(n::text),'image/png'
            FROM generate_series(1,100000) AS n RETURNING id
        ) INSERT INTO gallery_media
          (post_id,album_id,storage_location_id,filename,storage_key,status,attempts,created_at,mime)
          SELECT id,:album,1,'1-1 - Sample Artist - Probe[pid=123].png',md5(id::text),
                 'pending',0,now(),'image/png' FROM inserted
    '''), {'owner':owner_id,'album':root['id']})
    db.session.commit()
    db.session.execute(sa.text('ANALYZE gallery_album'))
    db.session.execute(sa.text('ANALYZE gallery_media'))
    db.session.commit()
    started = time.perf_counter()
    folders = owner.get(f'{API}/albums?parent={root["id"]}&after=9500&limit=24')
    folder_ms = (time.perf_counter()-started)*1000
    started = time.perf_counter()
    photos = owner.get(f'{API}/albums/{root["id"]}/media?before=5000&limit=48')
    photo_ms = (time.perf_counter()-started)*1000
    assert folders.status_code == 200 and len(folders.json['items']) == 24
    assert photos.status_code == 200 and len(photos.json['items']) == 48
    assert all(p['id']<5000 for p in photos.json['items'])
    # A generous timeout detects accidental whole-library materialization, not microsecond regressions.
    assert folder_ms < 2000 and photo_ms < 2000
    source_id = db.session.scalar(sa.text('SELECT min(post_id) FROM gallery_media'))
    db.session.execute(sa.text('''
        UPDATE gallery_media SET status='ready', has_alpha=false,
          fingerprint_white='0000000000000000', fingerprint_dark='0000000000000000',
          fingerprint_alpha='0000000000000000', fingerprint_version=1
        WHERE post_id IN (SELECT post_id FROM gallery_media ORDER BY post_id LIMIT 1000)
    '''))
    db.session.commit()
    started = time.perf_counter()
    similar = owner.get(f'{API}/media/{source_id}/duplicates?kind=similar&limit=20')
    similar_ms = (time.perf_counter()-started)*1000
    assert similar.status_code == 200 and len(similar.json['items']) == 20
    assert similar_ms < 2000
    print(f'\n100k image / 10k album metadata probe: folders={folder_ms:.1f}ms; photos={photo_ms:.1f}ms')
    print(f'100k metadata / 1000 analyzed candidates: similar first page={similar_ms:.1f}ms')

    db.session.execute(sa.text("UPDATE gallery_media SET status='ready' WHERE status='pending'"))
    db.session.commit()
    db.session.execute(sa.text('ANALYZE gallery_media'))
    db.session.commit()
    samples = {}
    for label, query in (
            ('owner root page', {'albumId': root['id'], 'scope': 'mine', 'limit': 48}),
            ('owner album term', {'q': f'album:{root["id"]}', 'scope': 'mine', 'limit': 48}),
            ('filename title page', {'albumId': root['id'], 'scope': 'mine',
                                     'title': 'probe', 'limit': 48})):
        timings = []
        for _ in range(30):
            started = time.perf_counter()
            response = owner.get(API + '/explore', query_string=query)
            timings.append((time.perf_counter() - started) * 1000)
            assert response.status_code == 200 and len(response.json['items']) == 48, (label, response.json)
        timings.sort()
        samples[label] = (median(timings), timings[ceil(.95 * len(timings)) - 1])
    print('100k ready owner explore (30 warm Flask requests each): ' + ', '.join(
        f'{label} p50={p50:.1f}ms p95={p95:.1f}ms'
        for label, (p50, p95) in samples.items()))

    sibling = album(owner, 'scale sibling')
    started = time.perf_counter()
    public = update(owner, root, visibility='public')
    public_ms = (time.perf_counter() - started) * 1000
    assert public.status_code == 200
    assert db.session.scalar(sa.text("select count(*) from gallery_album where parent_id=:id and visibility='public'"),
                             {'id': root['id']}) == 10000
    assert guest.get(f'{API}/albums?scope=public&parent={root["id"]}&limit=1').status_code == 200
    started = time.perf_counter()
    private = update(owner, public.json, visibility='private')
    private_ms = (time.perf_counter() - started) * 1000
    assert private.status_code == 200
    assert db.session.scalar(sa.text("select count(*) from gallery_album where parent_id=:id and visibility='private'"),
                             {'id': root['id']}) == 10000
    assert guest.get(f'{API}/albums?scope=public&parent={root["id"]}').status_code == 404
    assert db.session.scalar(sa.text('select version from gallery_album where id=:id'), {'id': sibling['id']}) == sibling['version']
    print(f'10k descendant visibility cascade: public={public_ms:.1f}ms; private={private_ms:.1f}ms; sibling unchanged')
