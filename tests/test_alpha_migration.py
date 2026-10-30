"""The explicit v36→v37 upgrade preserves media and classifies legacy values."""
import sqlalchemy as sa

from database.migrations import VERSION, upgrade
from database.models import Media
from szurubooru import config, db
from test_flow import album, upload
from workers.runner import run_one


def test_v36_upgrade_preserves_media_and_initializes_alpha_state(owner):
    root = album(owner, 'migration')
    known = upload(owner, root['id'], 'known.png')['id']
    unknown = upload(owner, root['id'], 'old.png')['id']
    assert run_one(config.config['data_dir']) and run_one(config.config['data_dir'])
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.text('update gallery_media set has_alpha=null where post_id=:id'), {'id': unknown})
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN alpha_state, DROP COLUMN alpha_error')
        for table in ('gallery_alpha_backfill_preview', 'gallery_alpha_backfill_job'):
            for column in ('scope_album_id', 'states', 'after_id', 'next_after', 'batch_limit',
                           'target_media_id', 'scope_counts'):
                connection.exec_driver_sql(f'ALTER TABLE {table} DROP COLUMN {column}')
        connection.exec_driver_sql('DELETE FROM gallery_schema_version WHERE version >= 37')
        connection.exec_driver_sql('INSERT INTO gallery_schema_version (version,applied_at) VALUES (36,now()) ON CONFLICT DO NOTHING')
    assert VERSION == 38 and upgrade(db._engine) == 38
    with db._engine.connect() as connection:
        rows = connection.execute(sa.select(Media.post_id, Media.has_alpha, Media.alpha_state)
                                  .where(Media.post_id.in_([known, unknown])).order_by(Media.post_id)).all()
        assert rows == [(known, True, 'known'), (unknown, None, 'unprocessed')]
        assert connection.scalar(sa.text('select count(*) from gallery_album where id=:id'), {'id': root['id']}) == 1
