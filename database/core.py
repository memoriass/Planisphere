from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.orm import deferred

from szurubooru.model.base import Base


def now():
    return datetime.now(timezone.utc)


class Album(Base):
    __tablename__ = "gallery_album"
    id = sa.Column(sa.Integer, primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    parent_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id"))
    name = sa.Column(sa.Unicode(120), nullable=False)
    visibility = sa.Column(sa.String(10), nullable=False, default="private")
    version = sa.Column(sa.Integer, nullable=False, default=1)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    owner = sa.orm.relationship("User", lazy="selectin")
    __table_args__ = (
        sa.CheckConstraint("visibility IN ('private', 'public')"),
        sa.CheckConstraint("id <> parent_id"),
        sa.Index("ix_gallery_album_children", "owner_id", "parent_id", "id"),
        sa.Index("ix_gallery_album_public", "parent_id", "visibility", "id"),
        sa.Index("ix_gallery_album_page", "parent_id", "id"),
        sa.Index("uq_gallery_album_sibling", "owner_id", "parent_id", "name",
                 unique=True, postgresql_where=sa.text("parent_id IS NOT NULL")),
        sa.Index("uq_gallery_album_root", "owner_id", "name", unique=True,
                 postgresql_where=sa.text("parent_id IS NULL")),
    )


class AlbumCover(Base):
    """Derived subtree covers: an owner view and a public-path-only view."""
    __tablename__ = "gallery_album_cover"
    album_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id", ondelete="CASCADE"), primary_key=True)
    owner_media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id"))
    public_media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id"))


class Media(Base):
    """One primary album per Szurubooru Post, plus a persistent thumbnail job."""
    __tablename__ = "gallery_media"
    post_id = sa.Column(sa.Integer, sa.ForeignKey("post.id"), primary_key=True)
    album_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id"), nullable=False)
    storage_location_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"), nullable=False, default=1)
    filename = sa.Column(sa.Unicode(255), nullable=False)
    storage_key = sa.Column(sa.String(255), nullable=False, unique=True)
    status = sa.Column(sa.String(12), nullable=False, default="pending")
    width = sa.Column(sa.Integer)
    height = sa.Column(sa.Integer)
    has_alpha = sa.Column(sa.Boolean)
    alpha_state = sa.Column(sa.String(16), nullable=False, default="unprocessed", server_default="unprocessed")
    alpha_error = sa.Column(sa.Unicode(200))
    animated = sa.Column(sa.Boolean)
    animation_status = sa.Column(sa.String(16))
    animation_error = sa.Column(sa.Unicode(200))
    sha256 = sa.Column(sa.String(64))
    fingerprint_white = sa.Column(sa.String(16))
    fingerprint_dark = sa.Column(sa.String(16))
    fingerprint_alpha = sa.Column(sa.String(16))
    fingerprint_version = sa.Column(sa.Integer)
    variant_watermark_version = sa.Column(sa.Integer)
    trash_version = sa.Column(sa.Integer, nullable=False, default=1, server_default="1")
    mime = sa.Column(sa.String(64), nullable=False)
    variant_key = sa.Column(sa.String(255))
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    lease_until = sa.Column(sa.DateTime(timezone=True))
    claim = sa.Column(sa.String(32))
    error = sa.Column(sa.Unicode(300))
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    ready_at = sa.Column(sa.DateTime(timezone=True))
    album = sa.orm.relationship("Album", lazy="selectin")
    artwork = sa.orm.relationship("ArtworkMetadata", uselist=False, lazy="selectin")
    __table_args__ = (
        sa.CheckConstraint("status IN ('pending','processing','ready','failed','trashed')"),
        sa.Index("ix_gallery_media_page", "album_id", "post_id"),
        sa.Index("ix_gallery_media_cover", "album_id", "post_id",
                 postgresql_where=sa.text("status = 'ready'")),
        sa.Index("ix_gallery_media_jobs", "status", "lease_until", "post_id"),
        sa.Index("ix_gallery_media_location", "storage_location_id"),
        sa.Index("ix_gallery_media_sha256", "sha256", postgresql_where=sa.text("sha256 IS NOT NULL")),
    )


class ArtworkMetadata(Base):
    __tablename__ = "gallery_artwork_metadata"
    post_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    title = sa.Column(sa.Unicode(500))
    creator_name = sa.Column(sa.Unicode(200))
    source_provider = sa.Column(sa.String(24))
    source_id = sa.Column(sa.String(128))
    source_url = sa.Column(sa.Unicode(2048))
    page_index = sa.Column(sa.Integer)
    source_published_at = sa.Column(sa.DateTime(timezone=True))
    status = sa.Column(sa.String(12), nullable=False, default="unparsed")
    origin = sa.Column(sa.String(12), nullable=False, default="fallback")
    manually_edited = sa.Column(sa.Boolean, nullable=False, default=False)
    automation_provider = sa.Column(sa.String(16))
    __table_args__ = (
        sa.CheckConstraint("status IN ('unparsed','parsed','ambiguous','reviewed')"),
        sa.CheckConstraint("origin IN ('filename','sidecar','manual','fallback','automatic')"),
        sa.Index("ix_gallery_artwork_creator", "creator_name"),
        sa.Index("ix_gallery_artwork_source", "source_provider", "source_id"),
    )


class Account(Base):
    __tablename__ = "gallery_account"
    user_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    enabled = sa.Column(sa.Boolean, nullable=False, default=True)
    used_bytes = sa.Column(sa.BigInteger, nullable=False, default=0)
    quota_bytes = sa.Column(sa.BigInteger)
    group_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_upload_group.id"), nullable=False, default=1)
    quota_inherit = sa.Column(sa.Boolean, nullable=False, default=False)
    storage_location_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"))
    session_version = sa.Column(sa.Integer, nullable=False, default=1)
    __table_args__ = (sa.CheckConstraint("used_bytes >= 0"), sa.CheckConstraint("quota_bytes >= 0"))


class Invitation(Base):
    __tablename__ = "gallery_invitation"
    digest = sa.Column(sa.String(64), primary_key=True)
    created_by = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    expires_at = sa.Column(sa.DateTime(timezone=True))
    max_uses = sa.Column(sa.Integer, nullable=False, default=1)
    use_count = sa.Column(sa.Integer, nullable=False, default=0)
    used_by = sa.Column(sa.Integer, sa.ForeignKey("user.id"))
    used_at = sa.Column(sa.DateTime(timezone=True))
    __table_args__ = (sa.CheckConstraint("max_uses BETWEEN 1 AND 100"),
                      sa.CheckConstraint("use_count >= 0 AND use_count <= max_uses"))


class AuthAttempt(Base):
    """Expiring shared rate buckets; no names, IPs, or credentials are retained."""
    __tablename__ = "gallery_auth_attempt"
    key = sa.Column(sa.String(64), primary_key=True)
    count = sa.Column(sa.Integer, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False, index=True)


class SchemaVersion(Base):
    __tablename__ = "gallery_schema_version"
    version = sa.Column(sa.Integer, primary_key=True)
    applied_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
