"""Administrator-only provider configuration and database-backed request limits."""
from datetime import timedelta
from hashlib import sha256
import secrets
from urllib.parse import urlsplit

from flask import abort
from nacl.secret import SecretBox
import sqlalchemy as sa

from szurubooru import config
from database.models import MetadataProvider, now

PROVIDERS = ("vision", "danbooru", "saucenao")
FIELDS = {"version", "enabled", "baseUrl", "model", "apiKeyAction", "apiKey",
          "minimumIntervalSeconds", "shortWindowBudget", "dailyBudget", "timeoutSeconds",
          "maxRetries", "cooldownSeconds", "randomExtraSeconds", "allowedAlbumIds", "allowedUserIds"}


class WaitUntil(Exception):
    def __init__(self, when):
        self.when = when


def box():
    key = sha256((config.config["secret"] + ":gallery-metadata-provider").encode()).digest()
    return SecretBox(key)


def key_for(item):
    return box().decrypt(item.api_key_cipher).decode() if item.api_key_cipher else None


def serialize(item):
    moment = now()
    if not item.enabled:
        state = "disabled"
    elif item.auth_paused:
        state = "paused"
    elif (item.provider == "vision" and not (item.base_url and item.model) or
          item.provider == "saucenao" and not item.api_key_cipher):
        state = "unconfigured"
    elif item.next_allowed_at and item.next_allowed_at > moment:
        state = "cooldown"
    else:
        state = "ready"
    result = {"provider": item.provider, "version": item.version, "enabled": item.enabled,
            "state": state, "baseUrl": item.base_url if item.provider == "vision" else None,
            "model": item.model if item.provider == "vision" else None,
            "apiKeyConfigured": bool(item.api_key_cipher), "authPaused": item.auth_paused,
            "consentRevision": item.consent_revision,
            "manualScopeConfigured": bool(item.allowed_album_ids and item.allowed_user_ids),
            "minimumIntervalSeconds": item.minimum_interval_seconds,
            "randomExtraSeconds": item.random_extra_seconds,
            "shortWindowBudget": item.short_window_budget, "dailyBudget": item.daily_budget,
            "timeoutSeconds": item.timeout_seconds, "maxRetries": item.max_retries,
            "cooldownSeconds": item.cooldown_seconds, "allowedAlbumIds": item.allowed_album_ids,
            "allowedUserIds": item.allowed_user_ids, "localWindowUsed": item.window_used,
            "localDailyUsed": item.day_used,
            "nextAllowedAt": item.next_allowed_at.isoformat() if item.next_allowed_at else None,
            "remoteRemaining": item.remote_remaining}
    configured = not (item.provider == "vision" and not (item.base_url and item.model) or
                      item.provider == "saucenao" and not item.api_key_cipher)
    result["diagnostic"] = {"checkedAt": item.diagnostic_checked_at.isoformat() if item.diagnostic_checked_at else None,
                            "connection": item.diagnostic_connection if configured else "not_configured",
                            "capability": item.diagnostic_capability if configured else "not_configured",
                            "detail": item.diagnostic_detail}
    return result


def list_providers(session):
    items = [serialize(item) for item in session.scalars(sa.select(MetadataProvider).order_by(MetadataProvider.provider))]
    return {"items": [{"provider": "filename", "version": 1, "enabled": True, "state": "ready",
                       "apiKeyConfigured": False, "authPaused": False, "consentRevision": 1,
                       "manualScopeConfigured": True, "baseUrl": None, "model": None,
                       "minimumIntervalSeconds": 0, "shortWindowBudget": 0, "dailyBudget": 0,
                       "randomExtraSeconds": 0, "diagnostic": {"checkedAt": None, "connection": "passed",
                                                        "capability": "passed", "detail": "本机解析，不外发。"},
                       "timeoutSeconds": 0, "maxRetries": 0, "cooldownSeconds": 0,
                       "allowedAlbumIds": [], "allowedUserIds": [], "localWindowUsed": 0,
                       "localDailyUsed": 0, "nextAllowedAt": None, "remoteRemaining": None}, *items]}


def positive_ids(value):
    return (isinstance(value, list) and len(value) <= 200 and
            all(type(item) is int and item > 0 for item in value) and len(set(value)) == len(value))


def valid_base_url(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 500:
        return False
    parsed = urlsplit(value)
    if parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.hostname:
        return False
    return parsed.scheme == "https" or parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")


def save(session, provider, data):
    if provider not in PROVIDERS:
        abort(404, description="找不到元数据提供者。")
    if set(data) - FIELDS or not (FIELDS - {"apiKey", "randomExtraSeconds"}).issubset(data):
        abort(400, description="请提供完整的提供者设置。")
    if any(type(data[name]) is not int or not low <= data[name] <= high for name, low, high in (
            ("minimumIntervalSeconds", 1, 3600), ("shortWindowBudget", 1, 1000),
            ("dailyBudget", 1, 100000), ("timeoutSeconds", 2, 120),
            ("maxRetries", 0, 5), ("cooldownSeconds", 1, 86400))):
        abort(400, description="提供者限流或超时设置无效。")
    if "randomExtraSeconds" in data and (type(data["randomExtraSeconds"]) is not int or
                                       not 0 <= data["randomExtraSeconds"] <= 300):
        abort(400, description="随机附加间隔须为 0–300 秒。")
    if type(data["enabled"]) is not bool or not positive_ids(data["allowedAlbumIds"]) or not positive_ids(data["allowedUserIds"]):
        abort(400, description="提供者启用状态或允许范围无效。")
    if provider == "vision":
        if data["baseUrl"] is not None and not valid_base_url(data["baseUrl"]):
            abort(400, description="视觉模型地址须为 HTTPS 或本机 HTTP。")
        if data["model"] is not None and (not isinstance(data["model"], str) or not 1 <= len(data["model"]) <= 120):
            abort(400, description="视觉模型名称无效。")
    elif data["baseUrl"] is not None or data["model"] is not None:
        abort(400, description="该提供者使用固定官方地址。")
    action = data["apiKeyAction"]
    if provider == "danbooru" and action == "replace":
        abort(400, description="Danbooru MD5 匿名查询不需要 API Key。")
    if action not in ("keep", "replace", "clear") or (action != "replace" and "apiKey" in data):
        abort(400, description="密钥操作无效。")
    if action == "replace" and (not isinstance(data.get("apiKey"), str) or
                                not 1 <= len(data["apiKey"]) <= 500):
        abort(400, description="请提供有效的 API Key。")
    item = session.get(MetadataProvider, provider, with_for_update=True, populate_existing=True)
    if type(data["version"]) is not int or item.version != data["version"]:
        abort(409, description="提供者设置已改变，请重新加载。")
    destination_changed = item.base_url != data["baseUrl"] or item.model != data["model"]
    enabled_changed = item.enabled != data["enabled"]
    reenabled = not item.enabled and data["enabled"]
    item.enabled, item.base_url, item.model = data["enabled"], data["baseUrl"], data["model"]
    item.minimum_interval_seconds = data["minimumIntervalSeconds"]
    item.random_extra_seconds = data.get("randomExtraSeconds", item.random_extra_seconds)
    item.short_window_budget, item.daily_budget = data["shortWindowBudget"], data["dailyBudget"]
    item.timeout_seconds, item.max_retries = data["timeoutSeconds"], data["maxRetries"]
    item.cooldown_seconds = data["cooldownSeconds"]
    item.allowed_album_ids, item.allowed_user_ids = data["allowedAlbumIds"], data["allowedUserIds"]
    if action == "replace":
        item.api_key_cipher = bytes(box().encrypt(data["apiKey"].encode()))
    elif action == "clear":
        item.api_key_cipher = None
    if action in ("replace", "clear") or destination_changed or reenabled:
        item.auth_paused = False
    if action in ("replace", "clear") or destination_changed or enabled_changed:
        item.consent_revision += 1
    if item.enabled and provider == "vision" and not (item.base_url and item.model):
        abort(400, description="启用视觉模型前请设置接入点和模型。")
    if item.enabled and provider == "saucenao" and not item.api_key_cipher:
        abort(400, description="启用 SauceNAO 前请设置 API Key。")
    item.version += 1
    session.flush()
    return serialize(item)


def authorized(item, media, owner_id):
    return (item.enabled and not item.auth_paused and owner_id in item.allowed_user_ids and
            media.album_id in item.allowed_album_ids and
            (item.provider != "vision" or item.base_url and item.model) and
            (item.provider != "saucenao" or item.api_key_cipher))


def available_for_automation(item):
    return (item.enabled and not item.auth_paused and
            (item.provider != "vision" or item.base_url and item.model) and
            (item.provider != "saucenao" or item.api_key_cipher))


def next_available(item, moment=None):
    """Read-only projection of the shared provider reservation deadline."""
    moment = moment or now()
    if item.auth_paused:
        return None
    deadlines = [value for value in (item.next_allowed_at, item.busy_until) if value and value > moment]
    if item.window_started_at and item.window_started_at > moment - timedelta(seconds=30) and item.window_used >= item.short_window_budget:
        deadlines.append(item.window_started_at + timedelta(seconds=30))
    if item.day_started_at and item.day_started_at.date() == moment.date() and item.day_used >= item.daily_budget:
        deadlines.append(item.day_started_at.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1))
    return max(deadlines, default=moment)


def reserve(session, provider, *, allow_disabled=False):
    """Atomically reserve one call across workers; the caller commits before network I/O."""
    item = session.get(MetadataProvider, provider, with_for_update=True, populate_existing=True)
    moment = now()
    if not item or not (item.enabled or allow_disabled) or item.auth_paused:
        abort(409, description="提供者未启用或已因认证失败暂停。")
    if item.next_allowed_at and item.next_allowed_at > moment:
        raise WaitUntil(item.next_allowed_at)
    if item.busy_until and item.busy_until > moment:
        raise WaitUntil(item.busy_until)
    if not item.window_started_at or item.window_started_at <= moment - timedelta(seconds=30):
        item.window_started_at, item.window_used = moment, 0
    if not item.day_started_at or item.day_started_at.date() != moment.date():
        item.day_started_at, item.day_used = moment, 0
    if item.window_used >= item.short_window_budget:
        raise WaitUntil(item.window_started_at + timedelta(seconds=30))
    if item.day_used >= item.daily_budget:
        raise WaitUntil(item.day_started_at.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1))
    item.window_used += 1
    item.day_used += 1
    item.next_allowed_at = moment + timedelta(seconds=item.minimum_interval_seconds +
        secrets.randbelow(item.random_extra_seconds + 1))
    item.busy_until = moment + timedelta(seconds=item.timeout_seconds + 5)
    session.flush()
    return item


def finish(session, provider, retry_after=None, remote_remaining=None):
    item = session.get(MetadataProvider, provider, with_for_update=True, populate_existing=True)
    item.busy_until = None
    if retry_after is not None:
        item.next_allowed_at = max(item.next_allowed_at or now(), now() + timedelta(seconds=min(86400, retry_after)))
    if remote_remaining is not None:
        item.remote_remaining = remote_remaining


def pause_auth(session, provider):
    item = session.get(MetadataProvider, provider, with_for_update=True, populate_existing=True)
    item.auth_paused = True
    item.busy_until = None
