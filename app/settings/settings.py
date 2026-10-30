"""Validated public and administrator settings."""
from flask import abort

from database.models import SiteSettings

MAX_BYTES = 2**53 - 1  # Exact integers in the browser contract.
MAX_UPLOAD_BYTES = 100 * 1024**2


def byte_value(value, nullable=True):
    if value is None and nullable:
        return None
    if type(value) is not int or not 0 <= value <= MAX_BYTES:
        abort(400, description="容量须为非负整数 bytes；0 表示禁止上传，留空表示不限容量。")
    return value


def get(session):
    return session.get(SiteSettings, 1)


def serialize(item, public=False):
    result = {"name": item.name, "description": item.description,
              "registrationMode": item.registration_mode, "maxUploadBytes": item.max_upload_bytes}
    if not public:
        result["defaultQuotaBytes"] = item.default_quota_bytes
    return result


def save(session, data):
    fields = {"name", "description", "registrationMode", "defaultQuotaBytes", "maxUploadBytes"}
    if set(data) != fields:
        abort(400, description="请提供完整的站点设置。")
    name, description = data["name"], data["description"]
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        abort(400, description="站点名称须为 1–120 个字。")
    if not isinstance(description, str) or len(description) > 2000:
        abort(400, description="站点简介最多 2,000 个字。")
    mode = data["registrationMode"]
    if mode not in ("closed", "invite", "open"):
        abort(400, description="注册模式无效。")
    quota = byte_value(data["defaultQuotaBytes"])
    maximum = byte_value(data["maxUploadBytes"], nullable=False)
    if not 1 <= maximum <= MAX_UPLOAD_BYTES:
        abort(400, description="单文件上限须为 1–104857600 bytes（100 MiB）。")
    item = session.get(SiteSettings, 1, with_for_update=True)
    item.name, item.description, item.registration_mode = name.strip(), description, mode
    item.default_quota_bytes, item.max_upload_bytes = quota, maximum
    return serialize(item)
