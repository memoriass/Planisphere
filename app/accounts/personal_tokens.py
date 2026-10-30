"""Personal Gallery Bearer tokens with an explicit route capability list."""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import sqlalchemy as sa
from flask import abort
from sqlalchemy.dialects.postgresql import insert
from werkzeug.exceptions import TooManyRequests

from szurubooru.model import User
from database.models import Account, PersonalToken, TokenRateBucket, now


SCOPES = {"read", "upload", "album:write", "tag:write"}
RATE_LIMITS = {"read": 120, "write": 60, "upload": 10}
ROUTES = {
    ("GET", "gallery_product.explore"): "read",
    ("GET", "gallery_product.tag_suggestions"): "read",
    ("GET", "gallery_product.tag_categories"): "read",
    ("GET", "gallery_product.style_catalog"): "read",
    ("GET", "gallery_product.details"): "read",
    ("GET", "gallery_product.media_status"): "read",
    ("GET", "list_albums"): "read",
    ("GET", "list_images"): "read",
    ("GET", "file"): "read",
    ("POST", "upload"): "upload",
    ("POST", "upload_default"): "upload",
    ("POST", "save_album"): "album:write",
    ("PATCH", "save_album"): "album:write",
    ("POST", "gallery_product.append_media_tags"): "tag:write",
}


def serialize(record):
    return {"id": record.id, "name": record.name, "scopes": record.scopes,
            "createdAt": record.created_at.isoformat(),
            "expiresAt": record.expires_at.isoformat(),
            "lastUsedAt": record.last_used_at.isoformat() if record.last_used_at else None,
            "revokedAt": record.revoked_at.isoformat() if record.revoked_at else None}


def list_tokens(session, user_id):
    return {"items": [serialize(record) for record in session.scalars(
        sa.select(PersonalToken).where(PersonalToken.user_id == user_id)
        .order_by(PersonalToken.created_at.desc()).limit(100))]}


def create(session, user_id, data):
    if not isinstance(data, dict) or set(data) - {"name", "scopes", "expiresAt", "confirm"} or data.get("confirm") is not True:
        abort(400, description="请确认创建个人令牌。")
    name, scopes, expires = data.get("name"), data.get("scopes", ["read"]), data.get("expiresAt")
    if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or
            not isinstance(scopes, list) or not scopes or
            any(not isinstance(scope, str) or scope not in SCOPES for scope in scopes) or
            len(scopes) != len(set(scope for scope in scopes if isinstance(scope, str))) or
            not isinstance(expires, str)):
        abort(400, description="令牌名称、权限或到期时间无效。")
    try:
        expires_at = datetime.fromisoformat(expires.replace("Z", "+00:00"))
    except ValueError:
        abort(400, description="令牌到期时间无效。")
    if expires_at.tzinfo is None or not now() < expires_at.astimezone(timezone.utc) <= now() + timedelta(days=365):
        abort(400, description="令牌到期时间须在未来 365 天内。")
    secret = "gt_" + secrets.token_urlsafe(32)
    record = PersonalToken(id=uuid4().hex, user_id=user_id, name=name.strip(),
        digest=hashlib.sha256(secret.encode()).hexdigest(), scopes=scopes,
        expires_at=expires_at.astimezone(timezone.utc))
    session.add(record)
    session.flush()
    return {"token": secret, "record": serialize(record)}


def revoke(session, user_id, token_id):
    record = session.get(PersonalToken, token_id, with_for_update=True)
    if not record or record.user_id != user_id:
        abort(404, description="令牌不存在。")
    if record.revoked_at is None:
        record.revoked_at = now()
    return serialize(record)


def rate_limit(engine, token_id, kind):
    moment = now()
    minute = int(moment.timestamp() // 60)
    maximum = RATE_LIMITS[kind]
    key = hashlib.sha256(f"{token_id}:{kind}:{minute}".encode()).hexdigest()
    expires = datetime.fromtimestamp((minute + 1) * 60, timezone.utc)
    with engine.begin() as connection:
        count = connection.scalar(insert(TokenRateBucket).values(key=key, count=1, expires_at=expires)
            .on_conflict_do_update(index_elements=[TokenRateBucket.key],
                                   set_={"count": TokenRateBucket.count + 1})
            .returning(TokenRateBucket.count))
        if minute % 15 == 0:
            connection.execute(sa.delete(TokenRateBucket).where(TokenRateBucket.expires_at < moment))
    if count > maximum:
        raise TooManyRequests(description="个人令牌请求过于频繁。",
                              retry_after=max(1, int((expires - moment).total_seconds()) + 1))


def authenticate(session, engine, header, method, endpoint, variant=None):
    if len(header) > 160 or not re.fullmatch(r"Bearer gt_[A-Za-z0-9_-]{43}", header):
        abort(401, description="个人令牌无效。")
    digest = hashlib.sha256(header[7:].encode()).hexdigest()
    record = session.scalar(sa.select(PersonalToken).where(PersonalToken.digest == digest))
    if not record or record.revoked_at or record.expires_at <= now():
        abort(401, description="个人令牌无效或已过期。")
    account = session.get(Account, record.user_id)
    user = session.get(User, record.user_id)
    if not account or not account.enabled or not user:
        abort(401, description="个人令牌所属账号不可用。")
    required = ROUTES.get((method, endpoint))
    if endpoint == "file" and variant not in ("original", "thumb", "preview"):
        required = None
    if required is None or required not in record.scopes:
        abort(403, description="个人令牌无权访问此接口。")
    kind = "upload" if required == "upload" else "read" if method == "GET" else "write"
    rate_limit(engine, record.id, kind)
    if not record.last_used_at or record.last_used_at < now() - timedelta(minutes=1):
        with engine.begin() as connection:
            connection.execute(sa.update(PersonalToken).where(PersonalToken.id == record.id)
                .values(last_used_at=now()))
    return user, record
