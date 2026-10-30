"""Gallery-owned transparency and library workflow state around upstream Posts/Pools."""
import sqlalchemy as sa

from szurubooru.model.base import Base
from database.models import now

TRANSPARENCY_DEFAULTS = {"mode": "checker", "color": "#e8e8e8",
    "checkerLight": "#ffffff", "checkerDark": "#dce0e5", "size": 16, "thumbnails": False}


class TransparencySettings(Base):
    __tablename__ = "gallery_transparency_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    values = sa.Column(sa.JSON, nullable=False)


class UserTransparencyPreferences(Base):
    __tablename__ = "gallery_user_transparency_preferences"
    user_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    values = sa.Column(sa.JSON, nullable=False)


class AlphaBackfillPreview(Base):
    __tablename__ = "gallery_alpha_backfill_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    media_ids = sa.Column(sa.JSON, nullable=False)
    scope_album_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id"))
    states = sa.Column(sa.JSON)
    after_id = sa.Column(sa.Integer)
    next_after = sa.Column(sa.Integer)
    batch_limit = sa.Column(sa.Integer)
    target_media_id = sa.Column(sa.Integer)
    scope_counts = sa.Column(sa.JSON)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class AlphaBackfillJob(Base):
    __tablename__ = "gallery_alpha_backfill_job"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    status = sa.Column(sa.String(16), nullable=False, default="queued")
    total_count = sa.Column(sa.Integer, nullable=False)
    scope_album_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id"))
    states = sa.Column(sa.JSON)
    after_id = sa.Column(sa.Integer)
    next_after = sa.Column(sa.Integer)
    batch_limit = sa.Column(sa.Integer)
    target_media_id = sa.Column(sa.Integer)
    scope_counts = sa.Column(sa.JSON)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_alpha_job_owner", "owner_id", "created_at"),)


class AlphaBackfillItem(Base):
    __tablename__ = "gallery_alpha_backfill_item"
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_alpha_backfill_job.id", ondelete="CASCADE"), primary_key=True)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), primary_key=True)
    status = sa.Column(sa.String(16), nullable=False, default="pending")
    claim = sa.Column(sa.String(32))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    error = sa.Column(sa.Unicode(200))
    __table_args__ = (sa.Index("ix_gallery_alpha_item_queue", "status", "lease_until", "media_id"),)


class Collection(Base):
    __tablename__ = "gallery_collection"
    pool_id = sa.Column(sa.Integer, sa.ForeignKey("pool.id", ondelete="CASCADE"), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    name = sa.Column(sa.Unicode(120), nullable=False)
    visibility = sa.Column(sa.String(10), nullable=False, default="private")
    version = sa.Column(sa.Integer, nullable=False, default=1)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_collection_owner", "owner_id", "pool_id"),
                      sa.Index("ix_gallery_collection_public", "visibility", "pool_id"),)


class TrashPreview(Base):
    __tablename__ = "gallery_trash_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), nullable=False)
    media_version = sa.Column(sa.Integer, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)
