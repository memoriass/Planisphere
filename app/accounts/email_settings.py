"""Validated SMTP configuration and explicit test delivery; secrets never leave admin writes."""
from email.message import EmailMessage
from hashlib import sha256
import re
import smtplib
import ssl

from flask import abort
from nacl.exceptions import CryptoError
from nacl.secret import SecretBox

from szurubooru import config
from database.models import EmailSettings

FIELDS = {"enabled", "host", "port", "security", "username", "fromName",
          "fromEmail", "contactEmail", "timeoutSeconds"}
HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.:-]{0,253}$")
ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")


def get(session):
    return session.get(EmailSettings, 1)


def valid_address(value):
    return isinstance(value, str) and len(value) <= 254 and ADDRESS.fullmatch(value) is not None


def box():
    key = sha256((config.config["secret"] + ":gallery-smtp").encode()).digest()
    return SecretBox(key)


def values(item):
    return {"enabled": item.enabled, "host": item.host, "port": item.port,
            "security": item.security, "username": item.username,
            "fromName": item.from_name, "fromEmail": item.from_email,
            "contactEmail": item.contact_email, "timeoutSeconds": item.timeout_seconds}


def serialize(item):
    return {"version": item.version, "values": values(item),
            "hasPassword": item.password_cipher is not None,
            "fieldState": {field: {"source": "database", "effective": "immediate"} for field in FIELDS}}


def save(session, data):
    if (set(data) - {"version", "values", "passwordAction", "password"} or
            not {"version", "values", "passwordAction"}.issubset(data) or
            not isinstance(data["values"], dict) or set(data["values"]) != FIELDS):
        abort(400, description="请提供完整的邮件设置和当前版本。")
    v, action = data["values"], data["passwordAction"]
    if type(v["enabled"]) is not bool:
        abort(400, description="邮件启用状态无效。")
    if v["host"] is not None and (not isinstance(v["host"], str) or not HOST.fullmatch(v["host"])):
        abort(400, description="请提供有效的 SMTP 主机名或 IP。")
    if type(v["port"]) is not int or not 1 <= v["port"] <= 65535:
        abort(400, description="SMTP 端口须为 1–65535。")
    if v["security"] not in ("none", "starttls", "ssl"):
        abort(400, description="SMTP 加密模式无效。")
    if v["username"] is not None and (not isinstance(v["username"], str) or len(v["username"]) > 255 or
                                      any(ord(char) < 32 for char in v["username"])):
        abort(400, description="SMTP 用户名无效。")
    if not isinstance(v["fromName"], str) or not 1 <= len(v["fromName"].strip()) <= 120 or any(
            ord(char) < 32 for char in v["fromName"]):
        abort(400, description="发件人名称须为 1–120 个字。")
    for field in ("fromEmail", "contactEmail"):
        if v[field] is not None and not valid_address(v[field]):
            abort(400, description=f"{field} 邮件地址无效。")
    if type(v["timeoutSeconds"]) is not int or not 2 <= v["timeoutSeconds"] <= 30:
        abort(400, description="SMTP 超时时间须为 2–30 秒。")
    if v["enabled"] and (not v["host"] or not v["fromEmail"]):
        abort(400, description="启用邮件前，请先填写 SMTP 主机和发件地址。")
    if action not in ("keep", "replace", "clear") or (action != "replace" and "password" in data):
        abort(400, description="SMTP 密码操作无效。")
    if action == "replace" and (not isinstance(data.get("password"), str) or
                                not 1 <= len(data["password"]) <= 500):
        abort(400, description="请提供 1–500 个字符的 SMTP 密码。")
    item = session.get(EmailSettings, 1, with_for_update=True, populate_existing=True)
    if type(data["version"]) is not int or data["version"] != item.version:
        abort(409, description="邮件设置已被修改，请重新加载后再保存。")
    item.enabled, item.host, item.port, item.security = v["enabled"], v["host"], v["port"], v["security"]
    item.username, item.from_name, item.from_email = v["username"], v["fromName"].strip(), v["fromEmail"]
    item.contact_email, item.timeout_seconds = v["contactEmail"], v["timeoutSeconds"]
    if action == "replace":
        item.password_cipher = bytes(box().encrypt(data["password"].encode()))
    elif action == "clear":
        item.password_cipher = None
    item.version += 1
    session.flush()
    return serialize(item)


def send_test(item, recipient):
    if not valid_address(recipient):
        abort(400, description="请提供有效的测试收件地址。")
    try:
        send_message(item, recipient, "Planisphere 邮件设置测试", "这是管理员明确发起的邮件发送测试。")
    except (OSError, smtplib.SMTPException, CryptoError):
        abort(503, description="SMTP 发送失败，请检查主机、TLS、凭证和网络连接。")
    return {"sent": True, "recipient": recipient}


def send_message(item, recipient, subject, content):
    if not item.enabled:
        abort(409, description="邮件服务尚未启用。")
    message = EmailMessage()
    message["From"] = f"{item.from_name} <{item.from_email}>"
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(content)
    context = ssl.create_default_context()
    smtp_connection = (smtplib.SMTP_SSL(item.host, item.port, timeout=item.timeout_seconds,
                                       context=context) if item.security == "ssl" else
                       smtplib.SMTP(item.host, item.port, timeout=item.timeout_seconds))
    with smtp_connection as smtp:
        if item.security == "starttls":
            smtp.starttls(context=context)
        if item.username:
            if item.password_cipher is None:
                abort(409, description="SMTP 账号尚未设置密码。")
            smtp.login(item.username, box().decrypt(item.password_cipher).decode())
        smtp.send_message(message)
