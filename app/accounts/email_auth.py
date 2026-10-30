"""Verified account email and one-time password recovery via queued SMTP."""
import hashlib
import logging
import secrets
import uuid
from datetime import timedelta
from urllib.parse import quote

import sqlalchemy as sa
from flask import abort
from nacl.secret import SecretBox

from szurubooru import config, db
from szurubooru.model import User
import app.accounts.accounts as accounts
import app.accounts.email_settings as email_settings
import app.settings.proxy_settings as proxy_settings
from database.maintenance_models import AccountEmail, EmailAction
from database.models import Account, PersonalToken, now

log = logging.getLogger(__name__)

def delivery_base(session):
    base = proxy_settings.get(session).external_base_url
    if not base:
        abort(409, description="寄送账户链接前，请管理员设置固定的站点外部网址。")
    return base.rstrip("/")


def _box():
    key = hashlib.sha256((config.config["secret"] + ":gallery-email-action").encode()).digest()
    return SecretBox(key)


def _address(value):
    if not email_settings.valid_address(value):
        abort(400, description="请提供有效的邮件地址。")
    return value.strip().lower()


def _queue(session, user_id, address, purpose, base_url):
    token = secrets.token_urlsafe(32)
    action = EmailAction(id=uuid.uuid4().hex, user_id=user_id, address=address,
        purpose=purpose, token_digest=hashlib.sha256(token.encode()).hexdigest(),
        token_cipher=bytes(_box().encrypt(token.encode())),
        expires_at=now() + timedelta(minutes=30 if purpose == "verify" else 20),
        base_url=base_url[:512])
    session.add(action)
    session.flush()
    return action


def me(session, user_id):
    identity = session.get(AccountEmail, user_id)
    latest = session.scalar(sa.select(EmailAction).where(
        EmailAction.user_id == user_id, EmailAction.purpose == "verify",
        EmailAction.consumed_at.is_(None)).order_by(EmailAction.created_at.desc()).limit(1))
    return {"email": identity.address if identity else None,
            "verified": bool(identity and identity.verified_at),
            "verifiedAt": identity.verified_at.isoformat() if identity and identity.verified_at else None,
            "pending": {"email": latest.address, "status": latest.status,
                        "error": latest.error, "expiresAt": latest.expires_at.isoformat()}
                        if latest and latest.expires_at > now() else None}


def request_verification(session, user_id, data, base_url):
    if (not isinstance(data, dict) or set(data) != {"email", "currentPassword", "confirm"} or
            data["confirm"] is not True):
        abort(400, description="请确认邮箱及当前密码。")
    address = _address(data["email"])
    if not email_settings.get(session).enabled:
        abort(409, description="站点邮件尚未启用。")
    account = session.get(Account, user_id, with_for_update=True)
    user = session.get(User, user_id)
    if not account or not account.enabled or not accounts.verify_password(user, data["currentPassword"]):
        abort(400, description="当前密码不正确。")
    existing = session.scalar(sa.select(AccountEmail).where(AccountEmail.address == address))
    if existing and existing.user_id != user_id:
        abort(409, description="此邮箱已由其他账号使用。")
    if existing and existing.verified_at:
        abort(409, description="此邮箱已验证。")
    session.execute(sa.update(EmailAction).where(
        EmailAction.user_id == user_id, EmailAction.purpose == "verify",
        EmailAction.consumed_at.is_(None)).values(consumed_at=now()))
    action = _queue(session, user_id, address, "verify", base_url)
    return {"queued": True, "deliveryId": action.id, "expiresAt": action.expires_at.isoformat()}


def _consume(session, token, purpose):
    if not isinstance(token, str) or not 20 <= len(token) <= 200:
        abort(400, description="验证链接无效或已过期。")
    digest = hashlib.sha256(token.encode()).hexdigest()
    action = session.scalar(sa.select(EmailAction).where(
        EmailAction.token_digest == digest, EmailAction.purpose == purpose).with_for_update())
    if not action or action.consumed_at or action.expires_at <= now() or action.status != "sent":
        abort(400, description="验证链接无效或已过期。")
    account = session.get(Account, action.user_id, with_for_update=True)
    if not account or not account.enabled:
        abort(400, description="验证链接无效或已过期。")
    return action, account


def verify(session, data):
    if not isinstance(data, dict) or set(data) != {"token", "confirm"} or data["confirm"] is not True:
        abort(400, description="请确认邮箱验证链接。")
    action, _ = _consume(session, data["token"], "verify")
    existing = session.scalar(sa.select(AccountEmail).where(AccountEmail.address == action.address))
    if existing and existing.user_id != action.user_id:
        abort(409, description="此邮箱已由其他账号使用。")
    identity = session.get(AccountEmail, action.user_id, with_for_update=True)
    if identity is None:
        identity = AccountEmail(user_id=action.user_id, address=action.address, verified_at=now())
        session.add(identity)
    else:
        identity.address, identity.verified_at = action.address, now()
    action.consumed_at, action.token_cipher = now(), b""
    session.execute(sa.update(EmailAction).where(
        EmailAction.user_id == action.user_id, EmailAction.purpose == "reset",
        EmailAction.consumed_at.is_(None)).values(consumed_at=now(), token_cipher=b""))
    session.flush()
    return {"verified": True}


def request_reset(session, data, base_url):
    if not isinstance(data, dict) or set(data) != {"email"}:
        abort(400, description="请提供邮箱地址。")
    address = _address(data["email"])
    if not email_settings.get(session).enabled:
        abort(409, description="站点邮件尚未启用。")
    identity = session.scalar(sa.select(AccountEmail).where(
        AccountEmail.address == address, AccountEmail.verified_at.is_not(None)))
    account = session.get(Account, identity.user_id) if identity else None
    if identity and account and account.enabled:
        session.execute(sa.update(EmailAction).where(
            EmailAction.user_id == identity.user_id, EmailAction.purpose == "reset",
            EmailAction.consumed_at.is_(None)).values(consumed_at=now(), token_cipher=b""))
        _queue(session, identity.user_id, address, "reset", base_url)
    return {"accepted": True}


def reset_password(session, data):
    if (not isinstance(data, dict) or set(data) != {"token", "newPassword", "confirm"} or
            data["confirm"] is not True):
        abort(400, description="请确认新密码。")
    action, account = _consume(session, data["token"], "reset")
    identity = session.get(AccountEmail, action.user_id)
    if not identity or not identity.verified_at or identity.address != action.address:
        abort(400, description="验证链接无效或已过期。")
    user = session.get(User, action.user_id, populate_existing=True)
    accounts.set_password(user, data["newPassword"])
    account.session_version += 1
    action.consumed_at, action.token_cipher = now(), b""
    session.execute(sa.update(PersonalToken).where(
        PersonalToken.user_id == action.user_id, PersonalToken.revoked_at.is_(None))
        .values(revoked_at=now()))
    session.flush()
    return {"reset": True}


def run_one():
    session = db.session
    try:
        action = session.scalar(sa.select(EmailAction).where(
            EmailAction.consumed_at.is_(None), EmailAction.expires_at > now(),
            EmailAction.next_attempt_at <= now(),
            sa.or_(EmailAction.status == "queued", sa.and_(
                EmailAction.status == "sending", EmailAction.lease_until < now()))
        ).order_by(EmailAction.created_at).with_for_update(skip_locked=True).limit(1))
        if action is None:
            session.rollback()
            return False
        claim = uuid.uuid4().hex
        action.status, action.claim = "sending", claim
        action.lease_until, action.attempts = now() + timedelta(minutes=2), action.attempts + 1
        action_id = action.id
        token = _box().decrypt(action.token_cipher).decode()
        address, purpose, base = action.address, action.purpose, action.base_url
        session.commit()
        subject = "Planisphere 邮箱验证" if purpose == "verify" else "Planisphere 密码重设"
        link = f"{base}/?emailAction={purpose}&token={quote(token)}"
        content = f"请在有效期内打开此链接：\n{link}\n若非本人操作，请忽略此信。"
        error = None
        try:
            smtp = email_settings.get(session)
            smtp.password_cipher  # Load deferred credential before detaching the settings snapshot.
            session.expunge(smtp)
            session.rollback()
            email_settings.send_message(smtp, address, subject, content)
        except Exception:
            # Deliberately retain only a generic outcome; never log the token or SMTP secret.
            error = "邮件发送失败，请检查 SMTP 设置或稍后重试。"
            session.rollback()
        action = session.get(EmailAction, action_id, with_for_update=True, populate_existing=True)
        sent = False
        if action.claim == claim:
            if error:
                action.status = "failed" if action.attempts >= 3 else "queued"
                action.next_attempt_at = now() + timedelta(minutes=action.attempts)
                action.error = error
            else:
                action.status, action.error = "sent", None
                sent = True
            action.claim, action.lease_until = None, None
        session.commit()
        if sent:
            try:
                from config.queue_diagnostics import mark_success
                mark_success('email')
            except OSError:
                log.warning('Could not update email queue success timestamp')
        return True
    finally:
        session.remove()
