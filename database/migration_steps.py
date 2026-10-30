"""Transactional, explicitly invoked Gallery upgrades; never run during HTTP startup."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from szurubooru.model.base import Base
import database.models as models
import database.library_models as library_models
import database.maintenance_models as maintenance_models
import database.import_models as import_models

VERSION = 38


def upgrade_background_removal(connection):
    models.BackgroundRemovalJob.__table__.create(connection, checkfirst=True)
    connection.execute(sa.insert(models.SchemaVersion).values(version=38))


def ensure_alpha_state_schema(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_media ADD COLUMN IF NOT EXISTS alpha_state varchar(16)")
    connection.exec_driver_sql("ALTER TABLE gallery_media ADD COLUMN IF NOT EXISTS alpha_error varchar(200)")
    connection.exec_driver_sql("UPDATE gallery_media SET alpha_state = CASE WHEN has_alpha IS NULL THEN 'unprocessed' ELSE 'known' END WHERE alpha_state IS NULL")
    connection.exec_driver_sql("ALTER TABLE gallery_media ALTER COLUMN alpha_state SET DEFAULT 'unprocessed'")
    connection.exec_driver_sql("ALTER TABLE gallery_media ALTER COLUMN alpha_state SET NOT NULL")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_preview ADD COLUMN IF NOT EXISTS scope_album_id integer REFERENCES gallery_album(id)")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_preview ADD COLUMN IF NOT EXISTS states json")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_preview ADD COLUMN IF NOT EXISTS after_id integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_preview ADD COLUMN IF NOT EXISTS next_after integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_preview ADD COLUMN IF NOT EXISTS batch_limit integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_preview ADD COLUMN IF NOT EXISTS target_media_id integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_preview ADD COLUMN IF NOT EXISTS scope_counts json")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_job ADD COLUMN IF NOT EXISTS scope_album_id integer REFERENCES gallery_album(id)")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_job ADD COLUMN IF NOT EXISTS states json")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_job ADD COLUMN IF NOT EXISTS after_id integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_job ADD COLUMN IF NOT EXISTS next_after integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_job ADD COLUMN IF NOT EXISTS batch_limit integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_job ADD COLUMN IF NOT EXISTS target_media_id integer")
    connection.exec_driver_sql("ALTER TABLE gallery_alpha_backfill_job ADD COLUMN IF NOT EXISTS scope_counts json")


def upgrade_alpha_state(connection):
    ensure_alpha_state_schema(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=37))
    upgrade_background_removal(connection)


def ensure_directory_import_schema(connection):
    for model in (import_models.DirectoryImport, import_models.DirectoryImportFolder, import_models.DirectoryImportItem):
        model.__table__.create(connection, checkfirst=True)


def upgrade_directory_import(connection):
    ensure_directory_import_schema(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=36))
    upgrade_alpha_state(connection)


def ensure_media_resource_schema(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_media ALTER COLUMN storage_key TYPE varchar(255)")
    connection.exec_driver_sql("ALTER TABLE gallery_media ALTER COLUMN variant_key TYPE varchar(255)")
    connection.exec_driver_sql("ALTER TABLE gallery_media ADD COLUMN IF NOT EXISTS animation_status varchar(16)")
    connection.exec_driver_sql("ALTER TABLE gallery_media ADD COLUMN IF NOT EXISTS animation_error varchar(200)")


def upgrade_media_resources(connection):
    ensure_media_resource_schema(connection)
    connection.exec_driver_sql("""UPDATE gallery_media SET animation_status='static_only',
        animation_error='旧图片需要重建动画预览' WHERE animated=true AND animation_status IS NULL""")
    connection.execute(sa.insert(models.SchemaVersion).values(version=35))
    upgrade_directory_import(connection)


def ensure_storage_migration_schema(connection):
    for model in (maintenance_models.StorageMigrationPreview, maintenance_models.StorageMigrationJob,
                  maintenance_models.StorageMigrationItem):
        model.__table__.create(connection, checkfirst=True)


def upgrade_storage_migration(connection):
    ensure_storage_migration_schema(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=34))
    upgrade_media_resources(connection)


def ensure_maintenance_schema(connection):
    for model in (maintenance_models.MaintenancePreview, maintenance_models.MaintenanceJob,
                  maintenance_models.MaintenanceItem):
        model.__table__.create(connection, checkfirst=True)


def upgrade_maintenance(connection):
    ensure_maintenance_schema(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=33))
    upgrade_storage_migration(connection)


def upgrade_batch_limits(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_upload_settings ADD COLUMN IF NOT EXISTS max_batch_files integer NOT NULL DEFAULT 10")
    connection.exec_driver_sql("ALTER TABLE gallery_upload_settings ADD COLUMN IF NOT EXISTS max_batch_bytes bigint NOT NULL DEFAULT 209715200")
    connection.execute(sa.insert(models.SchemaVersion).values(version=32))
    upgrade_maintenance(connection)


def ensure_watermark_schema(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_media ADD COLUMN IF NOT EXISTS variant_watermark_version integer")
    maintenance_models.WatermarkSettings.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(maintenance_models.WatermarkSettings).values(id=1).on_conflict_do_nothing())


def upgrade_watermark(connection):
    ensure_watermark_schema(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=31))
    upgrade_batch_limits(connection)


def upgrade_email_workflows(connection):
    for model in (maintenance_models.AccountEmail, maintenance_models.EmailAction):
        model.__table__.create(connection, checkfirst=True)
    connection.execute(sa.insert(models.SchemaVersion).values(version=30))
    upgrade_watermark(connection)


STYLE_NAMES = ("二次元", "写实", "像素", "线稿", "水彩", "3D")
def ensure_transparency_schema(connection):
    for name, kind in (("has_alpha", "boolean"), ("animated", "boolean"),
                       ("sha256", "varchar(64)"), ("fingerprint_white", "varchar(16)"),
                       ("fingerprint_dark", "varchar(16)"), ("fingerprint_alpha", "varchar(16)"),
                       ("fingerprint_version", "integer"), ("trash_version", "integer NOT NULL DEFAULT 1")):
        connection.exec_driver_sql(f"ALTER TABLE gallery_media ADD COLUMN IF NOT EXISTS {name} {kind}")
    connection.exec_driver_sql("ALTER TABLE gallery_media DROP CONSTRAINT IF EXISTS gallery_media_status_check")
    connection.exec_driver_sql("ALTER TABLE gallery_media ADD CONSTRAINT gallery_media_status_check CHECK (status IN ('pending','processing','ready','failed','trashed'))")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_media_sha256 ON gallery_media (sha256) WHERE sha256 IS NOT NULL")
    for model in (library_models.TransparencySettings, library_models.UserTransparencyPreferences,
                  library_models.AlphaBackfillPreview, library_models.AlphaBackfillJob,
                  library_models.AlphaBackfillItem, library_models.Collection,
                  library_models.TrashPreview):
        model.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(library_models.TransparencySettings).values(
        id=1, version=1, values=library_models.TRANSPARENCY_DEFAULTS).on_conflict_do_nothing())
    connection.exec_driver_sql("""
        INSERT INTO pool_category (version,name,color,"default")
        SELECT 1,'Gallery','#6b7280',true
        WHERE NOT EXISTS (SELECT 1 FROM pool_category)
    """)


def upgrade_transparency(connection):
    ensure_transparency_schema(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=28))
    upgrade_library(connection)


def upgrade_library(connection):
    ensure_transparency_schema(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=29))
    upgrade_email_workflows(connection)


def ensure_search_indexes(connection):
    connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_artwork_title_trgm ON gallery_artwork_metadata USING gin (title gin_trgm_ops)")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_artwork_creator_trgm ON gallery_artwork_metadata USING gin (creator_name gin_trgm_ops)")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_artwork_source_url_trgm ON gallery_artwork_metadata USING gin (source_url gin_trgm_ops)")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_tag_name_trgm ON tag_name USING gin (name gin_trgm_ops)")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_tag_name_lower ON tag_name (lower(name))")
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_media_filename_trgm ON gallery_media USING gin (filename gin_trgm_ops)")


def upgrade_filename_search(connection):
    ensure_search_indexes(connection)
    connection.execute(sa.insert(models.SchemaVersion).values(version=27))
    upgrade_transparency(connection)


def upgrade_tag_governance(connection):
    models.TagMergePreview.__table__.create(connection, checkfirst=True)
    models.TagRedirect.__table__.create(connection, checkfirst=True)
    models.PublishedTag.__table__.create(connection, checkfirst=True)
    models.TagBatchPreview.__table__.create(connection, checkfirst=True)
    connection.execute(sa.insert(models.SchemaVersion).values(version=26))
    upgrade_filename_search(connection)


def upgrade_tag_style_api(connection):
    for model in (models.Style, models.StyleTag, models.StylePreview,
                  models.PersonalToken, models.TokenRateBucket):
        model.__table__.create(connection, checkfirst=True)
    for index, name in enumerate(STYLE_NAMES, 1):
        connection.execute(pg_insert(models.Style).values(id=index, name=name, order=index)
                           .on_conflict_do_nothing())
    connection.execute(sa.insert(models.SchemaVersion).values(version=25))
    upgrade_tag_governance(connection)


def upgrade_local_tagging(connection):
    for model in (models.LocalTagPolicy, models.LocalTagPreview, models.LocalTagBackfill,
                  models.LocalTagJob, models.LocalTagCandidate, models.LocalTagRejection):
        model.__table__.create(connection, checkfirst=True)
    connection.execute(sa.insert(models.SchemaVersion).values(version=24))
    upgrade_tag_style_api(connection)


def upgrade_interface_preferences(connection):
    models.UserInterfacePreferences.__table__.create(connection, checkfirst=True)
    connection.execute(sa.insert(models.SchemaVersion).values(version=23))
    upgrade_local_tagging(connection)


def upgrade_metadata_operations(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_provider ADD COLUMN IF NOT EXISTS random_extra_seconds INTEGER NOT NULL DEFAULT 0")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_provider ADD COLUMN IF NOT EXISTS diagnostic_checked_at TIMESTAMP WITH TIME ZONE")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_provider ADD COLUMN IF NOT EXISTS diagnostic_connection VARCHAR(16) NOT NULL DEFAULT 'not_tested'")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_provider ADD COLUMN IF NOT EXISTS diagnostic_capability VARCHAR(16) NOT NULL DEFAULT 'not_tested'")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_provider ADD COLUMN IF NOT EXISTS diagnostic_detail VARCHAR(300)")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_candidate ADD COLUMN IF NOT EXISTS fingerprint VARCHAR(64)")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_backfill ADD COLUMN IF NOT EXISTS next_at TIMESTAMP WITH TIME ZONE")
    models.MetadataRejection.__table__.create(connection, checkfirst=True)
    rows = connection.execute(sa.select(models.MetadataAutomationPolicy.owner_id,
        models.MetadataAutomationPolicy.draft, models.MetadataAutomationPolicy.active)).mappings()
    def upgraded(value):
        if value is None:
            return None
        scope = value["scope"]
        if "albumId" in scope:
            scope = {"albums": ([{"albumId": scope["albumId"],
                "includeDescendants": scope["includeDescendants"]}] if scope["albumId"] is not None else [])}
        return {**value, "scope": scope, "reviewMode": value.get("reviewMode", "rules_auto"),
            "schedule": value.get("schedule", {"mode": "anytime", "timezone": "Asia/Taipei",
                "start": None, "end": None, "weekdays": []}),
            "readyDelaySeconds": value.get("readyDelaySeconds", 0),
            "readyJitterSeconds": value.get("readyJitterSeconds", 0)}
    for row in rows:
        connection.execute(sa.update(models.MetadataAutomationPolicy).where(
            models.MetadataAutomationPolicy.owner_id == row["owner_id"]).values(
            draft=upgraded(row["draft"]), active=upgraded(row["active"])))
    connection.execute(sa.insert(models.SchemaVersion).values(version=22))
    upgrade_interface_preferences(connection)


def upgrade_backfill_snapshot(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_media ADD COLUMN IF NOT EXISTS ready_at TIMESTAMP WITH TIME ZONE")
    connection.exec_driver_sql("UPDATE gallery_media SET ready_at = now() WHERE status = 'ready' AND ready_at IS NULL")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_automation_preview ADD COLUMN IF NOT EXISTS snapshot_at TIMESTAMP WITH TIME ZONE")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_backfill ADD COLUMN IF NOT EXISTS snapshot_at TIMESTAMP WITH TIME ZONE")
    connection.exec_driver_sql("UPDATE gallery_metadata_backfill SET snapshot_at = created_at WHERE snapshot_at IS NULL")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_backfill ALTER COLUMN snapshot_at SET NOT NULL")
    connection.execute(sa.insert(models.SchemaVersion).values(version=21))
    upgrade_metadata_operations(connection)


def upgrade_metadata_automation(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_provider ADD COLUMN IF NOT EXISTS consent_revision INTEGER NOT NULL DEFAULT 1")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_job ADD COLUMN IF NOT EXISTS policy_owner_id INTEGER REFERENCES \"user\"(id)")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_job ADD COLUMN IF NOT EXISTS policy_version INTEGER")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_job ADD COLUMN IF NOT EXISTS backfill_id VARCHAR(32)")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_job_item ADD COLUMN IF NOT EXISTS result_count INTEGER NOT NULL DEFAULT 0")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_candidate ADD COLUMN IF NOT EXISTS automation_policy_version INTEGER")
    connection.exec_driver_sql("ALTER TABLE gallery_artwork_metadata ADD COLUMN IF NOT EXISTS automation_provider VARCHAR(16)")
    connection.exec_driver_sql("ALTER TABLE gallery_artwork_metadata DROP CONSTRAINT IF EXISTS gallery_artwork_metadata_origin_check")
    connection.exec_driver_sql("ALTER TABLE gallery_artwork_metadata ADD CONSTRAINT gallery_artwork_metadata_origin_check CHECK (origin IN ('filename','sidecar','manual','fallback','automatic'))")
    for model in (models.MetadataAutomationPolicy, models.MetadataAutomationPreview,
                  models.MetadataBackfill, models.MetadataAutomationRun, models.MetadataAppliedChange):
        model.__table__.create(connection, checkfirst=True)
    connection.execute(sa.insert(models.SchemaVersion).values(version=20))
    upgrade_backfill_snapshot(connection)


def upgrade_metadata_auth_pause(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_provider ADD COLUMN IF NOT EXISTS auth_paused BOOLEAN NOT NULL DEFAULT false")
    connection.execute(sa.insert(models.SchemaVersion).values(version=19))
    upgrade_metadata_automation(connection)


def upgrade_metadata_binding(connection):
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_preview ADD COLUMN IF NOT EXISTS provider_versions JSON NOT NULL DEFAULT '{}'::json")
    connection.exec_driver_sql("ALTER TABLE gallery_metadata_job ADD COLUMN IF NOT EXISTS provider_versions JSON NOT NULL DEFAULT '{}'::json")
    connection.execute(sa.insert(models.SchemaVersion).values(version=18))
    upgrade_metadata_auth_pause(connection)


def upgrade_metadata(connection):
    for model in (models.MetadataProvider, models.MetadataPreview, models.MetadataJob,
                  models.MetadataJobItem, models.MetadataCandidate, models.MetadataCache):
        model.__table__.create(connection, checkfirst=True)
    for provider, interval in (("vision", 5), ("danbooru", 5), ("saucenao", 15)):
        connection.execute(pg_insert(models.MetadataProvider).values(
            provider=provider, minimum_interval_seconds=interval).on_conflict_do_nothing())
    connection.execute(sa.insert(models.SchemaVersion).values(version=17))
    upgrade_metadata_binding(connection)


def upgrade_site_content(connection):
    models.SiteContentSettings.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(models.SiteContentSettings).values(id=1).on_conflict_do_nothing())
    connection.execute(sa.insert(models.SchemaVersion).values(version=16))
    upgrade_metadata(connection)


def upgrade_invitation_policy(connection):
    connection.execute(sa.text("ALTER TABLE gallery_invitation ADD COLUMN expires_at TIMESTAMPTZ"))
    connection.execute(sa.text("ALTER TABLE gallery_invitation ADD COLUMN max_uses INTEGER NOT NULL DEFAULT 1"))
    connection.execute(sa.text("ALTER TABLE gallery_invitation ADD COLUMN use_count INTEGER NOT NULL DEFAULT 0"))
    connection.execute(sa.text("UPDATE gallery_invitation SET use_count = 1 WHERE used_by IS NOT NULL"))
    connection.execute(sa.text("ALTER TABLE gallery_invitation ADD CONSTRAINT gallery_invitation_max_uses_check CHECK (max_uses BETWEEN 1 AND 100)"))
    connection.execute(sa.text("ALTER TABLE gallery_invitation ADD CONSTRAINT gallery_invitation_use_count_check CHECK (use_count >= 0 AND use_count <= max_uses)"))
    connection.execute(sa.insert(models.SchemaVersion).values(version=8))


def upgrade_email_settings(connection):
    models.EmailSettings.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(models.EmailSettings).values(id=1).on_conflict_do_nothing())
    connection.execute(sa.insert(models.SchemaVersion).values(version=9))


def upgrade_storage_policy(connection):
    models.StorageLocation.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(models.StorageLocation).values(id=1, name="本机媒体", kind="local")
                       .on_conflict_do_nothing())
    connection.execute(sa.text("SELECT setval(pg_get_serial_sequence('gallery_storage_location','id'), (SELECT MAX(id) FROM gallery_storage_location))"))
    models.StoragePolicy.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(models.StoragePolicy).values(id=1, default_location_id=1)
                       .on_conflict_do_nothing())
    connection.execute(sa.text("ALTER TABLE gallery_account ADD COLUMN storage_location_id INTEGER REFERENCES gallery_storage_location(id)"))
    connection.execute(sa.text("ALTER TABLE gallery_media ADD COLUMN storage_location_id INTEGER NOT NULL DEFAULT 1 REFERENCES gallery_storage_location(id)"))
    connection.execute(sa.insert(models.SchemaVersion).values(version=10))


def upgrade_groups(connection, *, storage_needs_upgrade=True):
    models.UploadGroup.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(models.UploadGroup).values(id=1, name="一般用户", quota_mode="inherit")
                       .on_conflict_do_nothing())
    connection.execute(pg_insert(models.UploadGroup).values(id=2, name="访客", quota_mode="inherit")
                       .on_conflict_do_nothing())
    connection.execute(sa.text("SELECT setval(pg_get_serial_sequence('gallery_upload_group','id'), (SELECT MAX(id) FROM gallery_upload_group))"))
    models.GroupLocation.__table__.create(connection, checkfirst=True)
    models.GroupPolicy.__table__.create(connection, checkfirst=True)
    connection.execute(pg_insert(models.GroupPolicy).values(id=1, default_group_id=1, guest_group_id=2)
                       .on_conflict_do_nothing())
    connection.execute(sa.text("ALTER TABLE gallery_account ADD COLUMN group_id INTEGER NOT NULL DEFAULT 1 REFERENCES gallery_upload_group(id)"))
    connection.execute(sa.text("ALTER TABLE gallery_account ADD COLUMN quota_inherit BOOLEAN NOT NULL DEFAULT false"))
    connection.execute(sa.insert(models.SchemaVersion).values(version=11))
    # The current ORM table already contains v12's rate columns on this path.
    connection.execute(sa.insert(models.SchemaVersion).values(version=12))
    upgrade_user_preferences(connection)
    upgrade_storage_governance(connection, alter=storage_needs_upgrade)


def upgrade_group_rates(connection):
    connection.execute(sa.text("ALTER TABLE gallery_upload_group ADD COLUMN max_concurrent_uploads INTEGER"))
    connection.exec_driver_sql("ALTER TABLE gallery_upload_group ADD COLUMN upload_rate_limits JSON NOT NULL DEFAULT '{\"minute\":null,\"hour\":null,\"day\":null,\"week\":null,\"month\":null}'")
    connection.execute(sa.text("ALTER TABLE gallery_upload_group ADD CONSTRAINT gallery_upload_group_concurrency_check CHECK (max_concurrent_uploads BETWEEN 1 AND 100)"))
    connection.execute(sa.insert(models.SchemaVersion).values(version=12))


def upgrade_user_preferences(connection):
    models.UserUploadPreferences.__table__.create(connection, checkfirst=True)
    connection.execute(sa.insert(models.SchemaVersion).values(version=13))


def upgrade_storage_governance(connection, *, alter=True):
    if alter:
        connection.execute(sa.text("ALTER TABLE gallery_storage_location ADD COLUMN description VARCHAR(500) NOT NULL DEFAULT ''"))
        connection.execute(sa.text("ALTER TABLE gallery_storage_location ADD COLUMN capacity_bytes BIGINT"))
        connection.execute(sa.text("ALTER TABLE gallery_storage_location ADD CONSTRAINT gallery_storage_capacity_check CHECK (capacity_bytes >= 0)"))
    connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_gallery_media_location ON gallery_media (storage_location_id)")
    connection.execute(sa.insert(models.SchemaVersion).values(version=14))
    upgrade_seed_labels(connection)


def upgrade_seed_labels(connection):
    """Rename only untouched system seeds; never rewrite administrator names."""
    session = Session(bind=connection)
    try:
        empty_rates = {name: None for name in ("minute", "hour", "day", "week", "month")}
        for group_id, old_name, new_name in ((1, "一般使用者", "一般用户"), (2, "訪客", "访客")):
            group = session.get(models.UploadGroup, group_id, with_for_update=True)
            if (group and group.name == old_name and group.version == 1 and
                    group.quota_mode == "inherit" and group.quota_bytes is None and
                    group.max_upload_bytes is None and group.max_concurrent_uploads is None and
                    group.upload_rate_limits == empty_rates and
                    group.allowed_formats == ["JPEG", "PNG", "WEBP", "GIF"] and
                    group.default_location_id is None and
                    session.scalar(sa.select(models.GroupLocation.group_id).where(
                        models.GroupLocation.group_id == group_id).limit(1)) is None and
                    session.scalar(sa.select(models.UploadGroup.id).where(
                        models.UploadGroup.name == new_name)) is None):
                group.name = new_name
                group.version += 1
        local = session.get(models.StorageLocation, 1, with_for_update=True)
        if (local and local.name == "本機媒體" and local.version == 1 and
                local.kind == "local" and local.description == "" and
                local.capacity_bytes is None and local.enabled and
                session.scalar(sa.select(models.StorageLocation.id).where(
                    models.StorageLocation.name == "本机媒体")) is None):
            local.name = "本机媒体"
            local.version += 1
        session.flush()
    finally:
        session.close()
    connection.execute(sa.insert(models.SchemaVersion).values(version=15))
    upgrade_site_content(connection)
