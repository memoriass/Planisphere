"""Schema entry points; historical steps live in migration_steps.py."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session
from szurubooru.model.base import Base
import database.models as models
import database.library_models as library_models
import database.maintenance_models as maintenance_models
import database.import_models as import_models
from database.migration_steps import ensure_alpha_state_schema, upgrade_alpha_state, ensure_directory_import_schema, upgrade_directory_import
from database.migration_steps import upgrade_background_removal
from database.migration_steps import VERSION, STYLE_NAMES, ensure_media_resource_schema, upgrade_media_resources, ensure_storage_migration_schema, upgrade_storage_migration, ensure_maintenance_schema, upgrade_maintenance, upgrade_batch_limits, ensure_watermark_schema, upgrade_watermark, upgrade_email_workflows, ensure_transparency_schema, upgrade_transparency, upgrade_library, ensure_search_indexes, upgrade_filename_search, upgrade_tag_governance, upgrade_tag_style_api, upgrade_local_tagging, upgrade_interface_preferences, upgrade_metadata_operations, upgrade_backfill_snapshot, upgrade_metadata_automation, upgrade_metadata_auth_pause, upgrade_metadata_binding, upgrade_metadata, upgrade_site_content, upgrade_invitation_policy, upgrade_email_settings, upgrade_storage_policy, upgrade_groups, upgrade_group_rates, upgrade_user_preferences, upgrade_storage_governance, upgrade_seed_labels


def upgrade(engine, *, initialize=False):
    with engine.begin() as connection:
        connection.execute(sa.text("SELECT pg_advisory_xact_lock(78125, 0)"))
        existing = set(sa.inspect(connection).get_table_names())
        if "gallery_schema_version" in existing:
            current = connection.scalar(sa.select(sa.func.max(models.SchemaVersion.version))) or 0
            if current > VERSION:
                raise RuntimeError("Database is newer than this Gallery release; upgrade the application.")
            if current == VERSION:
                return current
            if initialize:
                raise RuntimeError("This Gallery database already exists; stop services, back it up, then run upgrade.")
            if current == 37:
                upgrade_background_removal(connection)
                return VERSION
            if current == 36:
                upgrade_alpha_state(connection)
                return VERSION
            if current == 35:
                upgrade_directory_import(connection)
                return VERSION
            if current == 34:
                upgrade_media_resources(connection)
                return VERSION
            if current == 33:
                upgrade_storage_migration(connection)
                return VERSION
            if current == 32:
                upgrade_maintenance(connection)
                return VERSION
            if current == 31:
                upgrade_batch_limits(connection)
                return VERSION
            if current == 30:
                upgrade_watermark(connection)
                return VERSION
            if current == 29:
                upgrade_email_workflows(connection)
                return VERSION
            if current == 28:
                upgrade_library(connection)
                return VERSION
            if current == 27:
                upgrade_transparency(connection)
                return VERSION
            if current == 26:
                upgrade_filename_search(connection)
                return VERSION
            if current == 25:
                upgrade_tag_governance(connection)
                return VERSION
            if current == 24:
                upgrade_tag_style_api(connection)
                return VERSION
            if current == 23:
                upgrade_local_tagging(connection)
                return VERSION
            if current == 22:
                upgrade_interface_preferences(connection)
                return VERSION
            if current == 21:
                upgrade_metadata_operations(connection)
                return VERSION
            if current == 20:
                upgrade_backfill_snapshot(connection)
                return VERSION
            if current == 19:
                upgrade_metadata_automation(connection)
                return VERSION
            if current == 18:
                upgrade_metadata_auth_pause(connection)
                return VERSION
            if current == 17:
                upgrade_metadata_binding(connection)
                return VERSION
            if current == 16:
                upgrade_metadata(connection)
                return VERSION
            if current == 15:
                upgrade_site_content(connection)
                return VERSION
            if current == 14:
                upgrade_seed_labels(connection)
                return VERSION
            if current == 13:
                upgrade_storage_governance(connection)
                return VERSION
            if current == 12:
                upgrade_user_preferences(connection)
                upgrade_storage_governance(connection)
                return VERSION
            if current == 11:
                upgrade_group_rates(connection)
                upgrade_user_preferences(connection)
                upgrade_storage_governance(connection)
                return VERSION
            if current == 10:
                upgrade_groups(connection)
                return VERSION
            if current == 9:
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 8:
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 7:
                upgrade_invitation_policy(connection)
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 6:
                models.SiteBranding.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.SiteBranding).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=7))
                upgrade_invitation_policy(connection)
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 5:
                models.UploadSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.UploadSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=6))
                models.SiteBranding.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.SiteBranding).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=7))
                upgrade_invitation_policy(connection)
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 4:
                models.ProxySettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.ProxySettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=5))
                models.UploadSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.UploadSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=6))
                models.SiteBranding.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.SiteBranding).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=7))
                upgrade_invitation_policy(connection)
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 3:
                models.HomepageSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.HomepageSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=4))
                models.ProxySettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.ProxySettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=5))
                models.UploadSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.UploadSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=6))
                models.SiteBranding.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.SiteBranding).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=7))
                upgrade_invitation_policy(connection)
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 2:
                models.ArtworkMetadata.__table__.create(connection, checkfirst=True)
                connection.execute(sa.insert(models.SchemaVersion).values(version=3))
                models.HomepageSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.HomepageSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=4))
                models.ProxySettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.ProxySettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=5))
                models.UploadSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.UploadSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=6))
                models.SiteBranding.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.SiteBranding).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=7))
                upgrade_invitation_policy(connection)
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
            if current == 1:
                models.SiteAppearance.__table__.create(connection, checkfirst=True)
                connection.execute(sa.insert(models.SiteAppearance).values(id=1))
                connection.execute(sa.insert(models.SchemaVersion).values(version=2))
                models.ArtworkMetadata.__table__.create(connection, checkfirst=True)
                connection.execute(sa.insert(models.SchemaVersion).values(version=3))
                models.HomepageSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.HomepageSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=4))
                models.ProxySettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.ProxySettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=5))
                models.UploadSettings.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.UploadSettings).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=6))
                models.SiteBranding.__table__.create(connection, checkfirst=True)
                connection.execute(pg_insert(models.SiteBranding).values(id=1).on_conflict_do_nothing())
                connection.execute(sa.insert(models.SchemaVersion).values(version=7))
                upgrade_invitation_policy(connection)
                upgrade_email_settings(connection)
                upgrade_storage_policy(connection)
                upgrade_groups(connection, storage_needs_upgrade=False)
                return VERSION
        if initialize:
            if existing:
                raise RuntimeError("Init requires an empty database; use upgrade for existing Gallery data.")
            Base.metadata.create_all(connection)
        elif not {"user", "post", "gallery_album", "gallery_media"}.issubset(existing):
            raise RuntimeError("Expected an existing Gallery database. Use init only for a fresh database.")
        # Prevent old web/worker processes from racing the one-time usage backfill.
        # Operators must still stop writes before upgrading, as documented.
        connection.execute(sa.text('LOCK TABLE "user", post, gallery_album, gallery_media IN SHARE ROW EXCLUSIVE MODE'))
        for table in (models.SchemaVersion, models.StorageLocation, models.StoragePolicy,
                      models.UploadGroup, models.GroupLocation, models.GroupPolicy,
                      models.UserUploadPreferences, models.UserInterfacePreferences,
                      models.SiteSettings, models.SiteContentSettings, models.Account,
                      models.Invitation, models.AuthAttempt, models.AlbumCover, models.SiteAppearance,
                      models.ArtworkMetadata, models.HomepageSettings, models.ProxySettings,
                      models.UploadSettings, models.SiteBranding, models.EmailSettings,
                      models.MetadataProvider, models.MetadataPreview, models.MetadataJob,
                      models.MetadataJobItem, models.MetadataCandidate, models.MetadataCache,
                      models.MetadataAutomationPolicy, models.MetadataAutomationPreview,
                      models.MetadataBackfill, models.MetadataAutomationRun,
                      models.MetadataAppliedChange, models.MetadataRejection,
                      models.LocalTagPolicy, models.LocalTagPreview, models.LocalTagBackfill,
                      models.LocalTagJob, models.LocalTagCandidate, models.LocalTagRejection,
                      models.Style, models.StyleTag, models.StylePreview,
                      models.PersonalToken, models.TokenRateBucket):
            table.__table__.create(connection, checkfirst=True)
        for table in (models.Album, models.Media):
            for index in table.__table__.indexes:
                index.create(connection, checkfirst=True)
        ensure_search_indexes(connection)
        ensure_transparency_schema(connection)
        for model in (maintenance_models.AccountEmail, maintenance_models.EmailAction):
            model.__table__.create(connection, checkfirst=True)
        ensure_watermark_schema(connection)
        ensure_maintenance_schema(connection)
        ensure_storage_migration_schema(connection)
        ensure_media_resource_schema(connection)
        ensure_directory_import_schema(connection)
        ensure_alpha_state_schema(connection)
        models.BackgroundRemovalJob.__table__.create(connection, checkfirst=True)
        session = Session(bind=connection)
        try:
            if session.get(models.SiteAppearance, 1) is None:
                session.add(models.SiteAppearance(id=1))
            if session.get(models.HomepageSettings, 1) is None:
                session.add(models.HomepageSettings(id=1))
            if session.get(models.ProxySettings, 1) is None:
                session.add(models.ProxySettings(id=1))
            if session.get(models.UploadSettings, 1) is None:
                session.add(models.UploadSettings(id=1))
            if session.get(models.SiteBranding, 1) is None:
                session.add(models.SiteBranding(id=1))
            if session.get(models.EmailSettings, 1) is None:
                session.add(models.EmailSettings(id=1))
            if session.get(models.SiteContentSettings, 1) is None:
                session.add(models.SiteContentSettings(id=1))
            for provider, interval in (("vision", 5), ("danbooru", 5), ("saucenao", 15)):
                if session.get(models.MetadataProvider, provider) is None:
                    session.add(models.MetadataProvider(provider=provider, minimum_interval_seconds=interval))
            if session.get(models.StorageLocation, 1) is None:
                session.add(models.StorageLocation(id=1, name="本机媒体", kind="local"))
                session.flush()
            connection.execute(sa.text("SELECT setval(pg_get_serial_sequence('gallery_storage_location','id'), (SELECT MAX(id) FROM gallery_storage_location))"))
            if session.get(models.StoragePolicy, 1) is None:
                session.add(models.StoragePolicy(id=1, default_location_id=1))
            for group_id, name in ((1, "一般用户"), (2, "访客")):
                if session.get(models.UploadGroup, group_id) is None:
                    session.add(models.UploadGroup(id=group_id, name=name))
            session.flush()
            for index, name in enumerate(STYLE_NAMES, 1):
                if session.get(models.Style, index) is None:
                    session.add(models.Style(id=index, name=name, order=index))
            session.flush()
            connection.execute(sa.text("SELECT setval(pg_get_serial_sequence('gallery_upload_group','id'), (SELECT MAX(id) FROM gallery_upload_group))"))
            if session.get(models.GroupPolicy, 1) is None:
                session.add(models.GroupPolicy(id=1, default_group_id=1, guest_group_id=2))
            if session.get(models.SiteSettings, 1) is None:
                session.add(models.SiteSettings(id=1))
                session.flush()
            connection.execute(sa.text('''
                INSERT INTO gallery_account (user_id,enabled,used_bytes,quota_bytes,session_version,group_id,quota_inherit)
                SELECT u.id,true,COALESCE(usage.bytes,0),s.default_quota_bytes,1,1,false
                FROM "user" u CROSS JOIN gallery_settings s
                LEFT JOIN (
                    SELECT a.owner_id,SUM(COALESCE(p.file_size,0)) AS bytes
                    FROM gallery_media m JOIN post p ON p.id=m.post_id
                    JOIN gallery_album a ON a.id=m.album_id GROUP BY a.owner_id
                ) usage ON usage.owner_id=u.id
                ON CONFLICT (user_id) DO NOTHING
            '''))
            from app.albums.covers import rebuild
            rebuild(session)
            session.add(models.SchemaVersion(version=VERSION))
            session.flush()
        finally:
            session.close()
    return VERSION


def require_current(engine):
    with engine.connect() as connection:
        if not sa.inspect(connection).has_table("gallery_schema_version"):
            raise RuntimeError("Run python -m app upgrade before starting Gallery.")
        current = connection.scalar(sa.select(sa.func.max(models.SchemaVersion.version)))
        if current != VERSION:
            raise RuntimeError("Gallery schema version mismatch; use the matching release and upgrade.")
