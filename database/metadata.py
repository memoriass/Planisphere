import sqlalchemy as sa
from szurubooru.model.base import Base
from sqlalchemy.orm import deferred
from database.core import now


class MetadataProvider(Base):
    __tablename__ = "gallery_metadata_provider"
    provider = sa.Column(sa.String(16), primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    enabled = sa.Column(sa.Boolean, nullable=False, default=False)
    base_url = sa.Column(sa.Unicode(500))
    model = sa.Column(sa.Unicode(120))
    api_key_cipher = deferred(sa.Column(sa.LargeBinary))
    minimum_interval_seconds = sa.Column(sa.Integer, nullable=False, default=5)
    random_extra_seconds = sa.Column(sa.Integer, nullable=False, default=0)
    short_window_budget = sa.Column(sa.Integer, nullable=False, default=4)
    daily_budget = sa.Column(sa.Integer, nullable=False, default=50)
    timeout_seconds = sa.Column(sa.Integer, nullable=False, default=30)
    max_retries = sa.Column(sa.Integer, nullable=False, default=2)
    cooldown_seconds = sa.Column(sa.Integer, nullable=False, default=60)
    allowed_album_ids = sa.Column(sa.JSON, nullable=False, default=list)
    allowed_user_ids = sa.Column(sa.JSON, nullable=False, default=list)
    next_allowed_at = sa.Column(sa.DateTime(timezone=True))
    busy_until = sa.Column(sa.DateTime(timezone=True))
    window_started_at = sa.Column(sa.DateTime(timezone=True))
    window_used = sa.Column(sa.Integer, nullable=False, default=0)
    day_started_at = sa.Column(sa.DateTime(timezone=True))
    day_used = sa.Column(sa.Integer, nullable=False, default=0)
    remote_remaining = sa.Column(sa.Integer)
    auth_paused = sa.Column(sa.Boolean, nullable=False, default=False)
    consent_revision = sa.Column(sa.Integer, nullable=False, default=1)
    diagnostic_checked_at = sa.Column(sa.DateTime(timezone=True))
    diagnostic_connection = sa.Column(sa.String(16), nullable=False, default="not_tested")
    diagnostic_capability = sa.Column(sa.String(16), nullable=False, default="not_tested")
    diagnostic_detail = sa.Column(sa.Unicode(300))


class MetadataPreview(Base):
    __tablename__ = "gallery_metadata_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    requester_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    media_ids = sa.Column(sa.JSON, nullable=False)
    providers = sa.Column(sa.JSON, nullable=False)
    provider_versions = sa.Column(sa.JSON, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)


class MetadataJob(Base):
    __tablename__ = "gallery_metadata_job"
    id = sa.Column(sa.String(32), primary_key=True)
    requester_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    media_ids = sa.Column(sa.JSON, nullable=False)
    providers = sa.Column(sa.JSON, nullable=False)
    provider_versions = sa.Column(sa.JSON, nullable=False)
    status = sa.Column(sa.String(12), nullable=False, default="queued")
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    policy_owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"))
    policy_version = sa.Column(sa.Integer)
    backfill_id = sa.Column(sa.String(32))


class MetadataJobItem(Base):
    __tablename__ = "gallery_metadata_job_item"
    id = sa.Column(sa.Integer, primary_key=True)
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_metadata_job.id", ondelete="CASCADE"), nullable=False)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id"), nullable=False)
    provider = sa.Column(sa.String(16), nullable=False)
    status = sa.Column(sa.String(12), nullable=False, default="queued")
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    next_at = sa.Column(sa.DateTime(timezone=True))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    claim = sa.Column(sa.String(32))
    error = sa.Column(sa.Unicode(300))
    result_count = sa.Column(sa.Integer, nullable=False, default=0)
    __table_args__ = (sa.Index("ix_gallery_metadata_pending", "status", "next_at", "id"),
                      sa.Index("ix_gallery_metadata_job_items", "job_id", "id"))


class MetadataCandidate(Base):
    __tablename__ = "gallery_metadata_candidate"
    id = sa.Column(sa.String(32), primary_key=True)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), nullable=False)
    provider = sa.Column(sa.String(16), nullable=False)
    matched_by = sa.Column(sa.String(16), nullable=False)
    score = sa.Column(sa.Float)
    values = sa.Column(sa.JSON, nullable=False)
    provenance = sa.Column(sa.JSON, nullable=False)
    status = sa.Column(sa.String(12), nullable=False, default="pending")
    automation_policy_version = sa.Column(sa.Integer)
    fingerprint = sa.Column(sa.String(64))
    retrieved_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_metadata_candidates", "media_id", "retrieved_at"),)


class MetadataCache(Base):
    __tablename__ = "gallery_metadata_cache"
    key = sa.Column(sa.String(160), primary_key=True)
    provider = sa.Column(sa.String(16), nullable=False)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    payload = sa.Column(sa.JSON, nullable=False)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class MetadataAutomationPolicy(Base):
    __tablename__ = "gallery_metadata_automation_policy"
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    enabled = sa.Column(sa.Boolean, nullable=False, default=False)
    paused = sa.Column(sa.Boolean, nullable=False, default=False)
    active_version = sa.Column(sa.Integer, nullable=False, default=0)
    draft = sa.Column(sa.JSON, nullable=False, default=dict)
    active = sa.Column(sa.JSON)
    active_provider_revisions = sa.Column(sa.JSON, nullable=False, default=dict)
    activated_at = sa.Column(sa.DateTime(timezone=True))


class MetadataAutomationPreview(Base):
    __tablename__ = "gallery_metadata_automation_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    kind = sa.Column(sa.String(12), nullable=False)
    policy_version = sa.Column(sa.Integer, nullable=False)
    provider_revisions = sa.Column(sa.JSON, nullable=False)
    snapshot_max_id = sa.Column(sa.Integer)
    snapshot_at = sa.Column(sa.DateTime(timezone=True))
    matched_count = sa.Column(sa.Integer)
    ready_count = sa.Column(sa.Integer)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class MetadataBackfill(Base):
    __tablename__ = "gallery_metadata_backfill"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    policy_version = sa.Column(sa.Integer, nullable=False)
    status = sa.Column(sa.String(12), nullable=False, default="running")
    cursor = sa.Column(sa.Integer, nullable=False, default=0)
    snapshot_max_id = sa.Column(sa.Integer, nullable=False)
    snapshot_at = sa.Column(sa.DateTime(timezone=True), nullable=False)
    total = sa.Column(sa.Integer, nullable=False)
    queued = sa.Column(sa.Integer, nullable=False, default=0)
    dispatch_done = sa.Column(sa.Boolean, nullable=False, default=False)
    next_at = sa.Column(sa.DateTime(timezone=True))
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_metadata_backfill_active", "status", "owner_id"),)


class MetadataRejection(Base):
    __tablename__ = "gallery_metadata_rejection"
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), primary_key=True)
    provider = sa.Column(sa.String(16), primary_key=True)
    fingerprint = sa.Column(sa.String(64), primary_key=True)
    rejected_by = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)


class MetadataAutomationRun(Base):
    __tablename__ = "gallery_metadata_automation_run"
    id = sa.Column(sa.Integer, primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), nullable=False)
    policy_version = sa.Column(sa.Integer, nullable=False)
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_metadata_job.id", ondelete="CASCADE"), nullable=False)
    backfill_id = sa.Column(sa.String(32))
    __table_args__ = (sa.UniqueConstraint("owner_id", "media_id", "policy_version",
                                          name="uq_gallery_metadata_automation_run"),)


class MetadataAppliedChange(Base):
    __tablename__ = "gallery_metadata_applied_change"
    id = sa.Column(sa.Integer, primary_key=True)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), nullable=False)
    provider = sa.Column(sa.String(16), nullable=False)
    automatic = sa.Column(sa.Boolean, nullable=False)
    policy_version = sa.Column(sa.Integer)
    fields = sa.Column(sa.JSON, nullable=False)
    tag_ids = sa.Column(sa.JSON, nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)


class LocalTagPolicy(Base):
    __tablename__ = "gallery_local_tag_policy"
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    enabled = sa.Column(sa.Boolean, nullable=False, default=False)
    paused = sa.Column(sa.Boolean, nullable=False, default=False)
    active_version = sa.Column(sa.Integer, nullable=False, default=0)
    draft = sa.Column(sa.JSON, nullable=False)
    active = sa.Column(sa.JSON)
    activated_at = sa.Column(sa.DateTime(timezone=True))


class LocalTagPreview(Base):
    __tablename__ = "gallery_local_tag_preview"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    kind = sa.Column(sa.String(12), nullable=False)
    policy_version = sa.Column(sa.Integer, nullable=False)
    model_revision = sa.Column(sa.String(40), nullable=False)
    snapshot_max_id = sa.Column(sa.Integer)
    snapshot_at = sa.Column(sa.DateTime(timezone=True))
    ready_count = sa.Column(sa.Integer)
    expires_at = sa.Column(sa.DateTime(timezone=True), nullable=False)


class LocalTagBackfill(Base):
    __tablename__ = "gallery_local_tag_backfill"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    policy_version = sa.Column(sa.Integer, nullable=False)
    status = sa.Column(sa.String(12), nullable=False, default="running")
    cursor = sa.Column(sa.Integer, nullable=False, default=0)
    snapshot_max_id = sa.Column(sa.Integer, nullable=False)
    snapshot_at = sa.Column(sa.DateTime(timezone=True), nullable=False)
    total = sa.Column(sa.Integer, nullable=False)
    queued = sa.Column(sa.Integer, nullable=False, default=0)
    dispatch_done = sa.Column(sa.Boolean, nullable=False, default=False)
    next_at = sa.Column(sa.DateTime(timezone=True))
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.Index("ix_gallery_local_tag_backfill_owner", "owner_id", "status"),)


class LocalTagJob(Base):
    __tablename__ = "gallery_local_tag_job"
    id = sa.Column(sa.String(32), primary_key=True)
    owner_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), nullable=False)
    policy_version = sa.Column(sa.Integer, nullable=False)
    model_revision = sa.Column(sa.String(40), nullable=False)
    backfill_id = sa.Column(sa.String(32))
    status = sa.Column(sa.String(12), nullable=False, default="queued")
    next_at = sa.Column(sa.DateTime(timezone=True))
    lease_until = sa.Column(sa.DateTime(timezone=True))
    claim = sa.Column(sa.String(32))
    attempts = sa.Column(sa.Integer, nullable=False, default=0)
    error = sa.Column(sa.Unicode(300))
    candidate_count = sa.Column(sa.Integer, nullable=False, default=0)
    duration_ms = sa.Column(sa.Integer)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    updated_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.UniqueConstraint("owner_id", "media_id", "policy_version", "model_revision",
                                          name="uq_gallery_local_tag_run"),
                      sa.Index("ix_gallery_local_tag_queue", "status", "next_at", "id"),
                      sa.Index("ix_gallery_local_tag_owner", "owner_id", "created_at"))


class LocalTagCandidate(Base):
    __tablename__ = "gallery_local_tag_candidate"
    id = sa.Column(sa.Integer, primary_key=True)
    job_id = sa.Column(sa.String(32), sa.ForeignKey("gallery_local_tag_job.id", ondelete="CASCADE"), nullable=False)
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), nullable=False)
    name = sa.Column(sa.Unicode(128), nullable=False)
    category = sa.Column(sa.String(10), nullable=False)
    score = sa.Column(sa.Float, nullable=False)
    model_revision = sa.Column(sa.String(40), nullable=False)
    status = sa.Column(sa.String(10), nullable=False, default="pending")
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
    __table_args__ = (sa.UniqueConstraint("job_id", "category", "name", name="uq_gallery_local_tag_candidate"),
                      sa.Index("ix_gallery_local_tag_media", "media_id", "status"))


class LocalTagRejection(Base):
    __tablename__ = "gallery_local_tag_rejection"
    media_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_media.post_id", ondelete="CASCADE"), primary_key=True)
    model_revision = sa.Column(sa.String(40), primary_key=True)
    category = sa.Column(sa.String(10), primary_key=True)
    name = sa.Column(sa.Unicode(128), primary_key=True)
    rejected_by = sa.Column(sa.Integer, sa.ForeignKey("user.id"), nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, default=now)
