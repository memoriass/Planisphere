"""Stable media object keys shared by local storage and S3.

New keys are relative to the configured media root. Bare 32-character IDs are
the pre-v35 layout and remain readable without rewriting historical rows.
"""
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


LEGACY_ID = re.compile(r"[0-9a-f]{32}\Z")
EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "AVIF": "avif"}


def _safe(key, prefix):
    path = PurePosixPath(key)
    if (not key.startswith(prefix + "/") or "\\" in key or ":" in key or
            any(part in ("", ".", "..") for part in key.split("/")) or path.is_absolute()):
        raise ValueError("Invalid media storage key")
    return key


def original_key(identifier):
    if LEGACY_ID.fullmatch(identifier):
        return f"originals/{identifier[:2]}/{identifier}"
    return _safe(identifier, "originals")


def variant_key(identifier, name):
    if name not in ("thumb", "preview", "animation"):
        raise ValueError("Invalid media variant")
    if LEGACY_ID.fullmatch(identifier):
        return f"variants/{identifier}/{name}.webp"
    return f"{_safe(identifier, 'variants')}/{name}.webp"


def original_path(root, identifier):
    return Path(root) / PurePosixPath(original_key(identifier))


def variant_path(root, identifier, name):
    return Path(root) / PurePosixPath(variant_key(identifier, name))


def new_original_key(owner_id, resource_id, format_name, created_at=None):
    timestamp = created_at or datetime.now(timezone.utc)
    extension = EXTENSIONS[format_name]
    return (f"originals/{int(owner_id)}/{timestamp:%Y}/{timestamp:%m}/"
            f"{resource_id[:2]}/{resource_id}.{extension}")


def new_variant_prefix(media_id, claim):
    return f"variants/{int(media_id)}/v1/{claim}"
