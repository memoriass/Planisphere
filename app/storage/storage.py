"""Private local/S3 media locations; every read still passes Gallery album ACL."""
from hashlib import sha256
import re
import secrets
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from flask import abort
from nacl.exceptions import CryptoError
from nacl.secret import SecretBox
import sqlalchemy as sa

from szurubooru import config
from szurubooru.model import Post
from database.models import Account, GroupLocation, Media, StorageLocation, StoragePolicy, UploadGroup, UserUploadPreferences, now

BUCKET = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
PREFIX = re.compile(r"^[A-Za-z0-9/_-]{0,255}$")


def box():
    return SecretBox(sha256((config.config["secret"] + ":gallery-storage").encode()).digest())


def get_policy(session):
    return session.get(StoragePolicy, 1)


def usage_by_location(session):
    rows = session.execute(sa.select(Media.storage_location_id, sa.func.count(Media.post_id),
                                     sa.func.coalesce(sa.func.sum(Post.file_size), 0))
                           .join(Post, Post.post_id == Media.post_id)
                           .group_by(Media.storage_location_id)).all()
    return {location_id: (count, int(size)) for location_id, count, size in rows}


def location_values(item, usage=(0, 0)):
    return {"id": item.id, "version": item.version, "name": item.name, "kind": item.kind,
            "description": item.description, "capacityBytes": item.capacity_bytes,
            "mediaCount": usage[0], "usedBytes": usage[1],
            "enabled": item.enabled, "endpointUrl": item.endpoint_url, "region": item.region,
            "bucket": item.bucket, "prefix": item.prefix, "accessKey": item.access_key,
            "hasSecret": item.secret_cipher is not None,
            "lastTestedAt": item.last_tested_at.isoformat() if item.last_tested_at else None}


def list_locations(session):
    policy = get_policy(session)
    rows = list(session.scalars(sa.select(StorageLocation).order_by(StorageLocation.id)))
    usage = usage_by_location(session)
    return {"version": policy.version, "defaultLocationId": policy.default_location_id,
            "fieldState": {"defaultLocationId": {"source": "database", "effective": "new_uploads"}},
            "locations": [location_values(item, usage.get(item.id, (0, 0))) for item in rows]}


def validate_s3(data, *, secret_required=True):
    name, endpoint = data["name"], data["endpointUrl"]
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        abort(400, description="存储位置名称须为 1–120 个字。")
    if not isinstance(endpoint, str) or len(endpoint) > 2048 or any(ord(char) < 32 for char in endpoint):
        abort(400, description="S3 终端地址无效。")
    try:
        parsed = urlsplit(endpoint)
        port = parsed.port
    except ValueError:
        abort(400, description="S3 终端地址无效。")
    if (parsed.scheme not in ("http", "https") or not parsed.hostname or
            parsed.username or parsed.password or parsed.path not in ("", "/") or
            parsed.query or parsed.fragment or (port is not None and port < 1)):
        abort(400, description="S3 终端地址须为不带路径的 http(s) 网址。")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        abort(400, description="非本机 S3 终端地址必须使用 HTTPS。")
    if not isinstance(data["region"], str) or not 1 <= len(data["region"]) <= 64 or any(
            ord(char) < 33 for char in data["region"]):
        abort(400, description="S3 区域无效。")
    if not isinstance(data["bucket"], str) or not BUCKET.fullmatch(data["bucket"]):
        abort(400, description="S3 存储桶名称无效。")
    prefix = data["prefix"]
    if not isinstance(prefix, str) or not PREFIX.fullmatch(prefix) or "//" in prefix or prefix.startswith("/"):
        abort(400, description="S3 对象前缀无效。")
    if not isinstance(data["accessKey"], str) or not 1 <= len(data["accessKey"]) <= 255:
        abort(400, description="S3 访问密钥 ID 无效。")
    secret = data.get("secretKey")
    if (secret_required or secret is not None) and (not isinstance(secret, str) or not 1 <= len(secret) <= 500):
        abort(400, description="S3 私有密钥无效。")
    return {"name": name.strip(), "endpoint_url": endpoint.rstrip("/"),
            "region": data["region"], "bucket": data["bucket"], "prefix": prefix.strip("/"),
            "access_key": data["accessKey"],
            **({"secret_cipher": bytes(box().encrypt(secret.encode()))} if secret is not None else {})}


def validate_capacity(value):
    if value is not None and (type(value) is not int or not 0 <= value <= 10**18):
        abort(400, description="原图容量上限须为非负整数 bytes；0 表示不再接收新图，留空表示不限制。")
    return value


def validate_description(value):
    if not isinstance(value, str) or len(value) > 500:
        abort(400, description="存储位置说明最多 500 个字。")
    return value.strip()


def create_location(session, data):
    fields = {"name", "endpointUrl", "region", "bucket", "prefix", "accessKey", "secretKey"}
    if set(data) - (fields | {"description", "capacityBytes"}) or not fields.issubset(data):
        abort(400, description="请提供完整的 S3 存储位置设置。")
    normalized = validate_s3(data)
    item = StorageLocation(kind="s3", description=validate_description(data.get("description", "")),
                           capacity_bytes=validate_capacity(data.get("capacityBytes")), **normalized)
    session.add(item)
    session.flush()
    return location_values(item)


def snapshot(item):
    if item.kind == "local":
        return {"kind": "local"}
    if item.secret_cipher is None:
        abort(503, description="S3 存储位置缺少访问凭证。")
    try:
        secret = box().decrypt(item.secret_cipher).decode()
    except (CryptoError, UnicodeError):
        abort(503, description="S3 存储位置的访问凭证无法使用。")
    return {"kind": "s3", "endpoint": item.endpoint_url, "region": item.region,
            "bucket": item.bucket, "prefix": item.prefix,
            "access": item.access_key, "secret": secret}


def client(location):
    if config.config.get('gallery_s3_offline') is True:
        abort(503, description='此隔离实例已禁用 S3 网络访问，请先核对恢复位置。')
    return boto3.client("s3", endpoint_url=location["endpoint"], region_name=location["region"],
                        aws_access_key_id=location["access"], aws_secret_access_key=location["secret"],
                        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                                      connect_timeout=5, read_timeout=30, retries={"max_attempts": 2}))


def key(location, category, identifier, name=None):
    from app.storage import keys
    path = keys.original_key(identifier) if category == "original" else keys.variant_key(identifier, name)
    return f"{location['prefix']}/{path}" if location.get("prefix") else path


def test_location(session, location_id):
    item = session.get(StorageLocation, location_id, with_for_update=True)
    if not item:
        abort(404, description="找不到存储位置。")
    if item.kind == "local":
        item.last_tested_at = now()
        return location_values(item, usage_by_location(session).get(item.id, (0, 0)))
    location = snapshot(item)
    probe = key(location, "original", secrets.token_hex(16))
    s3 = client(location)
    wrote = False
    try:
        s3.head_bucket(Bucket=location["bucket"])
        s3.put_object(Bucket=location["bucket"], Key=probe, Body=b"gallery-storage-probe")
        wrote = True
        body = s3.get_object(Bucket=location["bucket"], Key=probe)["Body"]
        try:
            if body.read() != b"gallery-storage-probe":
                abort(503, description="S3 连接测试读回的内容不一致。")
        finally:
            body.close()
    except (BotoCoreError, ClientError, OSError):
        abort(503, description="S3 连接或读写测试失败，请检查地址、存储桶和凭证。")
    finally:
        if wrote:
            try:
                s3.delete_object(Bucket=location["bucket"], Key=probe)
            except (BotoCoreError, ClientError, OSError):
                pass
    item.last_tested_at = now()
    session.flush()
    return location_values(item, usage_by_location(session).get(item.id, (0, 0)))


def location_impact(session, location_id):
    item = session.get(StorageLocation, location_id)
    if not item:
        abort(404, description="找不到存储位置。")
    count, used = usage_by_location(session).get(location_id, (0, 0))
    group_ids = list(session.scalars(sa.select(GroupLocation.group_id).where(
        GroupLocation.location_id == location_id).order_by(GroupLocation.group_id)))
    group_defaults = list(session.scalars(sa.select(UploadGroup.id).where(
        UploadGroup.default_location_id == location_id).order_by(UploadGroup.id)))
    overrides = session.scalar(sa.select(sa.func.count()).select_from(Account).where(
        Account.storage_location_id == location_id))
    preferences = session.scalar(sa.select(sa.func.count()).select_from(UserUploadPreferences).where(
        UserUploadPreferences.default_location_id == location_id))
    site_default = get_policy(session).default_location_id == location_id
    return {"id": location_id, "version": item.version, "mediaCount": count, "usedBytes": used,
            "groupIds": group_ids, "groupDefaultIds": group_defaults,
            "userOverrideCount": overrides, "userPreferenceCount": preferences,
            "isSiteDefault": site_default,
            "canDelete": location_id != 1 and not (
                count or group_ids or group_defaults or overrides or preferences or site_default)}


def update_location(session, location_id, data):
    if set(data) - {"version", "values", "secretAction", "secretKey"} or not {"version", "values"}.issubset(data):
        abort(400, description="请提供存储位置版本和完整设置。")
    item = session.get(StorageLocation, location_id, with_for_update=True, populate_existing=True)
    if not item:
        abort(404, description="找不到存储位置。")
    if type(data["version"]) is not int or data["version"] != item.version:
        abort(409, description="存储位置已被修改，请重新加载后再保存。")
    values = data["values"]
    basic = {"name", "description", "capacityBytes", "enabled"}
    s3 = {"endpointUrl", "region", "bucket", "prefix", "accessKey"}
    if not isinstance(values, dict) or set(values) != (basic | s3 if item.kind == "s3" else basic):
        abort(400, description="请提供完整的存储位置设置。")
    if type(values["enabled"]) is not bool:
        abort(400, description="启用状态须为布尔值。")
    name = values["name"]
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        abort(400, description="存储位置名称须为 1–120 个字。")
    item.name = name.strip()
    item.description = validate_description(values["description"])
    item.capacity_bytes = validate_capacity(values["capacityBytes"])
    impact = location_impact(session, location_id)
    if not values["enabled"] and item.enabled:
        if location_id == 1 or impact["isSiteDefault"] or impact["groupDefaultIds"]:
            abort(409, description="请先把站点和角色组默认位置切换到其他可用位置，再停用此位置。")
    if item.kind == "s3":
        action = data.get("secretAction", "keep")
        if action not in ("keep", "replace") or (action == "replace") != ("secretKey" in data):
            abort(400, description="无效的凭证更新方式。")
        config_data = {"name": item.name, **{field: values[field] for field in s3}}
        if action == "replace":
            config_data["secretKey"] = data["secretKey"]
        normalized = validate_s3(config_data, secret_required=False)
        identity = {"endpoint_url", "region", "bucket", "prefix", "access_key"}
        changed = action == "replace" or any(getattr(item, field) != normalized[field] for field in identity)
        if changed:
            if (impact["mediaCount"] or impact["isSiteDefault"] or impact["groupIds"] or
                    impact["userOverrideCount"] or impact["userPreferenceCount"]):
                abort(409, description="此位置已有图片或分配；请新建位置，不能修改已有图片的 S3 路径或凭证。")
            if values["enabled"]:
                abort(400, description="修改 S3 连接设置后须保持停用，重新通过连接测试后再启用。")
            for field, value in normalized.items():
                setattr(item, field, value)
            item.last_tested_at = None
        elif values["enabled"] and not item.last_tested_at:
            abort(400, description="启用 S3 位置前须先通过连接测试。")
    elif data.get("secretAction") is not None or "secretKey" in data:
        abort(400, description="本机位置没有 S3 凭证。")
    item.enabled = values["enabled"]
    item.version += 1
    session.flush()
    return location_values(item, usage_by_location(session).get(item.id, (0, 0)))


def delete_location(session, location_id, data):
    if set(data) != {"version", "confirm"} or data["confirm"] is not True:
        abort(400, description="删除存储位置前须明确确认。")
    item = session.get(StorageLocation, location_id, with_for_update=True, populate_existing=True)
    if not item:
        abort(404, description="找不到存储位置。")
    if type(data["version"]) is not int or data["version"] != item.version:
        abort(409, description="存储位置已被修改，请重新加载后再删除。")
    impact = location_impact(session, location_id)
    if not impact["canDelete"]:
        abort(409, description="此位置仍有图片或分配，请先查看影响范围并解除引用；已有图片不会自动搬移。")
    session.delete(item)
    session.flush()
    return {"deleted": True, "impact": impact}


def save_policy(session, data):
    if set(data) != {"version", "defaultLocationId"} or type(data["defaultLocationId"]) is not int:
        abort(400, description="请提供默认存储位置和当前版本。")
    policy = session.get(StoragePolicy, 1, with_for_update=True, populate_existing=True)
    if type(data["version"]) is not int or data["version"] != policy.version:
        abort(409, description="存储分配设置已被修改，请重新加载后再保存。")
    location = session.get(StorageLocation, data["defaultLocationId"],
                           with_for_update={"read": True}, populate_existing=True)
    if not location or not location.enabled or (location.kind == "s3" and not location.last_tested_at):
        abort(400, description="默认存储位置须已启用；S3 位置还须通过连接测试。")
    policy.default_location_id = location.id
    policy.version += 1
    session.flush()
    return list_locations(session)


def choose_upload(session, account):
    group = session.get(UploadGroup, account.group_id)
    if not group:
        abort(503, description="账号所属角色组不存在，请联系管理员。")
    allowed = list(session.scalars(sa.select(GroupLocation.location_id).where(
        GroupLocation.group_id == group.id).order_by(GroupLocation.location_id)))
    preference = session.get(UserUploadPreferences, account.user_id)
    candidates = [account.storage_location_id,
                  preference.default_location_id if preference else None,
                  group.default_location_id, get_policy(session).default_location_id,
                  *allowed]
    if not allowed:
        candidates.append(1)
    seen = set()
    for location_id in candidates:
        if location_id is None or location_id in seen or (allowed and location_id not in allowed):
            continue
        seen.add(location_id)
        item = session.get(StorageLocation, location_id)
        if item and item.enabled and (item.kind == "local" or item.last_tested_at):
            return item
    abort(503, description="当前角色组没有可用的存储位置，请联系管理员。")


def ensure_capacity(session, location, incoming_bytes):
    # Hold this row through object write and media commit so configuration edits cannot
    # redirect a newly committed image to another bucket or prefix.
    location = session.get(StorageLocation, location.id, with_for_update=True, populate_existing=True)
    if not location.enabled or (location.kind == "s3" and not location.last_tested_at):
        abort(409, description="存储位置在上传期间被修改，请重试。")
    if location.capacity_bytes is not None:
        used = usage_by_location(session).get(location.id, (0, 0))[1]
        if used + incoming_bytes > location.capacity_bytes:
            abort(409, description="此存储位置的原图容量已达上限，请更换位置或联系管理员。")
    return location


def media_location(session, item):
    location = session.get(StorageLocation, item.storage_location_id)
    if not location:
        abort(503, description="找不到图片所属的存储位置。")
    return snapshot(location)


def put_file(location, category, identifier, path, name=None, mime=None):
    if location["kind"] == "local":
        return
    try:
        client(location).upload_file(str(path), location["bucket"], key(location, category, identifier, name),
                                     ExtraArgs={"ContentType": mime or "image/webp"})
    except (BotoCoreError, ClientError, OSError):
        abort(503, description="S3 上传失败，请稍后重试。")


def delete_object(location, category, identifier, name=None):
    if location["kind"] == "local":
        return
    try:
        client(location).delete_object(Bucket=location["bucket"], Key=key(location, category, identifier, name))
    except (BotoCoreError, ClientError, OSError):
        pass  # Best-effort cleanup of an uncommitted object; never mask the original failure.


def get_object(location, category, identifier, name=None):
    try:
        return client(location).get_object(Bucket=location["bucket"],
                                           Key=key(location, category, identifier, name))
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
            abort(404, description="图片文件不存在。")
        abort(503, description="S3 读取失败，请稍后重试。")
    except (BotoCoreError, OSError):
        abort(503, description="S3 读取失败，请稍后重试。")
