import sqlalchemy as sa
from szurubooru.model.base import Base
from sqlalchemy.orm import deferred
from database.core import now


class SiteSettings(Base):
    __tablename__ = "gallery_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    name = sa.Column(sa.Unicode(120), nullable=False, default="Planisphere")
    description = sa.Column(sa.Unicode(2000), nullable=False, default="")
    registration_mode = sa.Column(sa.String(10), nullable=False, default="invite")
    default_quota_bytes = sa.Column(sa.BigInteger, default=10 * 1024**3)
    max_upload_bytes = sa.Column(sa.BigInteger, nullable=False, default=100 * 1024**2)
    __table_args__ = (
        sa.CheckConstraint("id = 1"),
        sa.CheckConstraint("registration_mode IN ('closed','invite','open')"),
        sa.CheckConstraint("default_quota_bytes >= 0"),
        sa.CheckConstraint("max_upload_bytes > 0"),
    )


class SiteContentSettings(Base):
    __tablename__ = "gallery_site_content_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    keywords = sa.Column(sa.Unicode(250), nullable=False, default="")
    filing_number = sa.Column(sa.Unicode(100), nullable=False, default="")
    footer_link_label = sa.Column(sa.Unicode(120), nullable=False, default="")
    footer_link_url = sa.Column(sa.Unicode(2048), nullable=False, default="")
    announcement_enabled = sa.Column(sa.Boolean, nullable=False, default=False)
    announcement_markdown = sa.Column(sa.UnicodeText, nullable=False, default="")
    __table_args__ = (sa.CheckConstraint("id = 1"),)


class SiteAppearance(Base):
    """One public homepage background, independent of private album media."""
    __tablename__ = "gallery_appearance"
    id = sa.Column(sa.Integer, primary_key=True)
    color = sa.Column(sa.String(7), nullable=False, default="#f5f4ef")
    image_digest = sa.Column(sa.String(64))
    image_data = deferred(sa.Column(sa.LargeBinary))
    __table_args__ = (sa.CheckConstraint("id = 1"),)


class HomepageSettings(Base):
    __tablename__ = "gallery_homepage_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    headline = sa.Column(sa.Unicode(160), nullable=False, default="收藏所愛。\n讓靈感，\n層層展開。")
    primary_label = sa.Column(sa.Unicode(60), nullable=False, default="上傳圖片")
    primary_action = sa.Column(sa.String(10), nullable=False, default="upload")
    secondary_label = sa.Column(sa.Unicode(60), nullable=False, default="探索公開圖片")
    secondary_action = sa.Column(sa.String(10), nullable=False, default="explore")
    source_album_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_album.id"))
    include_descendants = sa.Column(sa.Boolean, nullable=False, default=True)
    photo_count = sa.Column(sa.Integer, nullable=False, default=18)
    speed_pixels_per_second = sa.Column(sa.Integer, nullable=False, default=32)
    autoplay = sa.Column(sa.Boolean, nullable=False, default=True)
    __table_args__ = (sa.CheckConstraint("id = 1"), sa.CheckConstraint("photo_count BETWEEN 6 AND 48"),
                      sa.CheckConstraint("speed_pixels_per_second BETWEEN 10 AND 200"))


class ProxySettings(Base):
    __tablename__ = "gallery_proxy_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    external_base_url = sa.Column(sa.Unicode(2048))
    allowed_hosts = sa.Column(sa.JSON, nullable=False, default=lambda: ["localhost", "127.0.0.1"])
    trusted_proxy_cidrs = sa.Column(sa.JSON, nullable=False, default=list)
    forwarded_for = sa.Column(sa.String(8), nullable=False, default="one")
    forwarded_proto = sa.Column(sa.String(8), nullable=False, default="one")
    forwarded_host = sa.Column(sa.String(8), nullable=False, default="ignore")
    require_https = sa.Column(sa.Boolean, nullable=False, default=False)
    secure_cookie = sa.Column(sa.Boolean, nullable=False, default=False)
    __table_args__ = (sa.CheckConstraint("id = 1"),)


class UploadSettings(Base):
    __tablename__ = "gallery_upload_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    enabled = sa.Column(sa.Boolean, nullable=False, default=True)
    allowed_formats = sa.Column(sa.JSON, nullable=False, default=lambda: ["JPEG", "PNG", "WEBP", "GIF"])
    max_pixels = sa.Column(sa.Integer, nullable=False, default=40_000_000)
    thumbnail_edge = sa.Column(sa.Integer, nullable=False, default=480)
    preview_edge = sa.Column(sa.Integer, nullable=False, default=1600)
    webp_quality = sa.Column(sa.Integer, nullable=False, default=84)
    default_visibility = sa.Column(sa.String(7), nullable=False, default="private")
    list_page_size = sa.Column(sa.Integer, nullable=False, default=48)
    max_batch_files = sa.Column(sa.Integer, nullable=False, default=10, server_default="10")
    max_batch_bytes = sa.Column(sa.BigInteger, nullable=False, default=200 * 1024 * 1024,
                                server_default=str(200 * 1024 * 1024))
    __table_args__ = (sa.CheckConstraint("id = 1"),
                      sa.CheckConstraint("max_pixels BETWEEN 1 AND 40000000"),
                      sa.CheckConstraint("thumbnail_edge BETWEEN 128 AND 960"),
                      sa.CheckConstraint("preview_edge BETWEEN 480 AND 3840"),
                      sa.CheckConstraint("webp_quality BETWEEN 50 AND 95"),
                      sa.CheckConstraint("default_visibility IN ('private','public')"),
                      sa.CheckConstraint("list_page_size BETWEEN 12 AND 100"),
                      sa.CheckConstraint("max_batch_files BETWEEN 1 AND 20"),
                      sa.CheckConstraint("max_batch_bytes BETWEEN 1048576 AND 209715200"))


class SiteBranding(Base):
    __tablename__ = "gallery_branding"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    locale = sa.Column(sa.String(24), nullable=False, default="zh-TW")
    time_zone = sa.Column(sa.String(64), nullable=False, default="Asia/Taipei")
    overlay_opacity = sa.Column(sa.Integer, nullable=False, default=0)
    logo_digest = sa.Column(sa.String(64))
    logo_data = deferred(sa.Column(sa.LargeBinary))
    favicon_digest = sa.Column(sa.String(64))
    favicon_data = deferred(sa.Column(sa.LargeBinary))
    __table_args__ = (sa.CheckConstraint("id = 1"),
                      sa.CheckConstraint("overlay_opacity BETWEEN 0 AND 100"))


class EmailSettings(Base):
    __tablename__ = "gallery_email_settings"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    enabled = sa.Column(sa.Boolean, nullable=False, default=False)
    host = sa.Column(sa.String(255))
    port = sa.Column(sa.Integer, nullable=False, default=587)
    security = sa.Column(sa.String(8), nullable=False, default="starttls")
    username = sa.Column(sa.Unicode(255))
    password_cipher = deferred(sa.Column(sa.LargeBinary))
    from_name = sa.Column(sa.Unicode(120), nullable=False, default="Planisphere")
    from_email = sa.Column(sa.String(254))
    contact_email = sa.Column(sa.String(254))
    timeout_seconds = sa.Column(sa.Integer, nullable=False, default=10)
    __table_args__ = (sa.CheckConstraint("id = 1"),
                      sa.CheckConstraint("port BETWEEN 1 AND 65535"),
                      sa.CheckConstraint("security IN ('none','starttls','ssl')"),
                      sa.CheckConstraint("timeout_seconds BETWEEN 2 AND 30"))


class StorageLocation(Base):
    __tablename__ = "gallery_storage_location"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    name = sa.Column(sa.Unicode(120), nullable=False, unique=True)
    description = sa.Column(sa.Unicode(500), nullable=False, default="")
    kind = sa.Column(sa.String(5), nullable=False)
    enabled = sa.Column(sa.Boolean, nullable=False, default=True)
    capacity_bytes = sa.Column(sa.BigInteger)
    endpoint_url = sa.Column(sa.Unicode(2048))
    region = sa.Column(sa.String(64))
    bucket = sa.Column(sa.String(63))
    prefix = sa.Column(sa.String(255), nullable=False, default="")
    access_key = sa.Column(sa.String(255))
    secret_cipher = deferred(sa.Column(sa.LargeBinary))
    last_tested_at = sa.Column(sa.DateTime(timezone=True))
    __table_args__ = (sa.CheckConstraint("kind IN ('local','s3')"),
                      sa.CheckConstraint("capacity_bytes >= 0"))


class StoragePolicy(Base):
    __tablename__ = "gallery_storage_policy"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    default_location_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"), nullable=False, default=1)
    __table_args__ = (sa.CheckConstraint("id = 1"),)


class UploadGroup(Base):
    __tablename__ = "gallery_upload_group"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    name = sa.Column(sa.Unicode(120), nullable=False, unique=True)
    quota_mode = sa.Column(sa.String(9), nullable=False, default="inherit")
    quota_bytes = sa.Column(sa.BigInteger)
    max_upload_bytes = sa.Column(sa.BigInteger)
    max_concurrent_uploads = sa.Column(sa.Integer)
    upload_rate_limits = sa.Column(sa.JSON, nullable=False, default=lambda: {
        "minute": None, "hour": None, "day": None, "week": None, "month": None})
    allowed_formats = sa.Column(sa.JSON, nullable=False, default=lambda: ["JPEG", "PNG", "WEBP", "GIF"])
    default_location_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"))
    __table_args__ = (sa.CheckConstraint("quota_mode IN ('inherit','fixed','unlimited')"),
                      sa.CheckConstraint("quota_bytes >= 0"),
                      sa.CheckConstraint("max_upload_bytes > 0"),
                      sa.CheckConstraint("max_concurrent_uploads BETWEEN 1 AND 100"))


class GroupLocation(Base):
    __tablename__ = "gallery_group_location"
    group_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_upload_group.id", ondelete="CASCADE"), primary_key=True)
    location_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_storage_location.id"), primary_key=True)


class GroupPolicy(Base):
    __tablename__ = "gallery_group_policy"
    id = sa.Column(sa.Integer, primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    default_group_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_upload_group.id"), nullable=False, default=1)
    guest_group_id = sa.Column(sa.Integer, sa.ForeignKey("gallery_upload_group.id"), nullable=False, default=2)
    __table_args__ = (sa.CheckConstraint("id = 1"),)


class UserUploadPreferences(Base):
    __tablename__ = "gallery_user_upload_preferences"
    user_id = sa.Column(sa.Integer, sa.ForeignKey("user.id"), primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    default_album_id = sa.Column(sa.Integer)
    default_location_id = sa.Column(sa.Integer)
    default_visibility = sa.Column(sa.String(7))
    paste_mode = sa.Column(sa.String(6), nullable=False, default="wait")
    clear_preview_after_upload = sa.Column(sa.Boolean, nullable=False, default=False)
    __table_args__ = (sa.CheckConstraint("default_visibility IN ('private','public')"),
                      sa.CheckConstraint("paste_mode IN ('wait','direct')"))


class UserInterfacePreferences(Base):
    __tablename__ = "gallery_user_interface_preferences"
    user_id = sa.Column(sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    version = sa.Column(sa.Integer, nullable=False, default=1)
    locale = sa.Column(sa.String(5), nullable=False, default="zh-CN")
    theme = sa.Column(sa.String(5), nullable=False, default="light")
    __table_args__ = (sa.CheckConstraint("locale IN ('zh-CN','zh-TW','en')"),
                      sa.CheckConstraint("theme IN ('light','dark')"),)
