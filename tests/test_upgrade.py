import pytest
import sqlalchemy as sa
from uuid import uuid4

from szurubooru import db
import database.models as models
import database.library_models as library_models
import database.maintenance_models as maintenance_models
from database.migrations import upgrade, require_current, VERSION
from test_flow import API, album, upload


def test_init_preserves_non_gallery_old_and_current_databases(owner):
    root = album(owner, 'init preservation fixture')
    db.session.remove()
    schema = 'gallery_init_probe_' + uuid4().hex
    with db._engine.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        connection.exec_driver_sql(f'CREATE TABLE "{schema}".sentinel (id integer primary key)')
        connection.exec_driver_sql(f'INSERT INTO "{schema}".sentinel VALUES (7)')
    isolated = sa.create_engine(db._engine.url, connect_args={'options': f'-csearch_path={schema}'})
    try:
        with pytest.raises(RuntimeError, match='empty database'):
            upgrade(isolated, initialize=True)
        with isolated.connect() as connection:
            assert sa.inspect(connection).get_table_names() == ['sentinel']
            assert connection.scalar(sa.text('select id from sentinel')) == 7
    finally:
        isolated.dispose()
        with db._engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')

    with db._engine.connect() as connection:
        versions = connection.execute(sa.select(models.SchemaVersion.version,
                                                 models.SchemaVersion.applied_at)).all()
        tables = set(sa.inspect(connection).get_table_names())
    assert upgrade(db._engine, initialize=True) == VERSION
    with db._engine.connect() as connection:
        assert set(sa.inspect(connection).get_table_names()) == tables
        assert connection.scalar(sa.select(models.Album.id).where(models.Album.id == root['id'])) == root['id']
        assert connection.execute(sa.select(models.SchemaVersion.version,
                                            models.SchemaVersion.applied_at)).all() == versions

    try:
        with db._engine.begin() as connection:
            connection.execute(sa.delete(models.SchemaVersion))
            connection.execute(sa.insert(models.SchemaVersion).values(version=VERSION - 1))
        with pytest.raises(RuntimeError, match='already exists'):
            upgrade(db._engine, initialize=True)
        with db._engine.connect() as connection:
            assert set(sa.inspect(connection).get_table_names()) == tables
            assert connection.scalar(sa.select(models.SchemaVersion.version)) == VERSION - 1
            assert connection.scalar(sa.select(models.Album.id).where(models.Album.id == root['id'])) == root['id']
    finally:
        with db._engine.begin() as connection:
            connection.execute(sa.delete(models.SchemaVersion))
            connection.execute(sa.insert(models.SchemaVersion),
                               [{'version': version, 'applied_at': applied} for version, applied in versions])


def test_upgrade_backfills_usage_preserves_data_and_replays(owner):
    root = album(owner)
    photo = upload(owner, root['id'])
    before = owner.get(API + '/me').json
    db.session.remove()
    with db._engine.begin() as connection:
        models.Account.__table__.drop(connection)
        models.SchemaVersion.__table__.drop(connection)
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        row = connection.execute(sa.select(models.Account)).mappings().one()
        assert row['used_bytes'] == before['usedBytes']
        assert row['quota_bytes'] == 10 * 1024**3
        assert connection.scalar(sa.select(models.Media.post_id)) == photo['id']
        assert connection.scalar(sa.select(models.Album.id)) == root['id']
    with db._engine.begin() as connection:
        connection.execute(sa.update(models.Account).values(quota_bytes=0))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert connection.scalar(sa.select(models.Account.quota_bytes)) == 0
        assert connection.scalar(sa.select(models.Account.used_bytes)) == before['usedBytes']
    require_current(db._engine)


def test_upgrade_rolls_back_failed_backfill(owner, monkeypatch):
    import app.albums.covers as covers
    original = covers.rebuild
    db.session.remove()
    with db._engine.begin() as connection:
        models.Account.__table__.drop(connection)
        models.SchemaVersion.__table__.drop(connection)
    def fail(session):
        raise RuntimeError('simulated upgrade failure')
    monkeypatch.setattr(covers, 'rebuild', fail)
    with pytest.raises(RuntimeError, match='simulated'):
        upgrade(db._engine)
    with db._engine.connect() as connection:
        assert not sa.inspect(connection).has_table('gallery_account')
        assert not sa.inspect(connection).has_table('gallery_schema_version')
    monkeypatch.setattr(covers, 'rebuild', original)
    assert upgrade(db._engine) == VERSION


def test_v10_upgrade_creates_groups_and_rate_columns(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE gallery_account DROP COLUMN group_id, DROP COLUMN quota_inherit')
        for table in (models.GroupPolicy, models.GroupLocation, models.UploadGroup):
            table.__table__.drop(connection)
        connection.exec_driver_sql('ALTER TABLE gallery_storage_location DROP CONSTRAINT IF EXISTS gallery_storage_capacity_check')
        connection.exec_driver_sql('ALTER TABLE gallery_storage_location DROP COLUMN IF EXISTS description, DROP COLUMN IF EXISTS capacity_bytes')
        connection.exec_driver_sql('DROP INDEX IF EXISTS ix_gallery_media_location')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 11))
        if connection.scalar(sa.select(models.SchemaVersion.version).where(models.SchemaVersion.version == 10)) is None:
            connection.execute(sa.insert(models.SchemaVersion).values(version=10))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        account = connection.execute(sa.select(models.Account.group_id, models.Account.quota_inherit)).one()
        assert account == (1, False)
        groups = connection.execute(sa.select(models.UploadGroup.id, models.UploadGroup.upload_rate_limits)
                                    .order_by(models.UploadGroup.id)).all()
        assert len(groups) == 2 and groups[0].upload_rate_limits['minute'] is None


def test_v14_upgrade_renames_only_untouched_system_seeds(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id == 1)
                           .values(name='一般使用者', version=1))
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id == 2)
                           .values(name='訪客', version=1))
        connection.execute(sa.update(models.StorageLocation).where(models.StorageLocation.id == 1)
                           .values(name='本機媒體', version=1))
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 15))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        groups = connection.execute(sa.select(models.UploadGroup.id, models.UploadGroup.name,
                                              models.UploadGroup.version).where(
            models.UploadGroup.id.in_([1, 2])).order_by(models.UploadGroup.id)).all()
        assert groups == [(1, '一般用户', 2), (2, '访客', 2)]
        local = connection.execute(sa.select(models.StorageLocation.name, models.StorageLocation.version)
                                   .where(models.StorageLocation.id == 1)).one()
        assert local == ('本机媒体', 2)
    assert upgrade(db._engine) == VERSION


def test_v14_upgrade_preserves_edited_seed_names(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id == 1)
                           .values(name='自定义组', version=2))
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id == 2)
                           .values(name='訪客', version=2))
        connection.execute(sa.update(models.StorageLocation).where(models.StorageLocation.id == 1)
                           .values(name='自定义本机盘', version=2))
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 15))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        groups = connection.execute(sa.select(models.UploadGroup.id, models.UploadGroup.name,
                                              models.UploadGroup.version).where(
            models.UploadGroup.id.in_([1, 2])).order_by(models.UploadGroup.id)).all()
        assert groups == [(1, '自定义组', 2), (2, '訪客', 2)]
        local = connection.execute(sa.select(models.StorageLocation.name, models.StorageLocation.version)
                                   .where(models.StorageLocation.id == 1)).one()
        assert local == ('自定义本机盘', 2)


def test_v14_upgrade_does_not_collide_with_existing_group_name(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.update(models.UploadGroup).where(models.UploadGroup.id == 1)
                           .values(name='一般使用者', version=1))
        connection.execute(sa.insert(models.UploadGroup).values(name='一般用户'))
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 15))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        group = connection.execute(sa.select(models.UploadGroup.name, models.UploadGroup.version)
                                   .where(models.UploadGroup.id == 1)).one()
        assert group == ('一般使用者', 1)


def test_v14_upgrade_does_not_collide_with_existing_location_name(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.update(models.StorageLocation).where(models.StorageLocation.id == 1)
                           .values(name='本機媒體', version=1))
        custom_id = connection.scalar(sa.insert(models.StorageLocation).values(
            name='本机媒体', kind='s3', endpoint_url='https://example.invalid',
            bucket='custom').returning(models.StorageLocation.id))
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 15))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        locations = connection.execute(sa.select(models.StorageLocation.id,
                                                 models.StorageLocation.name,
                                                 models.StorageLocation.version).where(
            models.StorageLocation.id.in_([1, custom_id])).order_by(models.StorageLocation.id)).all()
        assert locations == [(1, '本機媒體', 1), (custom_id, '本机媒体', 1)]


def test_v15_upgrade_adds_empty_site_content_without_changing_existing_settings(owner):
    original = owner.get(API + '/admin/settings').json
    db.session.remove()
    with db._engine.begin() as connection:
        models.SiteContentSettings.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 16))
    assert upgrade(db._engine) == VERSION
    assert owner.get(API + '/admin/settings').json == original
    with db._engine.connect() as connection:
        content = connection.execute(sa.select(models.SiteContentSettings)).mappings().one()
        assert content['version'] == 1 and content['keywords'] == ''
        assert content['filing_number'] == '' and content['announcement_enabled'] is False
    assert upgrade(db._engine) == VERSION


def test_v19_upgrade_adds_automation_without_changing_existing_media(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        before = connection.scalar(sa.text('SELECT count(*) FROM gallery_media'))
        for table in ('gallery_metadata_applied_change', 'gallery_metadata_automation_run',
                      'gallery_metadata_backfill', 'gallery_metadata_automation_preview',
                      'gallery_metadata_automation_policy'):
            connection.exec_driver_sql(f'DROP TABLE {table}')
        for table, column in (('gallery_metadata_provider', 'consent_revision'),
                              ('gallery_metadata_job', 'policy_owner_id'),
                              ('gallery_metadata_job', 'policy_version'),
                              ('gallery_metadata_job', 'backfill_id'),
                              ('gallery_metadata_job_item', 'result_count'),
                              ('gallery_metadata_candidate', 'automation_policy_version'),
                              ('gallery_artwork_metadata', 'automation_provider')):
            connection.exec_driver_sql(f'ALTER TABLE {table} DROP COLUMN {column}')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 20))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_media')) == before
        assert 'dispatch_done' in {column['name'] for column in sa.inspect(connection).get_columns('gallery_metadata_backfill')}
        assert 'automation_policy_version' in {column['name'] for column in sa.inspect(connection).get_columns('gallery_metadata_candidate')}
        assert 'ready_at' in {column['name'] for column in sa.inspect(connection).get_columns('gallery_media')}


def test_v21_upgrade_preserves_single_album_automation_authorization(owner):
    root = owner.post(API + '/albums', json={'name': 'legacy scope', 'parentId': None,
                                            'visibility': 'private'}).json
    user_id = owner.get(API + '/session').json['user']['id']
    legacy = {'scope': {'albumId': root['id'], 'includeDescendants': True},
              'providers': ['filename'], 'processNewUploads': True,
              'autoApply': {'filenameFields': True, 'exactMd5Source': True, 'visionTags': True}}
    db.session.remove()
    with db._engine.begin() as connection:
        connection.execute(sa.insert(models.MetadataAutomationPolicy).values(
            owner_id=user_id, version=2, active_version=2, enabled=True,
            draft=legacy, active=legacy, active_provider_revisions={'filename': 1}))
        models.MetadataRejection.__table__.drop(connection)
        for table, column in (('gallery_metadata_provider', 'random_extra_seconds'),
                              ('gallery_metadata_provider', 'diagnostic_checked_at'),
                              ('gallery_metadata_provider', 'diagnostic_connection'),
                              ('gallery_metadata_provider', 'diagnostic_capability'),
                              ('gallery_metadata_provider', 'diagnostic_detail'),
                              ('gallery_metadata_candidate', 'fingerprint'),
                              ('gallery_metadata_backfill', 'next_at')):
            connection.exec_driver_sql(f'ALTER TABLE {table} DROP COLUMN {column}')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 22))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        policy = connection.execute(sa.select(models.MetadataAutomationPolicy).where(
            models.MetadataAutomationPolicy.owner_id == user_id)).mappings().one()
        assert policy['enabled'] and policy['version'] == policy['active_version'] == 2
        assert policy['active']['scope'] == {'albums': [{'albumId': root['id'],
                                                       'includeDescendants': True}]}
        assert policy['active']['reviewMode'] == 'rules_auto'
        assert policy['active']['schedule']['mode'] == 'anytime'


def test_v22_upgrade_adds_empty_interface_preferences_without_changing_existing_data(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        before_media = connection.scalar(sa.text('SELECT count(*) FROM gallery_media'))
        before_branding = connection.execute(sa.select(models.SiteBranding.locale,
            models.SiteBranding.time_zone).where(models.SiteBranding.id == 1)).one()
        models.UserInterfacePreferences.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 23))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_media')) == before_media
        assert connection.execute(sa.select(models.SiteBranding.locale,
            models.SiteBranding.time_zone).where(models.SiteBranding.id == 1)).one() == before_branding
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_user_interface_preferences')) == 0
    assert owner.get(API + '/me/interface-preferences').json == {
        'version': 0, 'values': {'locale': 'zh-CN', 'theme': 'light'}}


def test_v23_upgrade_adds_independent_local_tag_tables(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        before_media = connection.scalar(sa.text('SELECT count(*) FROM gallery_media'))
        for model in (models.LocalTagCandidate, models.LocalTagRejection, models.LocalTagJob,
                      models.LocalTagBackfill, models.LocalTagPreview, models.LocalTagPolicy):
            model.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 24))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_media')) == before_media
        assert sa.inspect(connection).has_table('gallery_local_tag_policy')
        assert sa.inspect(connection).has_table('gallery_local_tag_candidate')
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_local_tag_job')) == 0


def test_v24_upgrade_adds_styles_and_personal_tokens(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        for model in (models.StylePreview, models.StyleTag, models.PersonalToken,
                      models.TokenRateBucket, models.Style):
            model.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 25))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_style')) == 6
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_style WHERE enabled')) == 0
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_personal_token')) == 0


def test_v25_upgrade_adds_tag_governance_tables(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        for model in (models.TagMergePreview, models.TagRedirect, models.PublishedTag,
                      models.TagBatchPreview):
            model.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 26))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        for name in ('gallery_tag_merge_preview', 'gallery_tag_redirect',
                     'gallery_published_tag', 'gallery_tag_batch_preview'):
            assert sa.inspect(connection).has_table(name)


def test_v26_upgrade_adds_filename_search_index(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.exec_driver_sql('DROP INDEX IF EXISTS ix_gallery_media_filename_trgm')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 27))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert 'ix_gallery_media_filename_trgm' in {
            item['name'] for item in sa.inspect(connection).get_indexes('gallery_media')}


def test_fresh_schema_has_metadata_and_filename_search_indexes(owner):
    with db._engine.connect() as connection:
        assert 'ix_gallery_media_filename_trgm' in {
            item['name'] for item in sa.inspect(connection).get_indexes('gallery_media')}
        assert 'ix_gallery_artwork_title_trgm' in {
            item['name'] for item in sa.inspect(connection).get_indexes('gallery_artwork_metadata')}


def test_v27_upgrade_adds_transparency_schema(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        for model in (library_models.AlphaBackfillItem, library_models.AlphaBackfillJob,
                      library_models.AlphaBackfillPreview, library_models.UserTransparencyPreferences,
                      library_models.TransparencySettings):
            model.__table__.drop(connection)
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN IF EXISTS has_alpha')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 28))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert 'has_alpha' in {column['name'] for column in sa.inspect(connection).get_columns('gallery_media')}
        assert sa.inspect(connection).has_table('gallery_alpha_backfill_item')
        assert connection.scalar(sa.text('SELECT count(*) FROM gallery_transparency_settings')) == 1


def test_v28_upgrade_adds_collection_and_trash_schema(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        library_models.TrashPreview.__table__.drop(connection)
        library_models.Collection.__table__.drop(connection)
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN IF EXISTS trash_version')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 29))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert sa.inspect(connection).has_table('gallery_collection')
        assert sa.inspect(connection).has_table('gallery_trash_preview')
        assert 'trash_version' in {column['name'] for column in sa.inspect(connection).get_columns('gallery_media')}


def test_v30_upgrade_adds_watermark_settings_and_media_version(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        maintenance_models.WatermarkSettings.__table__.drop(connection)
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN IF EXISTS variant_watermark_version')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 31))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert sa.inspect(connection).has_table('gallery_watermark_settings')
        assert 'variant_watermark_version' in {
            column['name'] for column in sa.inspect(connection).get_columns('gallery_media')}


def test_v29_upgrade_adds_email_workflow_tables(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        maintenance_models.EmailAction.__table__.drop(connection)
        maintenance_models.AccountEmail.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 30))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert sa.inspect(connection).has_table('gallery_account_email')
        assert sa.inspect(connection).has_table('gallery_email_action')


def test_v31_upgrade_adds_batch_limits(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE gallery_upload_settings DROP COLUMN IF EXISTS max_batch_files')
        connection.exec_driver_sql('ALTER TABLE gallery_upload_settings DROP COLUMN IF EXISTS max_batch_bytes')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 32))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        columns = {column['name'] for column in sa.inspect(connection).get_columns('gallery_upload_settings')}
        assert {'max_batch_files', 'max_batch_bytes'} <= columns


def test_v32_upgrade_adds_maintenance_jobs(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        for model in (maintenance_models.MaintenanceItem, maintenance_models.MaintenanceJob,
                      maintenance_models.MaintenancePreview):
            model.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 33))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert sa.inspect(connection).has_table('gallery_maintenance_job')
        assert sa.inspect(connection).has_table('gallery_maintenance_item')


def test_v33_upgrade_adds_storage_migration_jobs(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        for model in (maintenance_models.StorageMigrationItem,
                      maintenance_models.StorageMigrationJob,
                      maintenance_models.StorageMigrationPreview):
            model.__table__.drop(connection)
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 34))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        assert sa.inspect(connection).has_table('gallery_storage_migration_preview')
        assert sa.inspect(connection).has_table('gallery_storage_migration_job')
        assert sa.inspect(connection).has_table('gallery_storage_migration_item')


def test_v34_upgrade_adds_media_resource_keys_and_animation_state(owner):
    db.session.remove()
    with db._engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN animation_status')
        connection.exec_driver_sql('ALTER TABLE gallery_media DROP COLUMN animation_error')
        connection.exec_driver_sql('ALTER TABLE gallery_media ALTER COLUMN storage_key TYPE varchar(32)')
        connection.exec_driver_sql('ALTER TABLE gallery_media ALTER COLUMN variant_key TYPE varchar(64)')
        connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version >= 35))
    assert upgrade(db._engine) == VERSION
    with db._engine.connect() as connection:
        columns = {column['name']: column for column in sa.inspect(connection).get_columns('gallery_media')}
        assert columns['storage_key']['type'].length == 255
        assert columns['variant_key']['type'].length == 255
        assert {'animation_status', 'animation_error'} <= set(columns)


def test_upgrade_rejects_newer_schema(owner):
    with db._engine.begin() as connection:
        connection.execute(sa.insert(models.SchemaVersion).values(version=VERSION + 1))
    try:
        with pytest.raises(RuntimeError, match='newer'):
            upgrade(db._engine)
        with pytest.raises(RuntimeError, match='mismatch'):
            require_current(db._engine)
    finally:
        with db._engine.begin() as connection:
            connection.execute(sa.delete(models.SchemaVersion).where(models.SchemaVersion.version > VERSION))
