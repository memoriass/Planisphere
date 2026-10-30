"""Local, one-time authorization for the first Gallery administrator."""
import hashlib
import ipaddress
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa
from flask import abort

from config.paths import resource_dirs


TOKEN_LIFETIME = timedelta(hours=1)


def token_file():
    return resource_dirs()["config"] / "bootstrap.json"


def issue(engine):
    from szurubooru.model import User
    with engine.begin() as connection:
        connection.execute(sa.text("SELECT pg_advisory_xact_lock(78124, 0)"))
        if connection.scalar(sa.select(User.user_id).limit(1)):
            raise RuntimeError("The first administrator already exists; bootstrap is closed.")
        token = secrets.token_urlsafe(32)
        path = token_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"digest": hashlib.sha256(token.encode()).hexdigest(),
                   "expiresAt": (datetime.now(timezone.utc) + TOKEN_LIFETIME).isoformat()}
        temporary = path.with_name(f"bootstrap-{uuid4().hex}.tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                json.dump(payload, output)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    return token


def require_token(remote_addr, value):
    try:
        if not ipaddress.ip_address(remote_addr).is_loopback:
            abort(403, description="首次设置仅允许本机访问。")
    except (ValueError, TypeError):
        abort(403, description="首次设置仅允许本机访问。")
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        abort(403, description="请提供本机一次性安装授权码。")
    try:
        state = json.loads(token_file().read_text(encoding="utf-8"))
        expires = datetime.fromisoformat(state["expiresAt"])
        expected = state["digest"]
    except (OSError, ValueError, KeyError, TypeError):
        abort(403, description="安装授权码未生成或无效。")
    if expires.tzinfo is None or expires <= datetime.now(timezone.utc) or not secrets.compare_digest(
            hashlib.sha256(value.encode()).hexdigest(), expected):
        abort(403, description="安装授权码错误或已过期。")


def revoke():
    token_file().unlink(missing_ok=True)
