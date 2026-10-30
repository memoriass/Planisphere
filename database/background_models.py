"""Short-lived background removal jobs; image bytes live in the instance temp area."""
import sqlalchemy as sa
from szurubooru.model.base import Base
from database.core import now


class BackgroundRemovalJob(Base):
    __tablename__ = 'gallery_background_removal_job'
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    media_id = sa.Column(sa.Integer, sa.ForeignKey('gallery_media.post_id', ondelete='SET NULL'))
    status = sa.Column(sa.String(16), nullable=False, default='queued', index=True)
    error = sa.Column(sa.Unicode(200))
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False, index=True)
    claim = sa.Column(sa.String(32))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    saved_media_id = sa.Column(sa.Integer)
    saved_album_id = sa.Column(sa.Integer)
