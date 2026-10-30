"""Restore a verified backup into a new local instance and an empty database."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

import sqlalchemy as sa
import yaml


class RestoreError(Exception):
    pass


def _sha256(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def _archive_members(path):
    with tarfile.open(path, 'r:*') as archive:
        seen = set()
        for entry in archive:
            name = entry.name
            pure = PurePosixPath(name)
            if ('\\' in name or ':' in name or pure.is_absolute() or '..' in pure.parts
                    or not (entry.isfile() or entry.isdir())):
                raise RestoreError('Media archive contains an unsafe path or link.')
            if entry.isfile():
                if not pure.parts or str(pure) in seen:
                    raise RestoreError('Media archive contains an invalid or duplicate file.')
                seen.add(str(pure))
        return len(seen)


def _empty_database(url):
    engine = sa.create_engine(url, connect_args={'connect_timeout': 5})
    try:
        with engine.connect() as connection:
            count = connection.scalar(sa.text("""
                SELECT count(*) FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema'
                  AND c.relkind IN ('r','p','v','m','S','f')
            """))
            schemas = connection.scalar(sa.text("""
                SELECT count(*) FROM pg_catalog.pg_namespace
                WHERE nspname NOT LIKE 'pg_%' AND nspname NOT IN ('public','information_schema')
            """))
            extensions = connection.scalar(sa.text("SELECT count(*) FROM pg_extension WHERE extname <> 'plpgsql'"))
            clients = connection.scalar(sa.text("""
                SELECT count(*) FROM pg_stat_activity
                WHERE datname=current_database() AND pid <> pg_backend_pid()
            """))
            if count or schemas or extensions or clients:
                raise RestoreError('Target database is not empty or is in use.')
    finally:
        engine.dispose()


def _protect_directory(path):
    if os.name != 'nt':
        path.chmod(0o700)
        return
    user = os.environ.get('USERNAME')
    if not user:
        raise RestoreError('Cannot determine the account for the restored instance ACL.')
    result = subprocess.run(['icacls', str(path), '/inheritance:r', '/grant:r',
                             f'{user}:(OI)(CI)(F)', '*S-1-5-18:(OI)(CI)(F)'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RestoreError('Could not restrict the restored instance directory ACL.')


def preflight(backup, target, database_url, pg_restore):
    try:
        backup = Path(backup).resolve(strict=True)
    except OSError:
        raise RestoreError('Backup directory is unavailable.') from None
    target = Path(target).expanduser()
    if not target.is_absolute():
        raise RestoreError('Target instance must be an absolute path.')
    target = target.resolve()
    if target.exists() or not target.parent.is_dir():
        raise RestoreError('Target instance must not exist and its parent must exist.')
    if target.is_relative_to(backup) or backup.is_relative_to(target):
        raise RestoreError('Target instance must be separate from the backup.')
    manifest_path = backup / 'manifest.json'
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
        files = manifest['files']
        if not isinstance(files, dict):
            raise RestoreError('Backup manifest file list is invalid.')
        required = {'database.dump'}
        archives = [name for name in ('storage.tar.gz', 'media.tar') if name in files]
        configs = [name for name in ('gallery.yaml', 'legacy-config.yaml', 'config.yaml') if name in files]
        if len(archives) != 1 or len(configs) != 1:
            raise RestoreError('Backup needs exactly one declared media archive and configuration.')
        required.update((archives[0], configs[0]))
        if not required.issubset(files):
            raise RestoreError('Backup manifest is missing a required component.')
        for name, entry in files.items():
            if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,120}', name):
                raise RestoreError('Backup manifest contains an invalid component name.')
            path = backup / name
            if path.is_symlink() or not path.is_file() or path.stat().st_size != entry['bytes']:
                raise RestoreError(f'Backup component missing or size mismatch: {name}.')
            if _sha256(path) != entry['sha256'].lower():
                raise RestoreError(f'Backup component SHA-256 mismatch: {name}.')
        settings = yaml.safe_load((backup / configs[0]).read_text(encoding='utf-8-sig'))
        if not isinstance(settings, dict) or not settings.get('secret') or not settings.get('database'):
            raise RestoreError('Backup configuration is incomplete.')
        source_url = sa.engine.make_url(settings['database'])
        url = sa.engine.make_url(database_url)
        if (url.host not in ('127.0.0.1', 'localhost', '::1') or not url.database or not url.username
                or url.query):
            raise RestoreError('Target must be an explicit local PostgreSQL database without URL options.')
        if url.get_backend_name() != 'postgresql' or url.database in ('postgres', 'template0', 'template1', source_url.database):
            raise RestoreError('Target database must differ from the source and system databases.')
        source_root = Path(settings.get('data_dir', ''))
        if source_root.is_absolute():
            source_root = source_root.resolve()
            if target == source_root or target.is_relative_to(source_root) or source_root.is_relative_to(target):
                raise RestoreError('Target instance overlaps the source media directory.')
        # Debian/Ubuntu pg_restore is a pg_wrapper symlink. Resolving it changes
        # argv[0] to pg_wrapper, which can no longer select the PostgreSQL tool.
        restore_bin = Path(pg_restore).expanduser().absolute()
        if not restore_bin.is_file():
            raise RestoreError('PostgreSQL pg_restore is unavailable.')
        listed = subprocess.run([str(restore_bin), '--list', str(backup / 'database.dump')],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if listed.returncode:
            raise RestoreError('Database dump could not be listed by pg_restore.')
        archive_count = _archive_members(backup / archives[0])
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, yaml.YAMLError) as error:
        raise RestoreError(f'Backup preflight failed: {type(error).__name__}.') from None
    try:
        _empty_database(url)
    except sa.exc.SQLAlchemyError as error:
        raise RestoreError(f'Target database is unavailable: {type(error).__name__}.') from None
    return {'backup': backup, 'target': target, 'url': url, 'settings': settings,
            'archive': backup / archives[0], 'dump': backup / 'database.dump',
            'pg_restore': restore_bin, 'archiveFileCount': archive_count, 'components': sorted(files)}


def restore(plan):
    # Repeat the checks immediately before any writes; never clean an existing target.
    plan = preflight(plan['backup'], plan['target'], plan['url'].render_as_string(hide_password=False), plan['pg_restore'])
    root, url = plan['target'], plan['url']
    root.mkdir()
    _protect_directory(root)
    for name in ('config', 'storage', 'cache', 'tmp', 'logs', 'models', 'backups'):
        (root / name).mkdir()
    try:
        _protect_directory(root / 'config')
        with tarfile.open(plan['archive'], 'r:*') as archive:
            archive.extractall(root / 'storage', filter='data')
        env = os.environ.copy()
        if url.password is not None:
            env['PGPASSWORD'] = url.password
        command = [str(plan['pg_restore']), '--exit-on-error', '--single-transaction', '--no-owner', '--no-acl', '-w',
                   '-h', url.host, '-p', str(url.port or 5432), '-U', url.username, '-d', url.database, str(plan['dump'])]
        result = subprocess.run(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                check=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise RestoreError(f'pg_restore failed (exit {result.returncode}); preserve the target for inspection.')
        settings = dict(plan['settings'])
        settings.update(database=url.render_as_string(hide_password=False), database_mode='Existing',
                        database_name=url.database, database_port=url.port or 5432,
                        data_dir=str(root / 'storage'), gallery_managed_database=True,
                        gallery_s3_offline=True)
        (root / 'config' / 'gallery.yaml').write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    except (OSError, tarfile.TarError) as error:
        raise RestoreError(f'Restore failed ({type(error).__name__}); preserve the target for inspection.') from None
    return {'instance': str(root), 'database': url.database, 'archiveFileCount': plan['archiveFileCount']}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Preflight or restore a backup into an empty local target')
    parser.add_argument('--backup', required=True)
    parser.add_argument('--target-instance', required=True)
    parser.add_argument('--pg-restore', required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-empty-target', action='store_true')
    args = parser.parse_args(argv)
    database_url = os.environ.get('GALLERY_RESTORE_DATABASE_URL')
    if not database_url:
        parser.error('Set GALLERY_RESTORE_DATABASE_URL in the environment; do not put it in the command line.')
    try:
        plan = preflight(args.backup, args.target_instance, database_url, args.pg_restore)
        if args.execute:
            if not args.confirm_empty_target:
                raise RestoreError('Execution requires --confirm-empty-target.')
            result = restore(plan)
        else:
            result = {'mode': 'preflight', 'instance': str(plan['target']), 'database': plan['url'].database,
                      'components': plan['components'], 'archiveFileCount': plan['archiveFileCount']}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except RestoreError as error:
        raise SystemExit(str(error)) from None
