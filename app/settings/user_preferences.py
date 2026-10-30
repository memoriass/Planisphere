"""Personal upload defaults; stale selections are reported without changing saved values."""
import sqlalchemy as sa
from flask import abort

import app.settings.groups as groups
import app.settings.settings as settings
import app.storage.storage as storage
import app.settings.upload_settings as upload_settings
from database.models import Account, Album, GroupLocation, StorageLocation, UploadGroup, UserUploadPreferences

FIELDS = {"defaultAlbumId", "defaultStorageLocationId", "defaultVisibility",
          "pasteMode", "clearPreviewAfterUpload"}


def values(item):
    return {"defaultAlbumId": item.default_album_id if item else None,
            "defaultStorageLocationId": item.default_location_id if item else None,
            "defaultVisibility": item.default_visibility if item else None,
            "pasteMode": item.paste_mode if item else "wait",
            "clearPreviewAfterUpload": item.clear_preview_after_upload if item else False}


def valid_album(session, user_id, album_id):
    album = session.get(Album, album_id) if album_id else None
    return bool(album and album.owner_id == user_id)


def valid_location(session, account, location_id):
    location = session.get(StorageLocation, location_id) if location_id else None
    if not location or not location.enabled or (location.kind == "s3" and not location.last_tested_at):
        return False
    allowed = list(session.scalars(sa.select(GroupLocation.location_id).where(
        GroupLocation.group_id == account.group_id)))
    return not allowed or location_id in allowed


def serialize(session, user_id):
    item = session.get(UserUploadPreferences, user_id)
    stored = values(item)
    account = session.get(Account, user_id)
    album_id = stored["defaultAlbumId"]
    invalid = []
    if album_id is not None and not valid_album(session, user_id, album_id):
        invalid.append("defaultAlbumId")
        album_id = None
    selected = stored["defaultStorageLocationId"]
    if selected is not None and not valid_location(session, account, selected):
        invalid.append("defaultStorageLocationId")
    location = storage.choose_upload(session, account)
    allowed = set(session.scalars(sa.select(GroupLocation.location_id).where(
        GroupLocation.group_id == account.group_id)))
    available = list(session.scalars(sa.select(StorageLocation).where(StorageLocation.enabled.is_(True))
                                     .order_by(StorageLocation.id)))
    available = [{"id": candidate.id, "name": candidate.name, "kind": candidate.kind}
                 for candidate in available if (not allowed or candidate.id in allowed) and
                 (candidate.kind == "local" or candidate.last_tested_at)]
    group = session.get(UploadGroup, account.group_id)
    maximum, formats = groups.upload_limits(session, account, settings.get(session), upload_settings.get(session))
    return {"version": item.version if item else 0, "values": stored,
            "effective": {"defaultAlbumId": album_id,
                          "defaultStorageLocationId": location.id,
                          "defaultVisibility": stored["defaultVisibility"] or
                                               upload_settings.get(session).default_visibility},
            "invalidFields": invalid,
            "availableStorageLocations": available,
            "effectiveUploadLimits": {"groupId": group.id, "groupName": group.name,
                                      "maxUploadBytes": maximum, "allowedFormats": sorted(formats),
                                      "quotaBytes": groups.effective_quota(session, account),
                                      "usedBytes": account.used_bytes,
                                      "maxConcurrentUploads": group.max_concurrent_uploads,
                                      "uploadRateLimits": group.upload_rate_limits},
            "fieldState": {field: {"source": "database", "effective": "immediate"}
                           for field in FIELDS}}


def save(session, user_id, data):
    if set(data) != {"version", "values"} or type(data["version"]) is not int:
        abort(400, description="请提供个人上传偏好的版本和完整设置。")
    supplied = data["values"]
    if not isinstance(supplied, dict) or set(supplied) != FIELDS:
        abort(400, description="请提供完整的个人上传偏好。")
    album_id, location_id = supplied["defaultAlbumId"], supplied["defaultStorageLocationId"]
    if album_id is not None and (type(album_id) is not int or not valid_album(session, user_id, album_id)):
        abort(400, description="默认相册须属于当前账号。")
    account = session.get(Account, user_id)
    if location_id is not None and type(location_id) is int:
        session.get(StorageLocation, location_id, with_for_update={"read": True}, populate_existing=True)
    if location_id is not None and (type(location_id) is not int or
                                    not valid_location(session, account, location_id)):
        abort(400, description="默认存储位置须在当前角色组允许范围内且已启用；S3 位置还须通过连接测试。")
    if supplied["defaultVisibility"] not in (None, "private", "public"):
        abort(400, description="默认可见性无效，请选择公开、私密或沿用站点设置。")
    if supplied["pasteMode"] not in ("wait", "direct") or type(supplied["clearPreviewAfterUpload"]) is not bool:
        abort(400, description="粘贴后上传或成功后清理预览的设置无效。")
    item = session.get(UserUploadPreferences, user_id, with_for_update=True, populate_existing=True)
    if item is None:
        if data["version"] != 0:
            abort(409, description="个人上传偏好已被修改，请重新加载后再保存。")
        item = UserUploadPreferences(user_id=user_id)
        session.add(item)
    elif item.version != data["version"]:
        abort(409, description="个人上传偏好已被修改，请重新加载后再保存。")
    else:
        item.version += 1
    item.default_album_id, item.default_location_id = album_id, location_id
    item.default_visibility, item.paste_mode = supplied["defaultVisibility"], supplied["pasteMode"]
    item.clear_preview_after_upload = supplied["clearPreviewAfterUpload"]
    session.flush()
    return serialize(session, user_id)
