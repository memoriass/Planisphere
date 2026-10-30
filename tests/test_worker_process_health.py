"""Opt-in native process test; uses the dedicated test DB and takes about a minute."""
import json
import multiprocessing as mp
import os
import time
from pathlib import Path

import pytest


def _worker(group, stop):
    import config.runtime  # Load the isolated config before the shared DB engine.
    from workers.runner import run
    run(group, stop_event=stop)


@pytest.mark.skipif(os.environ.get('GALLERY_PROCESS_HEALTH_TEST') != '1', reason='explicit native process test')
def test_one_group_stops_without_masking_other_workers(app, owner, monkeypatch):
    from config.paths import resource_dirs
    from szurubooru import db

    instance = Path(os.environ['GALLERY_INSTANCE_ROOT'])
    config_dir = instance / 'config'
    config_dir.mkdir(parents=True, exist_ok=True)
    storage = instance / 'storage'
    storage.mkdir(exist_ok=True)
    (config_dir / 'gallery.yaml').write_text(json.dumps({
        'database': db._engine.url.render_as_string(hide_password=False),
        'data_dir': str(storage), 'secret': 'isolated-process-test-secret',
        'database_mode': 'Existing', 'gallery_managed_database': True}), encoding='utf-8')
    project = Path(__file__).resolve().parents[1]
    monkeypatch.setenv('PYTHONPATH', os.pathsep.join((str(project), str(project / 'server'), str(project / 'tests'))))
    context = mp.get_context('spawn')
    processes = {}

    def start(group):
        stop = context.Event()
        process = context.Process(target=_worker, args=(group, stop))
        process.start()
        processes[group] = (process, stop)
        return process

    def queue_status():
        response = owner.get('/api/gallery/admin/resources')
        assert response.status_code == 200
        return {item['id']: item for item in response.json['queues']['items']}

    try:
        for group in ('general', 'metadata', 'local-tags'):
            start(group)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if any(process.exitcode is not None for process, _ in processes.values()):
                pytest.fail('worker process exited before becoming ready')
            states = queue_status()
            if all(states[name]['status'] == 'ready' for name in ('thumbnail', 'metadata', 'local_tags')):
                break
            time.sleep(.25)
        else:
            pytest.fail('separate worker groups did not become ready')
        cache = resource_dirs()['cache']
        stamp = (cache / 'worker-heartbeat-metadata').stat().st_mtime
        process, stop = processes['metadata']
        stop.set()
        process.join(10)
        assert not process.is_alive() and process.exitcode == 0
        print('\nMetadata worker stopped normally; waiting for the actual 60-second expiry.', flush=True)
        while time.time() - stamp <= 61:
            time.sleep(1)
        states = queue_status()
        assert states['metadata']['status'] == 'stale'
        assert states['thumbnail']['status'] == states['local_tags']['status'] == 'ready'
        restarted = time.monotonic()
        start('metadata')
        deadline = restarted + 30
        while time.monotonic() < deadline:
            if queue_status()['metadata']['status'] == 'ready':
                break
            time.sleep(.25)
        else:
            pytest.fail('metadata heartbeat did not recover after restart')
        print(f'Metadata heartbeat recovered in {time.monotonic() - restarted:.2f}s; other groups remained ready.', flush=True)
    finally:
        for process, stop in processes.values():
            stop.set()
        for process, _ in processes.values():
            process.join(10)
            assert not process.is_alive(), 'test worker did not stop normally'
