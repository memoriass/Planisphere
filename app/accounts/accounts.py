import secrets
import hashlib
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from flask import abort

from szurubooru.model import User
from szurubooru.func import auth
from nacl import pwhash
from nacl.exceptions import InvalidkeyError
from database.models import Account, Album, GroupLocation, GroupPolicy, Invitation, Media, StorageLocation, UploadGroup, now
import app.settings.groups as groups
import app.settings.settings as settings


def create_user(session, data, rank=User.RANK_REGULAR):
    name, password = data.get("name", ""), data.get("password", "")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 50:
        abort(400, description="账号名称须为 1–50 个字。")
    inherit_quota = "quotaBytes" not in data
    quota = settings.byte_value(data["quotaBytes"]) if not inherit_quota else None
    group_id = data.get("groupId", session.get(GroupPolicy, 1).default_group_id)
    if type(group_id) is not int or not session.get(UploadGroup, group_id):
        abort(400, description="角色组无效。")
    user = User(name=name.strip(), rank=rank, creation_time=datetime.now(timezone.utc).replace(tzinfo=None))
    set_password(user, password)
    session.add(user)
    session.flush()
    session.add(Account(user_id=user.user_id, quota_bytes=quota,
                        quota_inherit=inherit_quota, group_id=group_id))
    session.flush()
    return user


def login(session, data):
    name = data.get("name", "")
    if not isinstance(name, str):
        abort(400, description="账号无效。")
    user = session.scalar(sa.select(User).where(User.name == name.strip()))
    password = data.get("password", "")
    account = session.get(Account, user.user_id, with_for_update=True, populate_existing=True) if user else None
    if user:
        # Password resets take the same account lock. Re-read the hash after it.
        user = session.get(User, user.user_id, populate_existing=True)
    if not account or not account.enabled or not verify_password(user, password):
        abort(401, description="账号或密码不正确。")
    user.last_login_time = datetime.now(timezone.utc).replace(tzinfo=None)
    return user


def serialize(user):
    return {"id": user.user_id, "name": user.name, "admin": user.rank == User.RANK_ADMINISTRATOR} if user else None


def set_password(user, password):
    if not isinstance(password, str) or not 10 <= len(password) <= 200:
        abort(400, description="密码须为 10–200 个字符。")
    user.password_salt = secrets.token_hex(16)
    user.password_hash, user.password_revision = auth.get_password_hash(user.password_salt, password)


def verify_password(user, password):
    # The legacy helper commits while upgrading hashes, which would release our locks.
    if not isinstance(password, str) or len(password) > 200:
        return False
    try:
        from szurubooru import config
        return pwhash.verify(user.password_hash.encode("utf8"),
                             (config.config["secret"] + (user.password_salt or "") + password).encode("utf8"))
    except (InvalidkeyError, ValueError):
        return any(secrets.compare_digest(user.password_hash, digest) for digest in (
            auth.get_sha256_legacy_password_hash(user.password_salt or "", password)[0],
            auth.get_sha1_legacy_password_hash(user.password_salt or "", password)[0]))


def register(session, data):
    # Serialize against first-admin setup; public registration must not occupy the empty site.
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78124, 0)"))
    if not session.scalar(sa.select(User.user_id).limit(1)):
        abort(403, description="请先由本机安装授权创建首位管理员。")
    site = session.get(settings.SiteSettings, 1, with_for_update={"read": True})
    if site.registration_mode == "closed":
        abort(403, description="目前未开放注册。")
    invitation = None
    if site.registration_mode == "invite":
        code = data.get("inviteCode")
        if not isinstance(code, str) or not 1 <= len(code) <= 200:
            abort(400, description="请提供有效的邀请码。")
        invitation = session.get(Invitation, hashlib.sha256(code.encode()).hexdigest(), with_for_update=True)
        if (not invitation or invitation.use_count >= invitation.max_uses or
                (invitation.expires_at is not None and invitation.expires_at <= now())):
            abort(400, description="邀请码无效、已过期或使用次数已满。")
    # Public registration must never accept quota or role overrides.
    user = create_user(session, {"name": data.get("name"), "password": data.get("password")})
    if invitation:
        invitation.use_count += 1
        invitation.used_by, invitation.used_at = user.user_id, now()
    return user


def invite(session, user_id, data):
    if set(data) - {"expiresInHours", "maxUses"}:
        abort(400, description="邀请设置无效。")
    hours, maximum = data.get("expiresInHours"), data.get("maxUses", 1)
    if hours is not None and (type(hours) is not int or not 1 <= hours <= 8760):
        abort(400, description="邀请有效期须为 1–8760 小时；留空表示不限期。")
    if type(maximum) is not int or not 1 <= maximum <= 100:
        abort(400, description="邀请使用次数须为 1–100。")
    code = secrets.token_urlsafe(32)
    item = Invitation(digest=hashlib.sha256(code.encode()).hexdigest(), created_by=user_id,
                      expires_at=now() + timedelta(hours=hours) if hours else None,
                      max_uses=maximum)
    session.add(item)
    return {"code": code, "expiresAt": item.expires_at.isoformat() if item.expires_at else None,
            "maxUses": maximum}


def list_invitations(session, after, limit):
    query = sa.select(Invitation).order_by(Invitation.digest).limit(limit + 1)
    if after:
        query = query.where(Invitation.digest > after)
    rows = list(session.scalars(query))
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [{"id": item.digest, "createdAt": item.created_at.isoformat(),
                       "expiresAt": item.expires_at.isoformat() if item.expires_at else None,
                       "maxUses": item.max_uses, "useCount": item.use_count,
                       "lastUsedAt": item.used_at.isoformat() if item.used_at else None}
                      for item in rows], "next": rows[-1].digest if more else None}


def profile(session, user):
    account = session.get(Account, user.user_id)
    return {"user": serialize(user), "usedBytes": account.used_bytes,
            "quotaBytes": groups.effective_quota(session, account), "groupId": account.group_id,
            "photoCount": session.scalar(sa.select(sa.func.count()).select_from(Media)
                                         .join(Album, Album.id == Media.album_id).where(Album.owner_id == user.user_id)),
            "albumCount": session.scalar(sa.select(sa.func.count()).select_from(Album).where(Album.owner_id == user.user_id))}


def change_password(session, user_id, data):
    account = session.get(Account, user_id, with_for_update=True, populate_existing=True)
    user = session.get(User, user_id, populate_existing=True)
    if not verify_password(user, data.get("currentPassword")):
        abort(400, description="当前密码不正确。")
    set_password(user, data.get("newPassword"))
    account.session_version += 1
    return account.session_version


def admin_serialize(session, user, account):
    return {**serialize(user), "enabled": account.enabled,
            "usedBytes": account.used_bytes, "quotaBytes": groups.effective_quota(session, account),
            "quotaInherited": account.quota_inherit,
            "quotaOverrideBytes": None if account.quota_inherit else account.quota_bytes,
            "groupId": account.group_id, "storageLocationId": account.storage_location_id}


def list_users(session, after, limit):
    rows = session.execute(sa.select(User, Account).join(Account, Account.user_id == User.user_id)
                           .where(User.user_id > after).order_by(User.user_id).limit(limit + 1)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [admin_serialize(session, *row) for row in rows], "next": rows[-1][0].user_id if more else None}


def update_user(session, user_id, data):
    if not data or set(data) - {"enabled", "admin", "quotaBytes", "password", "storageLocationId", "groupId", "inheritQuota"}:
        abort(400, description="用户设置无效。")
    for field in ("enabled", "admin"):
        if field in data and type(data[field]) is not bool:
            abort(400, description="启用状态和管理员角色须为布尔值。")
    # A single management lock makes simultaneous last-admin changes serializable.
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78126, 0)"))
    account = session.get(Account, user_id, with_for_update=True, populate_existing=True)
    user = session.get(User, user_id, populate_existing=True)
    if not user or not account:
        abort(404, description="找不到用户。")
    enabled = data.get("enabled", account.enabled)
    admin = data.get("admin", user.rank == User.RANK_ADMINISTRATOR)
    if account.enabled and user.rank == User.RANK_ADMINISTRATOR and not (enabled and admin):
        remaining = session.scalar(sa.select(sa.func.count()).select_from(User)
            .join(Account, Account.user_id == User.user_id)
            .where(User.rank == User.RANK_ADMINISTRATOR, Account.enabled.is_(True), User.user_id != user_id))
        if not remaining:
            abort(409, description="至少须保留一位已启用的管理员。")
    if "quotaBytes" in data:
        account.quota_bytes = settings.byte_value(data["quotaBytes"])
        account.quota_inherit = False
    if "inheritQuota" in data:
        if type(data["inheritQuota"]) is not bool or (data["inheritQuota"] and "quotaBytes" in data):
            abort(400, description="容量继承设置无效。")
        if data["inheritQuota"]:
            account.quota_inherit, account.quota_bytes = True, None
    if "groupId" in data:
        group_id = data["groupId"]
        if type(group_id) is not int or not session.get(UploadGroup, group_id):
            abort(400, description="角色组无效。")
        account.group_id = group_id
    if "storageLocationId" in data:
        location_id = data["storageLocationId"]
        if location_id is not None:
            if type(location_id) is not int:
                abort(400, description="用户存储位置分配无效。")
            location = session.get(StorageLocation, location_id,
                                   with_for_update={"read": True}, populate_existing=True)
            if not location or not location.enabled or (location.kind == "s3" and not location.last_tested_at):
                abort(400, description="用户存储位置须已启用；S3 位置还须通过连接测试。")
            allowed = list(session.scalars(sa.select(GroupLocation.location_id).where(
                GroupLocation.group_id == account.group_id)))
            if allowed and location_id not in allowed:
                abort(400, description="此存储位置不在用户角色组的允许列表中。")
        account.storage_location_id = location_id
    if "password" in data:
        set_password(user, data["password"])
        account.session_version += 1
    if enabled != account.enabled:
        account.session_version += 1
    account.enabled = enabled
    if "admin" in data:
        user.rank = User.RANK_ADMINISTRATOR if admin else User.RANK_REGULAR
    return admin_serialize(session, user, account)
