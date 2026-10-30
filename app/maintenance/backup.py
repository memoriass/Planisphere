"""Consistent offline native backup compatible with restore.py's manifest."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from uuid import uuid4

import sqlalchemy as sa
import yaml


def backup(settings, destination, pg_dump):
    source = Path(settings['data_dir']).resolve(strict=True)
    destination = Path(destination).expanduser().resolve()
    if not source.is_dir() or destination.is_relative_to(source):
        raise ValueError('Backup destination must be outside media storage.')
    url = sa.engine.make_url(settings['database'])
    if url.get_backend_name() != 'postgresql' or url.query or not url.host or not url.username or not url.database:
        raise ValueError('This backup supports explicit PostgreSQL URLs without query options.')
    binary = shutil.which(pg_dump)
    if not binary:
        raise ValueError('Matching PostgreSQL pg_dump is required.')
    # Preserve failed backups for diagnosis; only a complete backup gets a manifest.
    folder = destination / ('gallery-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8])
    folder.mkdir(mode=0o700, parents=True)
    env = os.environ.copy()
    env['PGPASSWORD'] = url.password or ''
    result = subprocess.run([binary, '-w', '-h', url.host, '-p', str(url.port or 5432),
                             '-U', url.username, '-d', url.database, '-F', 'c',
                             '-f', str(folder / 'database.dump')], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError('pg_dump failed; incomplete backup retained without a manifest. Check tool/server versions and connection.')
    with tarfile.open(folder / 'storage.tar.gz', 'w:gz') as archive:
        for path in sorted(source.rglob('*')):
            if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
                raise ValueError('Media archive cannot contain links.')
            if path.is_file():
                archive.add(path, arcname=path.relative_to(source).as_posix(), recursive=False)
    config = dict(settings)
    config['database'] = url.render_as_string(hide_password=False)
    (folder / 'gallery.yaml').write_text(yaml.safe_dump(config, allow_unicode=True), encoding='utf-8')
    files = {}
    for name in ('database.dump', 'storage.tar.gz', 'gallery.yaml'):
        path = folder / name
        path.chmod(0o600)
        with path.open('rb') as handle:
            digest = hashlib.file_digest(handle, 'sha256').hexdigest()
        files[name] = {'bytes': path.stat().st_size, 'sha256': digest}
    (folder / 'manifest.json').write_text(json.dumps({
        'createdAt': datetime.now(timezone.utc).isoformat(), 'databaseName': url.database,
        'mediaRoot': str(source), 'files': files,
        'excludes': ['remote S3 objects', 'models', 'temporary cutouts', 'cache', 'logs'],
    }, indent=2), encoding='utf-8')
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', required=True)
    parser.add_argument('--pg-dump', default='pg_dump')
    parser.add_argument('--confirm-stopped', action='store_true')
    args = parser.parse_args()
    if not args.confirm_stopped:
        parser.error('Stop every writer and worker, then supply --confirm-stopped. No backup was created.')
    import config.runtime  # Load the selected instance, including environment overrides.
    from szurubooru import config as runtime
    try:
        result = backup(runtime.config, args.destination, args.pg_dump)
    except (ValueError, RuntimeError, OSError):
        raise SystemExit('Backup failed. Check source paths, database/tool configuration and destination; incomplete files are retained.') from None
    print(f'Backup complete: {result}. Remote objects and temporary results are not included.')


if __name__ == '__main__':
    main()
