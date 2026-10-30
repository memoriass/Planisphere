"""Deployment boundaries; only temporary files and the dedicated test database."""
import json
from pathlib import Path

import pytest

from app.maintenance.installation import configure_instance
from config.validation import validate_secret
from config.import_roots import require_import_root
from app.maintenance import directory_import_worker as worker
from test_flow import album, API


def test_missing_wd_model_blocks_policy_activation(owner, tmp_path, monkeypatch):
    from app.metadata import local_tagger
    monkeypatch.setattr(local_tagger, 'model_dir', lambda: tmp_path / 'missing-model')
    assert local_tagger.status()['status'] == 'unavailable'
    root = album(owner)
    url = API + '/admin/local-tags'
    current = owner.get(url).json
    draft = {**current['draft'], 'scope': {'albums': [
        {'albumId': root['id'], 'includeDescendants': False}]}}
    saved = owner.patch(url, json={'version': current['version'], 'draft': draft})
    assert saved.status_code == 200
    assert owner.post(url + '/activation-preview', json={
        'version': saved.json['version']}).status_code == 409


@pytest.mark.parametrize('value', [None, '', 'change', 'REPLACE_WITH_A_RANDOM_LOCAL_SECRET', 'x' * 48])
def test_placeholder_secret_is_refused_without_echo(value):
    with pytest.raises(RuntimeError) as error:
        validate_secret(value)
    assert 'original secret' in str(error.value)
    if value and value != 'change':
        assert value not in str(error.value)


def test_new_configuration_is_private_and_never_rotated(tmp_path):
    import os
    root = tmp_path / 'new-instance'
    path = configure_instance(root, 'postgresql://user:dummy@127.0.0.1/gallery_test_native')
    original = path.read_bytes()
    config = json.loads(original)
    validate_secret(config['secret'])
    assert config['gallery_import_roots'] == [str(root / 'imports')]
    if os.name != 'nt':
        assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError):
        configure_instance(root, config['database'])
    assert path.read_bytes() == original


def test_import_roots_are_explicit_and_revocation_stops_confirmed_job(owner, tmp_path_factory, monkeypatch):
    source = tmp_path_factory.mktemp('approved-import')
    outside = tmp_path_factory.mktemp('other-import')
    monkeypatch.setenv('GALLERY_IMPORT_ROOTS', json.dumps([str(source)]))
    assert require_import_root(source) == source.resolve()
    with pytest.raises(ValueError):
        require_import_root(outside)
    target = album(owner, 'isolated import policy')
    (source / 'nested').mkdir()
    response = owner.post(API + '/admin/directory-imports/preview', json={
        'source': str(source), 'parentId': target['id'], 'visibility': 'private', 'duplicatePolicy': 'keep'})
    assert response.status_code == 201, response.json
    job = response.json['id']
    assert owner.post(f'{API}/admin/directory-imports/{job}/confirm', json={
        'confirm': True, 'visibility': 'private'}).status_code == 200
    monkeypatch.setenv('GALLERY_IMPORT_ROOTS', '[]')
    assert worker.run_one()
    assert owner.get(f'{API}/admin/directory-imports/{job}').json['status'] == 'failed'


def test_import_rejects_link_ancestor_and_invalid_config(tmp_path, monkeypatch):
    root = tmp_path / 'allowed'
    root.mkdir()
    monkeypatch.setenv('GALLERY_IMPORT_ROOTS', 'not-json')
    with pytest.raises(ValueError):
        require_import_root(root)
    monkeypatch.setenv('GALLERY_IMPORT_ROOTS', json.dumps([str(root)]))
    link = tmp_path / 'link'
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip('symlink creation unavailable')
    with pytest.raises(ValueError):
        require_import_root(link)


def test_missing_import_root_does_not_disable_another_allowed_root(tmp_path, monkeypatch):
    valid = tmp_path / 'valid'
    valid.mkdir()
    monkeypatch.setenv('GALLERY_IMPORT_ROOTS', json.dumps([str(tmp_path / 'missing'), str(valid)]))
    assert require_import_root(valid) == valid


def test_release_never_overwrites_existing_checksum(tmp_path):
    import subprocess
    import sys
    target = tmp_path / 'release.tar.gz'
    checksum = target.with_suffix('.gz.sha256')
    checksum.write_text('existing checksum', encoding='ascii')
    script = Path(__file__).resolve().parents[1] / 'scripts/gallery-release.py'
    result = subprocess.run([sys.executable, str(script), '--output', str(target)], capture_output=True)
    assert result.returncode != 0
    assert checksum.read_text() == 'existing checksum'
    assert not target.exists()
