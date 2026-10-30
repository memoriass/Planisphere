"""Read-only, secret-free instance resource status."""
import os
import shutil
from datetime import datetime, timedelta, timezone
import sqlalchemy as sa

from .paths import instance_root, media_root, model_dir, resource_dirs


def folder(path, include_path=False):
    present = path.is_dir()
    writable = present and os.access(path, os.W_OK)
    result = {"status": "ready" if writable else "missing" if not present else "not_writable"}
    if include_path:
        result["path"] = str(path)
        if present:
            result["freeBytes"] = shutil.disk_usage(path).free
    return result


def resources(include_paths=False):
    from app.metadata.local_tagger import MODEL_REVISION
    directory = resource_dirs()
    model = model_dir(MODEL_REVISION)
    model_present = (model / "model.onnx").is_file() and (model / "selected_tags.csv").is_file()
    worker_state = "unknown"
    try:
        stamp = datetime.fromtimestamp((directory["cache"] / "worker-heartbeat").stat().st_mtime, timezone.utc)
        if datetime.now(timezone.utc) - stamp <= timedelta(seconds=60):
            worker_state = "ready"
        else:
            worker_state = "stopped"
    except (OSError, ValueError):
        worker_state = "stopped"
    result = {"database": {"status": "ready"}, "web": {"status": "ready"},
              "worker": {"status": worker_state},
              "storage": folder(media_root(), include_paths),
              "model": {"status": "files_present" if model_present else "missing"}}
    if include_paths:
        from szurubooru import db
        from .queue_diagnostics import queue_health
        try:
            result["queues"] = queue_health(db.session)
        except sa.exc.SQLAlchemyError as error:
            db.session.rollback()
            result["queues"] = {"status": "unavailable", "errorType": type(error).__name__}
        result["instance"] = folder(instance_root(), True)
        result["model"]["path"] = str(model)
        result["directories"] = {name: folder(path, True) for name, path in directory.items()
                                  if name not in ("venv", "pgdata")}
    return result


def doctor(engine):
    from database.migrations import VERSION
    result = resources(include_paths=True)
    try:
        with engine.connect() as connection:
            if not sa.inspect(connection).has_table("gallery_schema_version"):
                result["database"] = {"status": "not_initialized"}
            else:
                version = connection.scalar(sa.text("SELECT max(version) FROM gallery_schema_version"))
                result["database"] = {"status": "ready" if version == VERSION else "upgrade_required",
                                      "version": version, "expectedVersion": VERSION}
    except sa.exc.SQLAlchemyError as error:
        result["database"] = {"status": "unavailable", "errorType": type(error).__name__}
    return result
