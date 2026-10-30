"""Explicit stop-write copy and verified media-root switch for development instances."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

from sqlalchemy.engine import make_url
from szurubooru import config

from config.paths import PROJECT_ROOT, SERVER_ROOT, instance_config, media_root


def _inside(path, parent):
    return path == parent or parent in path.parents


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _config_file():
    return instance_config() if instance_config().is_file() else SERVER_ROOT / "config.yaml"


def _dump_database(target):
    url = make_url(config.config["database"])
    pg_dump = shutil.which("pg_dump") or str(PROJECT_ROOT / ".runtime" / "postgres" / "pgsql" / "bin" / "pg_dump.exe")
    if not Path(pg_dump).is_file():
        raise RuntimeError("pg_dump is unavailable; install PostgreSQL client tools before migration")
    environment = os.environ.copy()
    if url.password is not None:
        environment["PGPASSWORD"] = url.password
    command = [pg_dump, "-Fc", "-f", str(target), "-h", url.host or "127.0.0.1",
               "-p", str(url.port or 5432), "-U", url.username or "gallery", "-d", url.database]
    completed = subprocess.run(command, env=environment, capture_output=True, text=True)
    if completed.returncode:
        raise RuntimeError("pg_dump failed; preserve the source and inspect PostgreSQL access")


def _write_config(path, target):
    content = path.read_text(encoding="utf-8-sig")
    if path == instance_config():
        settings = json.loads(content)
        settings["data_dir"] = str(target)
        replacement = json.dumps(settings, ensure_ascii=False, indent=2) + "\n"
    else:
        replacement, count = re.subn(r"(?m)^data_dir\s*:\s*.*$",
                                     "data_dir: " + json.dumps(str(target).replace("\\", "/")), content)
        if count != 1:
            raise RuntimeError("Legacy config must contain exactly one top-level data_dir line")
    temporary = path.with_name(path.name + ".migration-pending")
    try:
        temporary.write_text(replacement, encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def migrate(target_value, backup_value, *, execute=False, confirm_stopped=False):
    source = media_root().resolve()
    target = Path(target_value).expanduser().resolve()
    backup = Path(backup_value).expanduser().resolve()
    if not source.is_dir():
        raise RuntimeError("Configured media source directory does not exist")
    if any((_inside(target, source), _inside(source, target), _inside(backup, source),
            _inside(source, backup), _inside(backup, target), _inside(target, backup))):
        raise RuntimeError("Source, target and backup directories must be separate")
    if target.exists() or backup.exists():
        raise RuntimeError("Target and backup directories must not already exist")
    if not target.parent.is_dir() or not backup.parent.is_dir():
        raise RuntimeError("Target and backup parent directories must already exist")
    files = sorted(path for path in source.rglob("*") if path.is_file())
    if not files:
        raise RuntimeError("Media source is empty; refusing to switch paths")
    if any(path.is_symlink() for path in files):
        raise RuntimeError("Media source contains symlinks; resolve them before migration")
    size = sum(path.stat().st_size for path in files)
    reserve = 512 * 1024 * 1024
    if target.anchor == backup.anchor and shutil.disk_usage(target.parent).free < 2 * size + reserve:
        raise RuntimeError("Target drive lacks space for media copy, backup archive and reserve")
    if shutil.disk_usage(target.parent).free < size + reserve:
        raise RuntimeError("Target lacks space for a verified copy and reserve")
    if shutil.disk_usage(backup.parent).free < size + reserve:
        raise RuntimeError("Backup destination lacks space for media archive and reserve")
    plan = {"source": str(source), "target": str(target), "backup": str(backup),
            "fileCount": len(files), "totalBytes": size}
    if not execute:
        return plan
    if not confirm_stopped:
        raise RuntimeError("Stop Web and worker, then repeat with --confirm-stopped")
    config_file = _config_file()
    backup.mkdir()
    shutil.copy2(config_file, backup / config_file.name)
    _dump_database(backup / "database.dump")
    entries = []
    with tarfile.open(backup / "media.tar", "w") as archive:
        for path in files:
            relative = path.relative_to(source)
            entries.append({"key": relative.as_posix(), "bytes": path.stat().st_size,
                            "sha256": _hash(path)})
            archive.add(path, arcname=relative.as_posix(), recursive=False)
    with tarfile.open(backup / "media.tar", "r") as archive:
        for entry in entries:
            member = archive.extractfile(entry["key"])
            if member is None:
                raise RuntimeError("Backup archive is incomplete; configuration remains unchanged")
            digest = hashlib.sha256()
            with member:
                while block := member.read(1024 * 1024):
                    digest.update(block)
            if digest.hexdigest() != entry["sha256"]:
                raise RuntimeError("Backup archive verification failed; configuration remains unchanged")
    target.mkdir()
    for entry in entries:
        destination = target / entry["key"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / entry["key"], destination)
        if destination.stat().st_size != entry["bytes"] or _hash(destination) != entry["sha256"]:
            raise RuntimeError("Copy verification failed; configuration still points to the original media root")
    manifest = {**plan, "files": entries, "configBackupSha256": _hash(backup / config_file.name),
                "databaseDumpSha256": _hash(backup / "database.dump"),
                "mediaArchiveSha256": _hash(backup / "media.tar"), "state": "copied_verified"}
    (backup / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_config(config_file, target)
    manifest["state"] = "switched"
    (backup / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan
