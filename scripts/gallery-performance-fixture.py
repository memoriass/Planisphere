"""Populate a new, explicitly isolated Gallery instance with synthetic performance data."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
from time import perf_counter

import sqlalchemy as sa
from PIL import Image, ImageDraw


def write_manifest(path, manifest):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def assets():
    result = []
    for index in range(8):
        image = Image.new('RGB', (96, 96), (25 + index * 23, 65 + index * 13, 145))
        draw = ImageDraw.Draw(image)
        draw.rectangle((10 + index, 12, 70, 75), outline=(245, 220, 120), width=3)
        draw.line((0, index * 10, 95, 95 - index * 5), fill=(230, 90, 80), width=3)
        png, webp = BytesIO(), BytesIO()
        image.save(png, format='PNG')
        image.save(webp, format='WEBP', quality=80)
        result.append((png.getvalue(), webp.getvalue()))
    return result


def large_assets():
    templates = []
    for index, (width, height, alpha) in enumerate((
            (960, 640, False), (640, 960, False), (320, 1280, False), (800, 800, True),
            (1280, 320, False), (600, 900, True), (1200, 800, False), (480, 1600, True))):
        image = Image.new('RGBA' if alpha else 'RGB', (width, height),
                          (0, 0, 0, 0) if alpha else (30 + index * 18, 80, 140))
        draw = ImageDraw.Draw(image)
        for band in range(0, max(width, height), 32):
            color = (40 + index * 20, (band * 3) % 220, 180, 180) if alpha else (40 + index * 20, (band * 3) % 220, 180)
            x, y = (band // 2) % width, (band // 3) % height
            draw.rectangle((x, y, min(width - 1, x + width // 3),
                            min(height - 1, y + height // 3)), fill=color)
        original, thumb, preview = BytesIO(), BytesIO(), BytesIO()
        image.save(original, format='PNG')
        small = image.copy()
        small.thumbnail((320, 320), Image.Resampling.LANCZOS)
        small.save(thumb, format='WEBP', quality=80)
        medium = image.copy()
        medium.thumbnail((960, 960), Image.Resampling.LANCZOS)
        medium.save(preview, format='WEBP', quality=80)
        templates.append({'width': width, 'height': height, 'alpha': alpha,
                          'original': original.getvalue(), 'thumb': thumb.getvalue(),
                          'preview': preview.getvalue(), 'thumbSize': list(small.size),
                          'previewSize': list(medium.size)})
    return templates


def mixed_assets():
    templates = large_assets()
    for index, template in enumerate(templates):
        image = Image.open(BytesIO(template['original']))
        if index in (0, 1, 2, 6):
            output = BytesIO()
            image.convert('RGB').save(output, format='JPEG', quality=85)
            template.update(format='JPEG', mime='image/jpeg', extension='jpg', original=output.getvalue())
        elif index == 4:
            second = image.copy()
            ImageDraw.Draw(second).rectangle((20, 20, 200, 180), fill=(240, 80, 70))
            output, animation = BytesIO(), BytesIO()
            image.save(output, format='GIF', save_all=True, append_images=[second], duration=[120, 200], loop=0)
            frames = [image.copy(), second.copy()]
            for frame in frames:
                frame.thumbnail((960, 960), Image.Resampling.LANCZOS)
            frames[0].save(animation, format='WEBP', save_all=True, append_images=frames[1:],
                           duration=[120, 200], loop=0, quality=80)
            template.update(format='GIF', mime='image/gif', extension='gif',
                            original=output.getvalue(), animation=animation.getvalue())
        else:
            template.update(format='PNG', mime='image/png', extension='png')
    return templates


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-fixture', action='store_true')
    parser.add_argument('--upgrade-large', action='store_true')
    parser.add_argument('--mix-formats', action='store_true')
    parser.add_argument('--prepare-qa', action='store_true')
    args = parser.parse_args()
    if sum((args.upgrade_large, args.mix_formats, args.prepare_qa)) > 1:
        raise SystemExit('Run fixture stages separately.')
    if not args.execute or not args.confirm_fixture:
        raise SystemExit('Requires --execute --confirm-fixture on a new isolated gallery_perf_* instance.')
    if not os.environ.get('GALLERY_INSTANCE_ROOT'):
        raise SystemExit('Select an isolated GALLERY_INSTANCE_ROOT explicitly.')

    import config.runtime
    from config.paths import instance_root, media_root
    from szurubooru import config, db
    from szurubooru.model import User
    from app.accounts.bootstrap import issue
    from app.albums import albums, covers
    from app.storage import keys
    from database.models import Album, Media
    from routes.web import create_app

    url = sa.engine.make_url(config.config['database'])
    root = instance_root().resolve()
    if not url.database or not url.database.startswith('gallery_perf_') or url.host not in ('127.0.0.1', 'localhost'):
        raise SystemExit('Fixture requires a local database named gallery_perf_*.')
    manifest_path = root / 'performance-fixture.json'
    if (args.upgrade_large or args.mix_formats or args.prepare_qa) and not manifest_path.exists():
        raise SystemExit('Complete the initial fixture before upgrading the large album.')
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if manifest['database'] != url.database or manifest['instanceRoot'] != str(root):
            raise SystemExit('Existing fixture manifest does not match this instance.')
        if manifest['phase'] == 'complete' and not (args.upgrade_large or args.mix_formats or args.prepare_qa):
            print('Fixture already complete; no changes made.')
            return
        if manifest['phase'] == 'upgrading-large' and not args.upgrade_large:
            raise SystemExit('Resume the large upgrade with --upgrade-large.')
        if manifest['phase'] == 'mixing-formats' and not args.mix_formats:
            raise SystemExit('Resume the mixed-format stage with --mix-formats.')
        if manifest['phase'] == 'preparing-qa':
            raise SystemExit('QA fixture stage was interrupted; inspect it before any retry.')
    else:
        if db.session.scalar(sa.select(sa.func.count()).select_from(User)):
            raise SystemExit('Fixture requires an instance with no existing account.')
        if db.session.scalar(sa.text('select count(*) from gallery_media')):
            raise SystemExit('Fixture requires an empty Gallery database.')
        browser = create_app().test_client()
        csrf = browser.get('/api/gallery/session').json['csrf']
        browser.environ_base['HTTP_X_CSRF_TOKEN'] = csrf
        response = browser.post('/api/gallery/setup', json={
            'siteName': 'Synthetic performance fixture', 'name': 'fixture-owner',
            'password': secrets.token_urlsafe(32), 'confirm': True,
        }, headers={'X-Gallery-Setup-Token': issue(db._engine)})
        if response.status_code != 200:
            raise RuntimeError(f'Fixture setup failed with HTTP {response.status_code}')
        owner = response.json['user']['id']

        def create_album(name, parent=None):
            response = browser.post('/api/gallery/albums', json={
                'name': name, 'parentId': parent, 'visibility': 'public'})
            if response.status_code != 201:
                raise RuntimeError(f'Fixture album creation failed with HTTP {response.status_code}')
            return response.json['id']

        parent = create_album('Synthetic performance fixture')
        small = create_album('Synthetic 10k PNG', parent)
        large = create_album('Synthetic 50k PNG', parent)
        deep = parent
        for depth in range(1, 16):
            deep = create_album(f'Synthetic depth {depth:02}', deep)
        metadata = create_album('Synthetic metadata only 40k', deep)
        with db._engine.begin() as connection:
            connection.execute(sa.text('''
                WITH generated AS MATERIALIZED (
                  SELECT n, nextval(pg_get_serial_sequence('post','id'))::integer AS id
                  FROM generate_series(1, 100000) AS n
                ), inserted AS (
                  INSERT INTO post (id,user_id,version,creation_time,safety,type,checksum,"mime-type")
                  SELECT id,:owner,1,now(),'safe','image',md5(id::text),'image/png' FROM generated
                  RETURNING id
                )
                INSERT INTO gallery_media
                  (post_id,album_id,storage_location_id,filename,storage_key,status,width,height,
                   has_alpha,animated,animation_status,mime,variant_key,attempts,error,created_at)
                SELECT g.id, CASE WHEN g.n <= 10000 THEN :small WHEN g.n <= 60000 THEN :large ELSE :metadata END,
                  1, 'Synthetic fixture ' || g.n || '.png',
                  'originals/' || :owner || '/2026/10/' || left(md5(g.id::text),2) || '/' || md5(g.id::text) || '.png',
                  'failed',96,96,false,false,'none','image/png',
                  'variants/fixture/' || left(md5(g.id::text),2) || '/' || md5(g.id::text),0,
                  'Synthetic metadata-only fixture; original not yet present.',now()
                FROM generated g JOIN inserted i ON i.id = g.id
            '''), {'owner': owner, 'small': small, 'large': large, 'metadata': metadata})
        manifest = {'database': url.database, 'instanceRoot': str(root), 'phase': 'writing',
                    'rootAlbumId': parent, 'smallAlbumId': small, 'largeAlbumId': large,
                    'metadataAlbumId': metadata, 'depth': 16, 'metadataCount': 100000,
                    'physicalMediaCount': 60000, 'originalFormat': 'PNG', 'variantFormat': 'WebP',
                    'dimensions': '96x96', 'patterns': 8}
        write_manifest(manifest_path, manifest)
        print(f'Database seeded: 100000 metadata; public albums {small} and {large}.', flush=True)

    if args.prepare_qa:
        if manifest.get('qaProbe'):
            print('QA fixture already prepared; no changes made.')
            return
        if manifest['phase'] != 'complete' or not manifest.get('mixedFormats'):
            raise SystemExit('Complete mixed-format fixture before preparing QA samples.')
        from szurubooru.model import Tag, TagCategory
        from szurubooru.model.tag import TagName
        manifest['phase'] = 'preparing-qa'
        write_manifest(manifest_path, manifest)
        root_album = db.session.get(Album, manifest['rootAlbumId'])
        owner_id, root_id = root_album.owner_id, root_album.id
        branch = albums.save_album(db.session, owner_id, {'name': 'Synthetic ACL branch',
                                   'parentId': root_id, 'visibility': 'public'})
        sibling = albums.save_album(db.session, owner_id, {'name': 'Synthetic ACL sibling',
                                    'parentId': root_id, 'visibility': 'public'})
        children = list(db.session.scalars(sa.text('''
            INSERT INTO gallery_album (owner_id,parent_id,name,visibility,version,created_at)
            SELECT :owner,:parent,'Synthetic ACL child ' || n,'public',1,now()
            FROM generate_series(1,1000) n RETURNING id
        '''), {'owner': owner_id, 'parent': branch['id']}))
        category_id = db.session.execute(sa.insert(TagCategory).values(name='fixture', color='#446688',
            default=False, order=1).returning(TagCategory.tag_category_id)).scalar_one()
        tag_id = db.session.execute(sa.insert(Tag).values(category_id=category_id, version=1,
            creation_time=datetime.now(timezone.utc).replace(tzinfo=None)).returning(Tag.tag_id)).scalar_one()
        db.session.execute(sa.insert(TagName).values(tag_id=tag_id, name='fixture_common', order=0))
        db.session.execute(sa.text('INSERT INTO post_tag (post_id,tag_id) SELECT post_id,:tag FROM gallery_media '
                                   'WHERE album_id=:album AND mod(post_id,2)=0'),
                           {'tag': tag_id, 'album': manifest['largeAlbumId']})
        rows = db.session.execute(sa.text('select post_id,storage_key,variant_key from gallery_media '
                                           'where album_id=:id order by post_id limit 12'),
                                  {'id': manifest['metadataAlbumId']}).all()
        if len(rows) != 12:
            raise RuntimeError('Expected twelve metadata-only rows for ACL fixture')
        samples = assets()
        for index, (media_id, original, variant) in enumerate(rows):
            png, webp = samples[media_id % len(samples)]
            for path, data in ((keys.original_path(media_root(), original), png),
                               (keys.variant_path(media_root(), variant, 'thumb'), webp),
                               (keys.variant_path(media_root(), variant, 'preview'), webp)):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            target = children[index] if index < 10 else sibling['id']
            db.session.execute(sa.update(Media).where(Media.post_id == media_id)
                               .values(album_id=target, status='ready', error=None, ready_at=datetime.now(timezone.utc)))
            covers.refresh_ancestors(db.session, target)
        db.session.commit()
        guest = create_app().test_client()
        private_id, sibling_id = rows[0][0], rows[-1][0]
        prior = guest.get(f'/api/gallery/media/{private_id}/thumb')
        if prior.status_code != 200:
            raise RuntimeError('Public ACL fixture thumbnail unavailable before transition')
        sibling_before = db.session.get(Album, sibling['id']).version
        branch_item = db.session.get(Album, branch['id'])
        started = perf_counter()
        albums.save_album(db.session, owner_id, {'name': branch_item.name, 'parentId': root_id,
                          'visibility': 'private', 'version': branch_item.version,
                          'applyVisibilityToDescendants': True}, branch_item.id)
        db.session.commit()
        elapsed = perf_counter() - started
        denied = guest.get(f'/api/gallery/media/{private_id}/thumb', headers={'If-None-Match': prior.headers['ETag']})
        if denied.status_code != 404 or 'no-store' not in denied.headers['Cache-Control']:
            raise RuntimeError('Private transition did not deny the prior conditional request')
        if guest.get(f'/api/gallery/media/{sibling_id}/thumb').status_code != 200:
            raise RuntimeError('Public sibling thumbnail became unavailable')
        if db.session.get(Album, sibling['id']).version != sibling_before:
            raise RuntimeError('Sibling changed during private branch transition')
        counts = db.session.execute(sa.text('''
            WITH RECURSIVE tree AS (
              SELECT id,visibility FROM gallery_album WHERE id=:id
              UNION ALL SELECT a.id,a.visibility FROM gallery_album a JOIN tree t ON a.parent_id=t.id
            ) SELECT count(*),count(*) FILTER (WHERE visibility='private'),
                     (SELECT count(*) FROM gallery_media WHERE album_id IN (SELECT id FROM tree)) FROM tree
        '''), {'id': branch['id']}).one()
        if tuple(counts) != (1001, 1001, 10):
            raise RuntimeError(f'Unexpected ACL branch counts: {tuple(counts)}')
        db.session.execute(sa.text('ANALYZE gallery_album'))
        db.session.execute(sa.text('ANALYZE gallery_media'))
        db.session.execute(sa.text('ANALYZE post_tag'))
        db.session.commit()
        manifest['qaProbe'] = {'tagId': tag_id, 'tagName': 'fixture_common', 'taggedMedia': 25000,
                               'privateBranchId': branch['id'], 'privateNodes': 1001, 'privateMedia': 10,
                               'privateSampleMediaId': private_id, 'oldEtag': prior.headers['ETag'],
                               'publicSiblingId': sibling['id'], 'publicSiblingMediaId': sibling_id,
                               'visibilityChangeSeconds': round(elapsed, 3)}
        manifest['phase'] = 'complete'
        manifest['completedAt'] = datetime.now(timezone.utc).isoformat()
        write_manifest(manifest_path, manifest)
        print(f'QA samples ready: tag {tag_id} on 25000 media; 1001-node private branch in {elapsed:.2f}s.', flush=True)
        return

    if args.mix_formats:
        if manifest.get('mixedFormats'):
            print('Mixed-format fixture already complete; no changes made.')
            return
        if not manifest.get('largeTemplates') or manifest['phase'] not in ('complete', 'mixing-formats'):
            raise SystemExit('Complete the large template upgrade before mixing formats.')
        manifest['phase'] = 'mixing-formats'
        write_manifest(manifest_path, manifest)
        templates = mixed_assets()
        storage_root = media_root()

        def write_mixed(row):
            media_id, = row
            digest = hashlib.md5(str(media_id).encode()).hexdigest()
            template = templates[media_id % len(templates)]
            paths = []
            if template['format'] != 'PNG':
                paths.append((keys.original_path(storage_root, f'originals/fixture-v3/{digest[:2]}/{digest}.{template["extension"]}'),
                              template['original']))
            if template['format'] == 'GIF':
                paths.append((keys.variant_path(storage_root, f'variants/fixture-v2/{digest[:2]}/{digest}', 'animation'),
                              template['animation']))
            for path, data in paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists() or path.stat().st_size != len(data):
                    path.write_bytes(data)

        done = 0
        with db._engine.connect().execution_options(stream_results=True) as connection:
            rows = connection.execute(sa.text('select post_id from gallery_media where album_id=:id order by post_id'),
                                      {'id': manifest['largeAlbumId']})
            with ThreadPoolExecutor(max_workers=8) as pool:
                while batch := rows.fetchmany(500):
                    for _ in pool.map(write_mixed, batch):
                        done += 1
                    if done % 10000 == 0:
                        print(f'large mixed-format originals: {done}/50000', flush=True)
        if done != 50000:
            raise RuntimeError('Large fixture count differs from manifest')
        with db._engine.begin() as connection:
            for index, template in enumerate(templates):
                connection.execute(sa.text('''
                    UPDATE gallery_media SET
                      storage_key=CASE WHEN :format='PNG' THEN storage_key ELSE
                        'originals/fixture-v3/' || left(md5(post_id::text),2) || '/' || md5(post_id::text) || '.' || :extension END,
                      filename='Synthetic fixture ' || post_id || '.' || :extension,
                      mime=:mime, animated=:animated, animation_status=:animation_status, sha256=:sha256
                    WHERE album_id=:album AND mod(post_id,8)=:index
                '''), {'format': template['format'], 'extension': template['extension'], 'mime': template['mime'],
                       'animated': template['format'] == 'GIF',
                       'animation_status': 'ready' if template['format'] == 'GIF' else 'none',
                       'sha256': hashlib.sha256(template['original']).hexdigest(),
                       'album': manifest['largeAlbumId'], 'index': index})
                connection.execute(sa.text('''
                    UPDATE post SET "mime-type"=:mime,file_size=:size,image_width=:width,image_height=:height,checksum=:checksum
                    WHERE id IN (SELECT post_id FROM gallery_media WHERE album_id=:album AND mod(post_id,8)=:index)
                '''), {'mime': template['mime'], 'size': len(template['original']), 'width': template['width'],
                       'height': template['height'], 'checksum': hashlib.sha1(template['original']).hexdigest(),
                       'album': manifest['largeAlbumId'], 'index': index})
            connection.execute(sa.text('ANALYZE gallery_media'))
            samples = dict(connection.execute(sa.text('select mod(post_id,8),min(post_id) from gallery_media '
                                                       'where album_id=:id group by mod(post_id,8)'),
                                              {'id': manifest['largeAlbumId']}).all())
        manifest['mixedFormats'] = {'smallPng': 10000, 'largePng': 18750, 'largeJpeg': 25000,
                                    'largeAnimatedGif': 6250, 'sampleMediaIds': samples}
        manifest['largeTemplates'] = [{key: (len(value) if key in ('original', 'thumb', 'preview', 'animation') else value)
                                       for key, value in template.items()} for template in templates]
        manifest['phase'] = 'complete'
        manifest['completedAt'] = datetime.now(timezone.utc).isoformat()
        write_manifest(manifest_path, manifest)
        print('Mixed fixture ready: 25000 JPEG, 18750 transparent PNG, 6250 animated GIF in album 3.', flush=True)
        return

    if args.upgrade_large:
        if manifest.get('largeTemplates'):
            print('Large album templates already upgraded; no changes made.')
            return
        if manifest['phase'] not in ('complete', 'upgrading-large'):
            raise SystemExit('Complete the initial fixture before upgrading the large album.')
        manifest['phase'] = 'upgrading-large'
        write_manifest(manifest_path, manifest)
        templates = large_assets()
        storage_root = media_root()

        def write_large(row):
            media_id, = row
            digest = hashlib.md5(str(media_id).encode()).hexdigest()
            original = f'originals/fixture-v2/{digest[:2]}/{digest}.png'
            variant = f'variants/fixture-v2/{digest[:2]}/{digest}'
            template = templates[media_id % len(templates)]
            for path, data in ((keys.original_path(storage_root, original), template['original']),
                               (keys.variant_path(storage_root, variant, 'thumb'), template['thumb']),
                               (keys.variant_path(storage_root, variant, 'preview'), template['preview'])):
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists() or path.stat().st_size != len(data):
                    path.write_bytes(data)

        done = 0
        with db._engine.connect().execution_options(stream_results=True) as connection:
            rows = connection.execute(sa.text('select post_id from gallery_media where album_id=:id order by post_id'),
                                      {'id': manifest['largeAlbumId']})
            with ThreadPoolExecutor(max_workers=8) as pool:
                while batch := rows.fetchmany(500):
                    for _ in pool.map(write_large, batch):
                        done += 1
                    if done % 5000 == 0:
                        print(f'large normal-size templates: {done}/50000', flush=True)
        if done != 50000:
            raise RuntimeError('Large fixture count differs from manifest')
        with db._engine.begin() as connection:
            for index, template in enumerate(templates):
                connection.execute(sa.text('''
                    UPDATE gallery_media SET
                      storage_key='originals/fixture-v2/' || left(md5(post_id::text),2) || '/' || md5(post_id::text) || '.png',
                      variant_key='variants/fixture-v2/' || left(md5(post_id::text),2) || '/' || md5(post_id::text),
                      width=:width,height=:height,has_alpha=:alpha
                    WHERE album_id=:album AND mod(post_id,8)=:index
                '''), {'width': template['width'], 'height': template['height'], 'alpha': template['alpha'],
                       'album': manifest['largeAlbumId'], 'index': index})
            connection.execute(sa.text('ANALYZE gallery_media'))
        item = db.session.get(Album, manifest['largeAlbumId'])
        parent = db.session.get(Album, manifest['metadataAlbumId']).parent_id
        albums.save_album(db.session, item.owner_id, {'name': item.name, 'parentId': parent,
                          'visibility': item.visibility, 'version': item.version}, item.id)
        db.session.commit()
        manifest['largePathAlbums'] = 17
        manifest['largeTemplates'] = [{key: (len(value) if key in ('original', 'thumb', 'preview') else value)
                                       for key, value in template.items()} for template in templates]
        manifest['previousSyntheticFilesRetained'] = True
        manifest['phase'] = 'complete'
        manifest['completedAt'] = datetime.now(timezone.utc).isoformat()
        write_manifest(manifest_path, manifest)
        print(f'Large album {manifest["largeAlbumId"]} ready at 17-level public path; 50000 file-backed media.', flush=True)
        return

    samples = assets()
    storage_root = media_root()

    def write_files(row):
        media_id, original, variant = row
        png, webp = samples[media_id % len(samples)]
        for path, data in ((keys.original_path(storage_root, original), png),
                           (keys.variant_path(storage_root, variant, 'thumb'), webp),
                           (keys.variant_path(storage_root, variant, 'preview'), webp)):
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists() or path.stat().st_size != len(data):
                path.write_bytes(data)

    for label, album_id, expected in (('small', manifest['smallAlbumId'], 10000),
                                      ('large', manifest['largeAlbumId'], 50000)):
        with db._engine.connect().execution_options(stream_results=True) as connection:
            rows = connection.execute(sa.text('select post_id,storage_key,variant_key from gallery_media '
                                              'where album_id=:id order by post_id'), {'id': album_id})
            done = 0
            with ThreadPoolExecutor(max_workers=8) as pool:
                while batch := rows.fetchmany(500):
                    for _ in pool.map(write_files, batch):
                        done += 1
                    if done % 5000 == 0:
                        print(f'{label}: {done}/{expected} synthetic originals and variants', flush=True)
        if done != expected:
            raise RuntimeError(f'{label} fixture count differs from manifest')
        with db._engine.begin() as connection:
            connection.execute(sa.text("update gallery_media set status='ready',error=null,ready_at=now() where album_id=:id"),
                               {'id': album_id})
            connection.execute(sa.text('ANALYZE gallery_media'))
        owner_id = db.session.scalar(sa.text('select owner_id from gallery_album where id=:id'), {'id': album_id})
        albums.lock_owner(db.session, owner_id)
        covers.refresh_ancestors(db.session, album_id)
        db.session.commit()
        manifest['phase'] = 'small_ready' if label == 'small' else 'complete'
        write_manifest(manifest_path, manifest)
        print(f'{label} ready: album {album_id}, {done} physical media.', flush=True)


if __name__ == '__main__':
    main()
