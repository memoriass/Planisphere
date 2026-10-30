"""Persistent, confirmed local-directory import snapshots and receipts."""
import sqlalchemy as sa

from szurubooru.model.base import Base
from database.core import now


class DirectoryImport(Base):
    __tablename__ = "gallery_directory_import"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    source_root = sa.Column(sa.UnicodeText, nullable=False)
    parent_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id"), nullable=False)
    parent_snapshot = sa.Column(sa.JSON, nullable=False)
    visibility = sa.Column(sa.String(10), nullable=False)
    duplicate_policy = sa.Column(sa.String(10), nullable=False)
    status = sa.Column(sa.String(16), nullable=False, default="preview")
    ignored_count = sa.Column(sa.Integer, nullable=False, default=0)
    skipped_links = sa.Column(sa.Integer, nullable=False, default=0)
    duplicate_owner_count = sa.Column(sa.Integer, nullable=False, default=0)
    duplicate_batch_count = sa.Column(sa.Integer, nullable=False, default=0)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_directory_import_queue", "status", "created_at"),)


class DirectoryImportFolder(Base):
    __tablename__ = "gallery_directory_import_folder"
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_directory_import.id", ondelete="CASCADE"), primary_key=True)
    path = sa.Column(sa.UnicodeText, primary_key=True)
    parent_path = sa.Column(sa.UnicodeText, nullable=False)
    name = sa.Column(sa.Unicode(120), nullable=False)
    depth = sa.Column(sa.Integer, nullable=False)
    album_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id"))
    status = sa.Column(sa.String(16), nullable=False, default="pending")
    error = sa.Column(sa.Unicode(300))
    __table_args__ = (sa.Index("ix_gallery_import_folder_queue", "job_id", "status", "depth"),)


class DirectoryImportItem(Base):
    __tablename__ = "gallery_directory_import_item"
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_directory_import.id", ondelete="CASCADE"), primary_key=True)
    ordinal = sa.Column(sa.Integer, primary_key=True)
    path = sa.Column(sa.UnicodeText, nullable=False)
    folder = sa.Column(sa.UnicodeText, nullable=False)
    size = sa.Column(sa.BigInteger)
    sha256 = sa.Column(sa.String(64))
    duplicate_owner = sa.Column(sa.Boolean, nullable=False, default=False)
    duplicate_earlier = sa.Column(sa.Boolean, nullable=False, default=False)
    status = sa.Column(sa.String(16), nullable=False, default="pending")
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id"))
    claim = sa.Column(sa.String(32))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    error = sa.Column(sa.Unicode(300))
    __table_args__ = (sa.UniqueConstraint("job_id", "path"),
                      sa.Index("ix_gallery_import_item_queue", "job_id", "status", "ordinal"))
