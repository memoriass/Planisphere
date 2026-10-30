"""Native PostgreSQL and disk-backed worker queue recovery probe."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from math import ceil
from statistics import median
from threading import Event, Thread
from time import monotonic, perf_counter

from PIL import Image
import requests
from waitress import create_server

from szurubooru import config, db
from database.models import Media
from workers.runner import run_one
from test_flow import API, album, upload


def test_worker_queue_throughput_and_failure_recovery(owner):
    root = album(owner)
    media_ids = [upload(owner, root['id'])['id'] for _ in range(30)]
    item = db.session.get(Media, media_ids[0])
    from app.storage.keys import original_path
    source = original_path(config.config['data_dir'], item.storage_key)
    original = source.read_bytes()
    source.write_bytes(b'corrupt image')
    db.session.remove()

    elapsed = []
    for _ in media_ids:
        started = perf_counter()
        assert run_one(config.config['data_dir'])
        elapsed.append(perf_counter() - started)
    assert not run_one(config.config['data_dir'])
    statuses = dict(db.session.query(Media.post_id, Media.status)
                    .filter(Media.post_id.in_(media_ids)).all())
    assert statuses[media_ids[0]] == 'failed'
    assert all(statuses[media_id] == 'ready' for media_id in media_ids[1:])

    source.write_bytes(original)
    assert owner.post(f'{API}/media/{media_ids[0]}/retry').json['status'] == 'pending'
    assert run_one(config.config['data_dir'])
    assert owner.get(f'{API}/media/{media_ids[0]}/thumb').status_code == 200
    assert db.session.get(Media, media_ids[0]).attempts == 2
    durations = sorted(elapsed)
    print(f'\n30 native worker claims: ready=29 failed=1; '
          f'elapsed={sum(elapsed):.2f}s; rate={29/sum(elapsed):.2f} ready/s; '
          f'per-item median={median(elapsed)*1000:.1f}ms; '
          f'p95={durations[ceil(.95 * len(durations))-1]*1000:.1f}ms; '
          'repaired item ready after retry')


def test_small_real_import_and_thumbnails_during_http_reads(app, owner):
    public = album(owner, 'mixed-load public', visibility='public')
    upload(owner, public['id'])
    assert run_one(config.config['data_dir'])
    target = album(owner, 'mixed-load uploads', visibility='public')
    server = create_server(app, host='127.0.0.1', port=0, threads=4)
    server_thread = Thread(target=server.run, daemon=True)
    server_thread.start()
    base = f'http://127.0.0.1:{server.effective_port}'
    start, import_started, producer_done = Event(), Event(), Event()
    uploaded, processed, timings = [], [], []
    write_intervals, worker_intervals, read_intervals = [], [], []

    def producer():
        browser = requests.Session()
        try:
            csrf = browser.get(base + API + '/session', timeout=10).json()['csrf']
            headers = {'X-CSRF-Token': csrf}
            login = browser.post(base + API + '/login', json={'name': 'owner', 'password': 'testing-password'},
                                 headers=headers, timeout=10)
            assert login.status_code == 200
            start.wait()
            for index in range(12):
                kind = ('JPEG', 'PNG', 'GIF')[index % 3]
                image = Image.new('RGBA' if kind == 'PNG' else 'RGB', (900, 600),
                                  (40, 120, 180, 120) if kind == 'PNG' else (40 + index * 8, 120, 180))
                data = BytesIO()
                if kind == 'GIF':
                    second = Image.new('RGB', (900, 600), (180, 80 + index * 5, 50))
                    image.save(data, kind, save_all=True, append_images=[second], duration=[120, 200], loop=0)
                else:
                    image.save(data, kind)
                extension = {'JPEG': 'jpg', 'PNG': 'png', 'GIF': 'gif'}[kind]
                began = perf_counter()
                import_started.set()
                response = browser.post(f'{base}{API}/albums/{target["id"]}/media',
                    files={'file': (f'fixture-{index}.{extension}', data.getvalue())},
                    data={'duplicateAction': 'keep'}, headers=headers, timeout=30)
                write_intervals.append((began, perf_counter()))
                assert response.status_code == 201, response.text
                uploaded.append(response.json()['id'])
        finally:
            browser.close()
            producer_done.set()

    def worker():
        start.wait()
        deadline = monotonic() + 45
        try:
            while monotonic() < deadline:
                began = perf_counter()
                if run_one(config.config['data_dir']):
                    processed.append(1)
                    worker_intervals.append((began, perf_counter()))
                elif producer_done.is_set():
                    break
                else:
                    producer_done.wait(0.05)
            else:
                raise AssertionError('worker did not drain the import before timeout')
        finally:
            db.session.remove()

    def reader():
        browser = requests.Session()
        try:
            start.wait()
            assert import_started.wait(30), 'import did not start'
            values = []
            for _ in range(25):
                began = perf_counter()
                response = browser.get(f'{base}{API}/albums/{public["id"]}/media?scope=public&limit=48', timeout=30)
                ended = perf_counter()
                values.append((ended - began) * 1000)
                read_intervals.append((began, ended))
                assert response.status_code == 200 and len(response.json()['items']) == 1
            return values
        finally:
            browser.close()

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            writer = pool.submit(producer)
            background = pool.submit(worker)
            readers = [pool.submit(reader) for _ in range(4)]
            start.set()
            writer.result(timeout=60)
            background.result(timeout=60)
            for future in readers:
                timings.extend(future.result(timeout=60))
        busy_intervals = write_intervals + worker_intervals
        overlap = sum(any(begin < end_busy and begin_busy < end
                          for begin_busy, end_busy in busy_intervals)
                      for begin, end in read_intervals)
        assert len(uploaded) == len(processed) == 12 and overlap
        assert all(db.session.get(Media, media_id).status == 'ready' for media_id in uploaded)
        ordered = sorted(timings)
        print(f'\nMixed local HTTP/import: 12 JPEG/PNG/GIF uploads and thumbnails, '
              f'{len(timings)} reads, {overlap} overlapping; '
              f'read p50={median(timings):.1f}ms p95={ordered[ceil(.95 * len(ordered))-1]:.1f}ms')
    finally:
        server.close()
        server_thread.join(timeout=5)
        server.task_dispatcher.shutdown()
