"""Bounded authentication attempts shared by web processes and trusted proxy handling."""
import hashlib
import ipaddress
from datetime import timedelta

import sqlalchemy as sa
from flask import abort
from sqlalchemy.dialects.postgresql import insert
from werkzeug.middleware.proxy_fix import ProxyFix

from database.models import AuthAttempt, ProxySettings, now


def limit_auth(engine, action, address, name):
    # Separate from the request transaction: failed authentication must still count.
    # Both account and IP buckets prevent rotating one dimension to bypass limits.
    dimensions = [(f"ip:{address}", 40)]
    if isinstance(name, str) and name.strip():
        dimensions.append((f"name:{name.strip()[:50]}", 10))
    blocked = False
    current = now()
    with engine.begin() as connection:
        connection.execute(sa.delete(AuthAttempt).where(AuthAttempt.expires_at < current))
        for identity, maximum in dimensions:
            key = hashlib.sha256(f"{action}:{identity}".encode()).hexdigest()
            count = connection.scalar(insert(AuthAttempt).values(key=key, count=1, expires_at=current + timedelta(minutes=15))
                .on_conflict_do_update(index_elements=[AuthAttempt.key], set_={"count": AuthAttempt.count + 1})
                .returning(AuthAttempt.count))
            blocked |= count > maximum
    if blocked:
        abort(429, description="尝试次数过多，请在 15 分钟后重试。")


class TrustedProxy:
    def __init__(self, app, networks, engine):
        self.app = app
        self.networks = [ipaddress.ip_network(value.strip()) for value in networks if value.strip()]
        self.engine = engine

    def __call__(self, environ, start_response):
        try:
            remote = ipaddress.ip_address(environ.get("REMOTE_ADDR", ""))
        except ValueError:
            environ["gallery.trusted_proxy"] = False
            return self.app(environ, start_response)
        with self.engine.connect() as connection:
            policy = connection.execute(sa.select(ProxySettings.__table__).where(ProxySettings.id == 1)).mappings().one()
        networks = self.networks or [ipaddress.ip_network(value) for value in policy["trusted_proxy_cidrs"]]
        environ["gallery.effective_proxy_cidrs"] = [str(network) for network in networks]
        environ["gallery.proxy_networks_from_environment"] = bool(self.networks)
        trusted = any(remote in network for network in networks)
        environ["gallery.trusted_proxy"] = trusted
        environ["gallery.tcp_peer"] = str(remote)
        if trusted:
            # Only one upstream may supply each trusted header; no appended client chain.
            target = ProxyFix(self.app, x_for=int(policy["forwarded_for"] == "one"),
                              x_proto=int(policy["forwarded_proto"] == "one"),
                              x_host=int(policy["forwarded_host"] == "one"), x_port=0, x_prefix=0)
        else:
            target = self.app
        return target(environ, start_response)
