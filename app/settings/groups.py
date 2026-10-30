"""Upload groups combine quota, upload limits and storage without changing album ACL."""
from datetime import timedelta

import sqlalchemy as sa
from flask import abort

import app.settings.settings as settings
from app.settings.upload_settings import FORMATS
from database.models import Album, GroupLocation, GroupPolicy, Media, StorageLocation, UploadGroup, now

WINDOWS = {"minute": timedelta(minutes=1), "hour": timedelta(hours=1),
           "day": timedelta(days=1), "week": timedelta(days=7), "month": timedelta(days=30)}
FIELDS = {"name", "quotaMode", "quotaBytes", "maxUploadBytes", "maxConcurrentUploads",
          "uploadRateLimits", "allowedFormats",
          "storageLocationIds", "defaultStorageLocationId"}


def get(session, group_id):
    return session.get(UploadGroup, group_id)


def allowed_locations(session, group_id):
    return list(session.scalars(sa.select(GroupLocation.location_id).where(
        GroupLocation.group_id == group_id).order_by(GroupLocation.location_id)))


def serialize(session, group):
    return {"id": group.id, "version": group.version, "values": {
        "name": group.name, "quotaMode": group.quota_mode, "quotaBytes": group.quota_bytes,
        "maxUploadBytes": group.max_upload_bytes,
        "maxConcurrentUploads": group.max_concurrent_uploads,
        "uploadRateLimits": group.upload_rate_limits,
        "allowedFormats": group.allowed_formats,
        "storageLocationIds": allowed_locations(session, group.id),
        "defaultStorageLocationId": group.default_location_id},
        "fieldState": {field: {"source": "database", "effective": "immediate"} for field in FIELDS}}


def list_groups(session):
    policy = session.get(GroupPolicy, 1)
    rows = list(session.scalars(sa.select(UploadGroup).order_by(UploadGroup.id)))
    return {"version": policy.version, "defaultGroupId": policy.default_group_id,
            "guestGroupId": policy.guest_group_id,
            "groups": [serialize(session, group) for group in rows]}


def validate(session, values, allow_inherit=False):
    if not isinstance(values, dict) or set(values) != FIELDS:
        abort(400, description="请提供完整的角色组设置。")
    name = values["name"]
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        abort(400, description="角色组名称须为 1–120 个字。")
    if values["quotaMode"] not in ("inherit", "fixed", "unlimited"):
        abort(400, description="无效的角色组容量模式。")
    quota = values["quotaBytes"]
    if values["quotaMode"] == "fixed":
        if type(quota) is not int or not 0 <= quota <= settings.MAX_BYTES:
            abort(400, description="固定容量须为非负整数 bytes；0 表示禁止上传。")
    elif quota is not None:
        abort(400, description="只有固定容量模式可填写容量；继承和不限容量模式请留空。")
    maximum = values["maxUploadBytes"]
    if maximum is not None and (type(maximum) is not int or not 1 <= maximum <= settings.MAX_UPLOAD_BYTES):
        abort(400, description="角色组单文件上限须为 1–104857600 bytes；留空表示沿用站点上限。")
    concurrent = values["maxConcurrentUploads"]
    if concurrent is not None and (type(concurrent) is not int or not 1 <= concurrent <= 100):
        abort(400, description="同时处理上限须为 1–100；留空表示不限制。")
    rates = values["uploadRateLimits"]
    if (not isinstance(rates, dict) or set(rates) != set(WINDOWS) or
            any(value is not None and (type(value) is not int or not 0 <= value <= 100000)
                for value in rates.values())):
        abort(400, description="请为五个滚动时间窗口分别填写 0–100000 或留空；0 表示禁止上传，留空表示不限制。")
    formats = values["allowedFormats"]
    if (not isinstance(formats, list) or not formats or len(formats) > len(FORMATS) or
            any(not isinstance(value, str) or value not in FORMATS for value in formats) or
            len(set(formats)) != len(formats)):
        abort(400, description="请至少选择一种允许上传的图片格式，且不要重复。")
    ids = values["storageLocationIds"]
    default = values["defaultStorageLocationId"]
    if (not isinstance(ids, list) or len(ids) > 50 or
            any(type(value) is not int or value <= 0 for value in ids) or
            len(set(ids)) != len(ids) or
            (not ids and (not allow_inherit or default is not None)) or
            (ids and (type(default) is not int or default not in ids))):
        abort(400, description="请选择允许的存储位置，并从中指定默认位置；清空列表仅用于继承站点策略。")
    locations = list(session.scalars(sa.select(StorageLocation).where(
        StorageLocation.id.in_(ids)).with_for_update(read=True)))
    if len(locations) != len(ids) or any(not location.enabled or
                                         (location.kind == "s3" and not location.last_tested_at)
                                         for location in locations):
        abort(400, description="角色组只能使用已启用的存储位置；S3 位置还须通过连接测试。")
    return name.strip()


def save(session, data, group_id=None):
    if group_id is None:
        values = data
    else:
        if set(data) != {"version", "values"}:
            abort(400, description="请提供角色组版本和完整设置。")
        values = data["values"]
    name = validate(session, values, allow_inherit=group_id is not None)
    duplicate = session.scalar(sa.select(UploadGroup.id).where(UploadGroup.name == name))
    if duplicate is not None and duplicate != group_id:
        abort(400, description="角色组名称已存在。")
    if group_id is None:
        group = UploadGroup()
        session.add(group)
    else:
        group = session.get(UploadGroup, group_id, with_for_update=True, populate_existing=True)
        if not group:
            abort(404, description="找不到角色组。")
        if type(data["version"]) is not int or group.version != data["version"]:
            abort(409, description="角色组已被修改，请重新加载后再保存。")
        group.version += 1
    group.name, group.quota_mode, group.quota_bytes = name, values["quotaMode"], values["quotaBytes"]
    group.max_upload_bytes, group.allowed_formats = values["maxUploadBytes"], list(values["allowedFormats"])
    group.max_concurrent_uploads, group.upload_rate_limits = values["maxConcurrentUploads"], dict(values["uploadRateLimits"])
    group.default_location_id = values["defaultStorageLocationId"]
    session.flush()
    session.execute(sa.delete(GroupLocation).where(GroupLocation.group_id == group.id))
    session.add_all(GroupLocation(group_id=group.id, location_id=location_id)
                    for location_id in values["storageLocationIds"])
    session.flush()
    return serialize(session, group)


def save_policy(session, data):
    if set(data) != {"version", "defaultGroupId", "guestGroupId"} or any(
            type(data[field]) is not int for field in ("version", "defaultGroupId", "guestGroupId")):
        abort(400, description="请提供新用户默认组、访客组和当前版本。")
    policy = session.get(GroupPolicy, 1, with_for_update=True, populate_existing=True)
    if data["version"] != policy.version:
        abort(409, description="角色组分配已被修改，请重新加载后再保存。")
    if data["defaultGroupId"] == data["guestGroupId"] or any(
            not session.get(UploadGroup, data[field]) for field in ("defaultGroupId", "guestGroupId")):
        abort(400, description="新用户默认组和访客组须为两个不同的有效角色组。")
    policy.default_group_id, policy.guest_group_id = data["defaultGroupId"], data["guestGroupId"]
    policy.version += 1
    session.flush()
    return list_groups(session)


def effective_quota(session, account):
    if not account.quota_inherit:
        return account.quota_bytes
    group = get(session, account.group_id)
    if group.quota_mode == "fixed":
        return group.quota_bytes
    if group.quota_mode == "unlimited":
        return None
    return settings.get(session).default_quota_bytes


def upload_limits(session, account, site, policy):
    group = get(session, account.group_id)
    maximum = min(site.max_upload_bytes, group.max_upload_bytes or site.max_upload_bytes)
    allowed = set(policy.allowed_formats) & set(group.allowed_formats)
    return maximum, allowed


def check_upload_throttle(session, account):
    """The account row lock in accept_upload serializes counts with new uploads."""
    group = get(session, account.group_id)
    active = group.max_concurrent_uploads
    rates = group.upload_rate_limits
    if active is None and not any(value is not None for value in rates.values()):
        return
    timestamp = now()
    query = sa.select(sa.func.count().filter(Media.status.in_(["pending", "processing"])))
    for window in WINDOWS.values():
        query = query.add_columns(sa.func.count().filter(Media.created_at >= timestamp - window))
    counts = session.execute(query.select_from(Media).join(Album, Album.id == Media.album_id)
                             .where(Album.owner_id == account.user_id)).one()
    if active is not None and counts[0] >= active:
        abort(429, description="当前账号正在处理的图片已达角色组并发上限，请稍后重试。")
    for index, name in enumerate(WINDOWS, 1):
        limit = rates[name]
        if limit is not None and counts[index] >= limit:
            label = {"minute": "1 分钟", "hour": "1 小时", "day": "24 小时",
                     "week": "7 天", "month": "30 天"}[name]
            abort(429, description=f"当前账号最近 {label} 的上传次数已达角色组上限，请稍后重试。")
