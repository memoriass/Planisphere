"""Restore preflight must reject unsafe targets before making any changes."""
import hashlib
import json
import os
import subprocess
import shutil
import tarfile
from io import BytesIO
from pathlib import Path

import pytest
import sqlalchemy as sa

from app.maintenance.restore import RestoreError, _protect_directory, preflight
from app.storage import storage
from szurubooru import config, db
from test_flow import album


def backup_fixture(tmp_path):
    backup = tmp_path / 'backup'
    backup.mkdir()
    binary = Path(__file__).resolve().parents[1] / '.runtime/postgres/pgsql/bin'
    dump = Path(shutil.which('pg_dump') or binary / 'pg_dump.exe')
    restore = Path(shutil.which('pg_restore') or binary / 'pg_restore.exe')
    if not dump.exists() or not restore.exists():
        pytest.skip('local PostgreSQL tools unavailable')
    url = db._engine.url
    env = os.environ.copy()
    env['PGPASSWORD'] = url.password or ''
    result = subprocess.run([str(dump), '-w', '-h', url.host, '-p', str(url.port or 5432), '-U', url.username,
                             '-d', url.database, '-F', 'c', '-f', str(backup / 'database.dump')],
                            env=env, capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    assert result.returncode == 0
    with tarfile.open(backup / 'media.tar', 'w') as archive:
        data = b'synthetic original'
        member = tarfile.TarInfo('originals/example')
        member.size = len(data)
        archive.addfile(member, BytesIO(data))
    (backup / 'config.yaml').write_text(json.dumps({'database':
        'postgresql://example:example@127.0.0.1:55439/gallery_poc', 'secret': 'fixture',
        'data_dir': str(tmp_path / 'source-media')}), encoding='utf-8')
    files = {}
    for name in ('database.dump', 'media.tar', 'config.yaml'):
        path = backup / name
        files[name] = {'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    (backup / 'manifest.json').write_text(json.dumps({'files': files}), encoding='utf-8')
    return backup, restore


def test_preflight_rejects_existing_target_and_nonempty_database(owner, tmp_path):
    root = album(owner, 'sentinel')
    backup, binary = backup_fixture(tmp_path)
    existing = tmp_path / 'existing-target'
    existing.mkdir()
    (existing / 'keep.txt').write_text('unchanged')
    url = db._engine.url.render_as_string(hide_password=False)
    with pytest.raises(RestoreError, match='must not exist'):
        preflight(backup, existing, url, binary)
    assert (existing / 'keep.txt').read_text() == 'unchanged'
    with pytest.raises(RestoreError, match='not empty'):
        preflight(backup, tmp_path / 'new-target', url, binary)
    assert not (tmp_path / 'new-target').exists()
    assert db.session.scalar(sa.text('select count(*) from gallery_album where id=:id'), {'id': root['id']}) == 1


@pytest.mark.parametrize('problem', ['hash', 'missing', 'unsafe'])
def test_invalid_backup_rejected_before_database_or_filesystem_changes(owner, tmp_path, problem):
    backup, binary = backup_fixture(tmp_path)
    manifest_path = backup / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if problem == 'hash':
        manifest['files']['database.dump']['sha256'] = '0' * 64
    elif problem == 'missing':
        manifest['files']['missing.bin'] = {'bytes': 1, 'sha256': '0' * 64}
    else:
        with tarfile.open(backup / 'media.tar', 'w') as archive:
            entry = tarfile.TarInfo('../escape.png')
            entry.size = 1
            archive.addfile(entry, BytesIO(b'x'))
        data = (backup / 'media.tar').read_bytes()
        manifest['files']['media.tar'] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
    target = tmp_path / 'new-target'
    with pytest.raises(RestoreError):
        preflight(backup, target, db._engine.url.render_as_string(hide_password=False), binary)
    assert not target.exists()


def test_restored_s3_offline_mode_never_creates_network_client(app, monkeypatch):
    from werkzeug.exceptions import ServiceUnavailable
    monkeypatch.setitem(config.config, 'gallery_s3_offline', True)
    invoked = []
    monkeypatch.setattr(storage.boto3, 'client', lambda *args, **kwargs: invoked.append(True))
    with pytest.raises(ServiceUnavailable):
        storage.client({})
    assert not invoked


def test_new_restore_directory_remains_writable_after_restricting_acl(tmp_path):
    directory = tmp_path / 'new-private-instance'
    directory.mkdir()
    _protect_directory(directory)
    (directory / 'check.txt').write_text('owned', encoding='utf-8')
    assert (directory / 'check.txt').read_text(encoding='utf-8') == 'owned'
