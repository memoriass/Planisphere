"""Public site image files; DB binary columns remain a legacy read fallback."""
import hashlib
import os
from pathlib import Path
from uuid import uuid4

from flask import abort
from szurubooru import config

from config.paths import media_root


SUFFIX = {"background": ".webp", "logo": ".webp", "favicon": ".png"}


def asset_path(kind, digest):
    return media_root() / "site-assets" / f"{kind}-{digest}{SUFFIX[kind]}"


def store(kind, digest, data):
    if config.config.get("gallery_site_asset_storage") != "file":
        return False
    path = asset_path(kind, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise OSError("Existing site asset digest mismatch")
        return True
    temporary = path.with_name(f".{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return True


def read(kind, digest, legacy_data):
    if legacy_data is not None:
        return legacy_data
    path = asset_path(kind, digest)
    try:
        data = path.read_bytes()
    except OSError:
        abort(503, description="站点资源暂时不可读取。")
    if hashlib.sha256(data).hexdigest() != digest:
        abort(503, description="站点资源校验失败。")
    return data
