import sqlalchemy as sa
from szurubooru.model.base import Base
from database.core import now


class Style(Base):
    __tablename__ = "gallery_style"
    id = sa.Column(sa.Integer, primary_key=True)
    name = sa.Column(sa.Unicode(40), nullable=False, unique=True)
    enabled = sa.Column(sa.Boolean, nullable=False, default=False)
    order = sa.Column(sa.Integer, nullable=False)
    version = sa.Column(sa.Integer, nullable=False, default=1)


class StyleTag(Base):
    __tablename__ = "gallery_style_tag"
    style_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_style.id", ondelete="CASCADE"), primary_key=True)
    tag_id = sa.Column(sa.Integer, sa.ForeignKey("tag.id", ondelete="RESTRICT"), primary_key=True)
    __table_args__ = (sa.Index("ix_gallery_style_tag_tag", "tag_id", "style_id"),)


class StylePreview(Base):
    __tablename__ = "gallery_style_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    style_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_style.id", ondelete="CASCADE"), nullable=False)
    version = sa.Column(sa.Integer, nullable=False)
    values = sa.Column(sa.JSON, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class TagMergePreview(Base):
    __tablename__ = "gallery_tag_merge_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    admin_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    source_id = sa.Column(sa.Integer, sa.ForeignKey("tag.id", ondelete="CASCADE"), nullable=False)
    target_id = sa.Column(sa.Integer, sa.ForeignKey("tag.id", ondelete="CASCADE"), nullable=False)
    source_version = sa.Column(sa.Integer, nullable=False)
    target_version = sa.Column(sa.Integer, nullable=False)
    fingerprint = sa.Column(sa.String(64), nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class TagRedirect(Base):
    __tablename__ = "gallery_tag_redirect"
    old_id = sa.Column(sa.Integer, primary_key=True)
    target_id = sa.Column(sa.Integer, sa.ForeignKey("tag.id", ondelete="RESTRICT"), nullable=False)
    merged_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)


class PublishedTag(Base):
    __tablename__ = "gallery_published_tag"
    tag_id = sa.Column(sa.Integer, sa.ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True)
    published_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)


class TagBatchPreview(Base):
    __tablename__ = "gallery_tag_batch_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    media_ids = sa.Column(sa.JSON, nullable=False)
    requested_add_ids = sa.Column(sa.JSON, nullable=False)
    add_ids = sa.Column(sa.JSON, nullable=False)
    remove_ids = sa.Column(sa.JSON, nullable=False)
    fingerprints = sa.Column(sa.JSON, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class PersonalToken(Base):
    __tablename__ = "gallery_personal_token"
    id = sa.Column(sa.String(32), primary_key=True)
    user_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    name = sa.Column(sa.Unicode(80), nullable=False)
    digest = sa.Column(sa.String(64), nullable=False, unique=True)
    scopes = sa.Column(sa.JSON, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    last_used_at = sa.Column(sa.DateTime(timezone=True))
    revoked_at = sa.Column(sa.DateTime(timezone=True))
    __table_args__ = (sa.Index("ix_gallery_personal_token_user", "user_id", "created_at"),)


class TokenRateBucket(Base):
    __tablename__ = "gallery_token_rate_bucket"
    key = sa.Column(sa.String(64), primary_key=True)
    count = sa.Column(sa.Integer, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False, index=True)
