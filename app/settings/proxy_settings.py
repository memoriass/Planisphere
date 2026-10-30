"""Validated reverse-proxy policy and safe, downloadable configuration examples."""
import ipaddress
import os
import re
from urllib.parse import urlsplit

from flask import abort, request

from szurubooru import db
from database.models import ProxySettings, SiteSettings, UploadSettings

FIELDS = {"externalBaseUrl", "allowedHosts", "trustedProxyCidrs", "forwardedFor",
          "forwardedProto", "forwardedHost", "requireHttps", "secureCookie"}
HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def valid_host(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 253 or value != value.lower() or ":" in value:
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return all(HOST_LABEL.fullmatch(label) for label in value.split("."))


def get(session):
    return session.get(ProxySettings, 1)


def request_limits(session):
    envelope = 2 * 1024**2
    single = session.get(SiteSettings, 1).max_upload_bytes + envelope
    batch = session.get(UploadSettings, 1).max_batch_bytes + envelope
    return single, batch, max(single, batch)


def values(item):
    return {"externalBaseUrl": item.external_base_url, "allowedHosts": item.allowed_hosts,
            "trustedProxyCidrs": item.trusted_proxy_cidrs, "forwardedFor": item.forwarded_for,
            "forwardedProto": item.forwarded_proto, "forwardedHost": item.forwarded_host,
            "requireHttps": item.require_https, "secureCookie": item.secure_cookie}


def field_state():
    result = {field: {"source": "database", "effective": "immediate"} for field in FIELDS}
    if request.environ.get("gallery.proxy_networks_from_environment"):
        result["trustedProxyCidrs"] = {"source": "environment", "effective": "restart"}
    if os.environ.get("GALLERY_COOKIE_SECURE"):
        result["secureCookie"] = {"source": "environment", "effective": "restart"}
    return result


def serialize(item):
    cookie_override = os.environ.get("GALLERY_COOKIE_SECURE")
    saved = values(item)
    effective = {**saved,
                 "trustedProxyCidrs": request.environ.get("gallery.effective_proxy_cidrs", saved["trustedProxyCidrs"])
                 if request.environ.get("gallery.proxy_networks_from_environment") else saved["trustedProxyCidrs"],
                 "secureCookie": cookie_override.lower() == "true" if cookie_override else item.secure_cookie}
    single_limit, batch_limit, proxy_limit = request_limits(db.session)
    return {"version": item.version, "values": saved, "effectiveValues": effective,
            "fieldState": field_state(),
            "diagnostics": {"currentHost": request.host, "scheme": request.scheme,
                            "remoteAddress": request.remote_addr,
                            "tcpPeer": request.environ.get("gallery.tcp_peer", request.remote_addr),
                            "trustedProxy": bool(request.environ.get("gallery.trusted_proxy")),
                            "secureCookieEffective":
                            cookie_override.lower() == "true" if cookie_override else
                            bool(item.secure_cookie and request.is_secure),
                            "applicationUploadRequestLimitBytes": single_limit,
                            "applicationBatchRequestLimitBytes": batch_limit,
                            "waitressRequestLimitBytes": 202 * 1024**2,
                            "externalProxyStatus": "not_detected",
                            "transportValuesSource": "generated_snippet_example",
                            "maxUploadBytesTransport": proxy_limit,
                            "clientBodyTimeoutSeconds": 60, "proxyReadTimeoutSeconds": 120}}


def save(session, data):
    if set(data) != {"version", "values"} or not isinstance(data["values"], dict) or set(data["values"]) != FIELDS:
        abort(400, description="请提供完整的反向代理设置和当前版本。")
    v = data["values"]
    if v["externalBaseUrl"] is not None:
        if not isinstance(v["externalBaseUrl"], str) or len(v["externalBaseUrl"]) > 2048:
            abort(400, description="外部网址无效。")
        try:
            parsed = urlsplit(v["externalBaseUrl"])
            hostname, port = parsed.hostname, parsed.port
        except ValueError:
            abort(400, description="外部网址无效。")
        if (any(ord(char) < 32 for char in v["externalBaseUrl"]) or
                parsed.scheme not in ("http", "https") or not valid_host(hostname) or
                parsed.username or parsed.password or parsed.path not in ("", "/") or
                parsed.query or parsed.fragment or (port is not None and port < 1)):
            abort(400, description="外部网址须为不带路径的 http(s) 地址。")
    hosts = v["allowedHosts"]
    if not isinstance(hosts, list) or not 1 <= len(hosts) <= 20 or any(not valid_host(x) for x in hosts):
        abort(400, description="请提供 1–20 个有效的 Host 名称。")
    if v["externalBaseUrl"] and urlsplit(v["externalBaseUrl"]).hostname not in hosts:
        abort(400, description="外部网址的 Host 须列入允许列表。")
    cidrs = v["trustedProxyCidrs"]
    if not isinstance(cidrs, list) or len(cidrs) > 20:
        abort(400, description="可信代理范围最多 20 个。")
    try:
        if any(not isinstance(x, str) or len(x) > 64 for x in cidrs):
            raise ValueError()
        normalized = [str(ipaddress.ip_network(x, strict=False)) for x in cidrs]
    except ValueError:
        abort(400, description="请使用有效的代理 IP／CIDR。")
    for field in ("forwardedFor", "forwardedProto", "forwardedHost"):
        if v[field] not in ("ignore", "one"):
            abort(400, description=f"{field} 策略无效。")
    for field in ("requireHttps", "secureCookie"):
        if type(v[field]) is not bool:
            abort(400, description=f"{field} 的值无效。")
    if (v["requireHttps"] or v["secureCookie"]) and (not v["externalBaseUrl"] or urlsplit(v["externalBaseUrl"]).scheme != "https"):
        abort(400, description="启用 HTTPS／Secure Cookie 前，请先填写 https 外部网址。")
    item = session.get(ProxySettings, 1, with_for_update=True, populate_existing=True)
    if type(data["version"]) is not int or data["version"] != item.version:
        abort(409, description="反向代理设置已被修改，请重新加载后再保存。")
    item.external_base_url = v["externalBaseUrl"].rstrip("/") if v["externalBaseUrl"] else None
    item.allowed_hosts, item.trusted_proxy_cidrs = list(dict.fromkeys(hosts)), list(dict.fromkeys(normalized))
    item.forwarded_for, item.forwarded_proto, item.forwarded_host = v["forwardedFor"], v["forwardedProto"], v["forwardedHost"]
    item.require_https, item.secure_cookie = v["requireHttps"], v["secureCookie"]
    item.version += 1
    session.flush()
    return serialize(item)


def snippets(item):
    base = item.external_base_url or "http://localhost:8787"
    parsed = urlsplit(base)
    host = parsed.hostname
    _, _, proxy_limit = request_limits(db.session)
    # Trust is enforced by the application against the proxy's TCP peer, never by Nginx real_ip.
    def locations(upstream):
        headers = ("        proxy_set_header Host $host;\n"
                   "        proxy_set_header X-Forwarded-For $remote_addr;\n"
                   "        proxy_set_header X-Forwarded-Proto $scheme;\n"
                   "        proxy_set_header X-Forwarded-Host \"\";\n"
                   "        proxy_set_header Forwarded \"\";\n"
                   "        proxy_http_version 1.1;\n"
                   "        proxy_set_header Connection \"\";\n"
                   "        proxy_cache off;\n")
        return (f"    client_max_body_size {proxy_limit};\n    client_body_timeout 60s;\n"
                f"    location /api/gallery/ {{\n        proxy_pass {upstream};\n"
                f"{headers}"
                "        proxy_request_buffering off;\n        proxy_buffering off;\n"
                "        proxy_next_upstream off;\n        proxy_send_timeout 120s;\n        proxy_read_timeout 120s;\n    }\n"
                "    location /api/ { return 404; }\n    location /data/ { return 404; }\n"
                f"    location / {{\n        proxy_pass {upstream};\n{headers}    }}")
    return {"nginx": f"# HTTP example; configure TLS at the public edge when required.\nserver {{\n    listen 80;\n    server_name {host};\n    if ($host != {host}) {{ return 444; }}\n{locations('http://127.0.0.1:8787')}\n}}",
            "openresty": f"# Native deployment: insert inside the existing TLS server for {host}.\n# Replace VM_PRIVATE_IP; allow only this gateway through the VM firewall.\n# Connect directly to the native application; do not chain the legacy container Nginx.\nif ($host != {host}) {{ return 444; }}\n{locations('http://REPLACE_VM_PRIVATE_IP:8787')}",
            "environment": "GALLERY_TRUSTED_PROXIES=" + ",".join(item.trusted_proxy_cidrs) + "\nGALLERY_COOKIE_SECURE=" + ("true" if item.secure_cookie else "false")}
