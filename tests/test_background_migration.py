import sqlalchemy as sa
from database.migrations import upgrade
from szurubooru import db
from test_flow import album, upload


def test_v37_to_v38_preserves_media(owner):
    root = album(owner, 'migration')
    media_id = upload(owner, root['id'])['id']
    db.session.remove()
    with db._engine.begin() as connection:
        connection.exec_driver_sql('DROP TABLE gallery_background_removal_job')
        connection.exec_driver_sql('DELETE FROM gallery_schema_version WHERE version >= 38')
        connection.exec_driver_sql('INSERT INTO gallery_schema_version (version,applied_at) VALUES (37,now()) ON CONFLICT DO NOTHING')
    assert upgrade(db._engine) == 38
    with db._engine.connect() as connection:
        assert connection.scalar(sa.text('select count(*) from gallery_media where post_id=:id'), {'id':media_id}) == 1
        assert sa.inspect(connection).has_table('gallery_background_removal_job')
