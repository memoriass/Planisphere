from urllib.parse import parse_qs, urlsplit

from szurubooru import db
import app.accounts.email_auth as email_auth
import app.accounts.email_settings as email_settings
from database.models import EmailSettings, ProxySettings, now
from database.maintenance_models import EmailAction

API = "/api/gallery"


def enabled_smtp():
    item = db.session.get(EmailSettings, 1)
    item.enabled = True
    item.host, item.from_email = "127.0.0.1", "sender@example.test"
    db.session.get(ProxySettings, 1).external_base_url = "https://gallery.example.test"
    db.session.commit()


def token_from(content):
    link = next(line for line in content.splitlines() if "emailAction=" in line)
    return parse_qs(urlsplit(link).query)["token"][0]


def test_verified_email_and_password_recovery(owner, other, guest, monkeypatch):
    enabled_smtp()
    deliveries = []
    monkeypatch.setattr(email_settings, "send_message", lambda item, to, subject, content:
                        deliveries.append((to, subject, content)))
    assert owner.get(API + "/me/email").json["email"] is None
    assert guest.get(API + "/me/email").status_code == 401
    payload = {"email": "Owner@Example.test", "currentPassword": "testing-password", "confirm": True}
    assert owner.post(API + "/me/email/verification", json={**payload, "confirm": False}).status_code == 400
    assert owner.post(API + "/me/email/verification", json={**payload,
        "currentPassword": "wrong-password"}).status_code == 400
    queued = owner.post(API + "/me/email/verification", json=payload)
    assert queued.status_code == 202 and queued.json["queued"] is True
    assert owner.get(API + "/me/email").json["pending"]["status"] == "queued"
    assert email_auth.run_one()
    assert deliveries[0][0] == "owner@example.test"
    assert "https://gallery.example.test/" in deliveries[0][2]
    verification_token = token_from(deliveries[0][2])
    assert guest.post(API + "/email/verify", json={
        "token": verification_token, "confirm": True}).json == {"verified": True}
    assert owner.get(API + "/me/email").json["verified"] is True
    assert guest.post(API + "/email/verify", json={
        "token": verification_token, "confirm": True}).status_code == 400
    assert other.post(API + "/me/email/verification", json=payload).status_code == 409
    unknown = guest.post(API + "/password-reset/request", json={"email": "missing@example.test"})
    requested = guest.post(API + "/password-reset/request", json={"email": "OWNER@example.test"})
    assert unknown.status_code == requested.status_code == 202
    assert unknown.json == requested.json == {"accepted": True}
    assert email_auth.run_one()
    reset_token = token_from(deliveries[1][2])
    assert guest.post(API + "/password-reset/confirm", json={
        "token": reset_token, "newPassword": "new-testing-password", "confirm": False}).status_code == 400
    reset = guest.post(API + "/password-reset/confirm", json={
        "token": reset_token, "newPassword": "new-testing-password", "confirm": True})
    assert reset.status_code == 200 and reset.json == {"reset": True}
    assert guest.post(API + "/password-reset/confirm", json={
        "token": reset_token, "newPassword": "another-password", "confirm": True}).status_code == 400
    assert owner.get(API + "/me").status_code == 401
    assert owner.post(API + "/login", json={
        "name": "owner", "password": "testing-password"}).status_code == 401
    assert owner.post(API + "/login", json={
        "name": "owner", "password": "new-testing-password"}).status_code == 200


def test_email_delivery_failure_is_visible(owner, monkeypatch):
    enabled_smtp()
    def fail(*args):
        raise OSError("SMTP unavailable")
    monkeypatch.setattr(email_settings, "send_message", fail)
    queued = owner.post(API + "/me/email/verification", json={
        "email": "owner@example.test", "currentPassword": "testing-password", "confirm": True})
    assert queued.status_code == 202
    for attempt in range(3):
        if attempt:
            action = db.session.get(EmailAction, queued.json["deliveryId"])
            action.next_attempt_at = now()
            db.session.commit()
        assert email_auth.run_one()
    pending = owner.get(API + "/me/email").json["pending"]
    assert pending["status"] == "failed" and pending["error"]


def test_email_links_ignore_request_host_and_require_fixed_base(app, owner, monkeypatch):
    enabled_smtp()
    policy = db.session.get(ProxySettings, 1)
    policy.external_base_url = None
    db.session.commit()
    payload = {"email": "owner@example.test", "currentPassword": "testing-password", "confirm": True}
    assert owner.post(API + "/me/email/verification", json=payload).status_code == 409
    policy = db.session.get(ProxySettings, 1)
    policy.external_base_url = "https://gallery.example.test"
    policy.allowed_hosts = [*policy.allowed_hosts, "attacker.example.test"]
    db.session.commit()
    deliveries = []
    monkeypatch.setattr(email_settings, "send_message", lambda item, to, subject, content:
                        deliveries.append(content))
    assert owner.post(API + "/me/email/verification", json=payload).status_code == 202
    assert email_auth.run_one()
    token = token_from(deliveries[0])
    assert owner.post(API + "/email/verify", json={"token": token, "confirm": True}).status_code == 200
    forged = app.test_client()
    forged.environ_base["HTTP_HOST"] = "attacker.example.test"
    csrf = forged.get(API + "/session").json["csrf"]
    forged.environ_base["HTTP_X_CSRF_TOKEN"] = csrf
    requested = forged.post(API + "/password-reset/request", json={"email": "owner@example.test"})
    assert requested.status_code == 202, requested.json
    assert email_auth.run_one()
    assert "https://gallery.example.test/" in deliveries[1]
    assert "attacker.example.test" not in deliveries[1]
