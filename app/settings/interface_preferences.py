"""Versioned language and color-theme choices for one signed-in user."""
from sqlalchemy.dialects.postgresql import insert as pg_insert
from werkzeug.exceptions import BadRequest, Conflict

from database.models import UserInterfacePreferences

DEFAULTS = {"locale": "zh-CN", "theme": "light"}


def fail(status, code, description):
    error = BadRequest(description) if status == 400 else Conflict(description)
    error.error_code = code
    raise error


def serialize(session, user_id):
    item = session.get(UserInterfacePreferences, user_id)
    return {"version": item.version if item else 0,
            "values": {"locale": item.locale, "theme": item.theme} if item else DEFAULTS.copy()}


def save(session, user_id, data):
    if (not isinstance(data, dict) or set(data) != {"version", "values"} or
            type(data["version"]) is not int or data["version"] < 0 or
            not isinstance(data["values"], dict) or set(data["values"]) != set(DEFAULTS)):
        fail(400, "INTERFACE_PREFERENCES_INVALID_PAYLOAD", "请提供完整的个人界面偏好与版本。")
    values = data["values"]
    if values["locale"] not in ("zh-CN", "zh-TW", "en"):
        fail(400, "INTERFACE_PREFERENCES_INVALID_LOCALE", "界面语言无效。")
    if values["theme"] not in ("light", "dark"):
        fail(400, "INTERFACE_PREFERENCES_INVALID_THEME", "界面主题无效。")
    session.execute(pg_insert(UserInterfacePreferences).values(user_id=user_id, version=0)
                    .on_conflict_do_nothing())
    item = session.get(UserInterfacePreferences, user_id, with_for_update=True, populate_existing=True)
    if item.version != data["version"]:
        fail(409, "INTERFACE_PREFERENCES_VERSION_CONFLICT", "个人界面偏好已改变，请重新加载。")
    item.locale, item.theme, item.version = values["locale"], values["theme"], item.version + 1
    session.flush()
    return serialize(session, user_id)
