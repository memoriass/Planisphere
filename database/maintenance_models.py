"""Persistent account and maintenance workflows owned by Gallery."""
import sqlalchemy as sa

from szurubooru.model.base import Base
from database.models import now


class AccountEmail(Base):
    __tablename__ = "gallery_account_email"
    user_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    address = sa.Column(sa.String(254), nullable=False, unique=True)
    verified_at = sa.Column(sa.DateTime(timezone=True))


class EmailAction(Base):
    __tablename__ = "gallery_email_action"
    id = sa.Column(sa.String(32), primary_key=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    address = sa.Column(sa.String(254), nullable=False)
    purpose = sa.Column(sa.String(16), nullable=False)
    token_digest = sa.Column(sa.String(64), nullable=False, unique=True)
    token_cipher = sa.Column(sa.LargeBinary, nullable=False)
    status = sa.Column(sa.String(16), nullable=False, default="queued")
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    claim = sa.Column(sa.String(32))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    next_attempt_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    error = sa.Column(sa.Unicode(200))
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)
    consumed_at = sa.Column(sa.DateTime(timezone=True))
    base_url = sa.Column(sa.String(512), nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_email_action_queue", "status", "next_attempt_at"),
                      sa.Index("ix_gallery_email_action_user", "user_id", "created_at"),)


class WatermarkSettings(Base):
    __tablename__ = "gallery_watermark_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    enabled = sa.Column(sa.Boolean, nullable=False, default=False)
    text = sa.Column(sa.Unicode(120), nullable=False, default="")
    position = sa.Column(sa.String(16), nullable=False, default="bottom_right")
    opacity = sa.Column(sa.Integer, nullable=False, default=45)
    font_size = sa.Column(sa.Integer, nullable=False, default=24)


class MaintenancePreview(Base):
    __tablename__ = "gallery_maintenance_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    kind = sa.Column(sa.String(16), nullable=False)
    media_ids = sa.Column(sa.JSON, nullable=False)
    snapshot = sa.Column(sa.JSON, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class MaintenanceJob(Base):
    __tablename__ = "gallery_maintenance_job"
    id = sa.Column(sa.String(32), primary_key=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    kind = sa.Column(sa.String(16), nullable=False)
    status = sa.Column(sa.String(16), nullable=False, default="queued")
    total_count = sa.Column(sa.Integer, nullable=False)
    snapshot = sa.Column(sa.JSON, nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_maintenance_job_created", "created_at", "id"),)


class MaintenanceItem(Base):
    __tablename__ = "gallery_maintenance_item"
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_maintenance_job.id", ondelete="CASCADE"), primary_key=True)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), primary_key=True)
    status = sa.Column(sa.String(16), nullable=False, default="pending")
    claim = sa.Column(sa.String(32))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    error = sa.Column(sa.Unicode(200))
    __table_args__ = (sa.Index("ix_gallery_maintenance_item_queue", "status", "lease_until", "media_id"),)


class StorageMigrationPreview(Base):
    __tablename__ = "gallery_storage_migration_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    source_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"), nullable=False)
    target_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"), nullable=False)
    source_version = sa.Column(sa.Integer, nullable=False)
    target_version = sa.Column(sa.Integer, nullable=False)
    media_ids = sa.Column(sa.JSON, nullable=False)
    bytes_total = sa.Column(sa.BigInteger, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class StorageMigrationJob(Base):
    __tablename__ = "gallery_storage_migration_job"
    id = sa.Column(sa.String(32), primary_key=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    source_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"), nullable=False)
    target_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"), nullable=False)
    source_version = sa.Column(sa.Integer, nullable=False)
    target_version = sa.Column(sa.Integer, nullable=False)
    status = sa.Column(sa.String(16), nullable=False, default="queued")
    total_count = sa.Column(sa.Integer, nullable=False)
    bytes_total = sa.Column(sa.BigInteger, nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_storage_migration_job_created", "created_at", "id"),)


class StorageMigrationItem(Base):
    __tablename__ = "gallery_storage_migration_item"
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_storage_migration_job.id", ondelete="CASCADE"), primary_key=True)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), primary_key=True)
    status = sa.Column(sa.String(16), nullable=False, default="pending")
    claim = sa.Column(sa.String(32))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    error = sa.Column(sa.Unicode(200))
    __table_args__ = (sa.Index("ix_gallery_storage_migration_item_queue", "status", "lease_until", "media_id"),)
