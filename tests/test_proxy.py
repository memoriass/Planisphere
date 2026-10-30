"""Optional real Nginx/Waitress probe; all application data stays in gallery_test."""
import json
import os
from pathlib import Path
import socket
import subprocess
from threading import Thread
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPCookieProcessor
from http.cookiejar import CookieJar

import pytest
from waitress import create_server

from szurubooru import config
from workers.runner import run_one
from test_flow import API, album, upload
from test_product import png, site


def test_real_nginx_private_media_and_dynamic_limit(app, owner, tmp_path):
    executable = os.environ.get('NGINX_TEST_EXE')
    if not executable:
        pytest.skip('Set NGINX_TEST_EXE to a local Nginx executable for this optional transport test')
    root = album(owner)
    photo = upload(owner, root['id'], '302-12 - ATDAN- - Nightmare shop[pid=78077471].png')
    assert run_one(config.config['data_dir'])
    backend = create_server(app, host='127.0.0.1', port=0, threads=2,
                            max_request_body_size=202 * 1024**2)
    thread = Thread(target=backend.run, daemon=True)
    thread.start()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    (tmp_path / 'logs').mkdir()
    (tmp_path / 'temp').mkdir()
    (tmp_path / 'html').mkdir()
    (tmp_path / 'html/index.html').write_text('Gallery proxy probe', encoding='utf8')
    template = Path(__file__).resolve().parents[1] / 'deploy/linux/openresty.conf.example'
    server = template.read_text(encoding='utf8').replace('REPLACE_GALLERY_DOMAIN', '127.0.0.1')
    server = server.replace('REPLACE_VM_PRIVATE_IP:8787', f'127.0.0.1:{backend.effective_port}')
    # Synthetic static page keeps this transport test independent of a frontend build.
    app.view_functions['index'] = lambda: 'Gallery proxy probe'
    app.view_functions['spa_path'] = lambda name: 'Gallery proxy probe'
    server = f'server {{ listen 127.0.0.1:{port};\n' + server + '\n}'
    (tmp_path / 'nginx.conf').write_text('events { worker_connections 128; }\nhttp {\n' + server + '\n}', encoding='utf8')
    args = [executable, '-p', tmp_path.as_posix() + '/', '-c', 'nginx.conf']
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    process = None
    def call(browser, path, data=None, headers=None):
        request = Request(f'http://127.0.0.1:{port}{path}', data=data, headers=headers or {})
        try:
            return browser.open(request, timeout=90)
        except HTTPError as response:
            return response
    try:
        checked = subprocess.run(args + ['-t'], capture_output=True, creationflags=flags)
        assert checked.returncode == 0, checked.stderr.decode(errors='replace')
        process = subprocess.Popen(args, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        guest = build_opener()
        for attempt in range(50):
            try:
                with call(guest, '/') as response:
                    assert response.read() == b'Gallery proxy probe'
                break
            except URLError:
                if attempt == 49:
                    raise
                time.sleep(0.1)
        with call(guest, '/gallery/public/deep') as response:
            assert response.status == 200 and response.read() == b'Gallery proxy probe'
        with call(guest, photo['original']) as response:
            assert response.status == 404 and 'no-store' in response.headers['Cache-Control']
        browser = build_opener(HTTPCookieProcessor(CookieJar()))
        with call(browser, API + '/session') as response:
            csrf = json.load(response)['csrf']
        headers = {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}
        with call(browser, API + '/login', json.dumps({'name': 'owner', 'password': 'testing-password'}).encode(), headers) as response:
            assert response.status == 200
        for variant in ('original', 'thumb', 'preview', 'details'):
            with call(browser, f'{API}/media/{photo["id"]}/{variant}') as response:
                assert response.status == 200
                if variant in ('thumb', 'preview'):
                    assert response.headers['Cache-Control'] == 'private, no-cache, must-revalidate'
                else:
                    assert 'no-store' in response.headers['Cache-Control']
                assert response.read()
        with call(browser, f'{API}/media/{photo["id"]}/details') as response:
            assert json.load(response)['sourceUrl'] == 'https://www.pixiv.net/artworks/78077471'
        boundary = 'gallery-proxy-test'
        payload = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="new.png"\r\n'
                   'Content-Type: image/png\r\n\r\n').encode() + png() + f'\r\n--{boundary}--\r\n'.encode()
        headers['Content-Type'] = 'multipart/form-data; boundary=' + boundary
        with call(browser, f'{API}/albums/{root["id"]}/media', payload, headers) as response:
            assert response.status == 201
        form = (f'--{boundary}\r\nContent-Disposition: form-data; name="confirm"\r\n\r\ntrue\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="duplicateAction"\r\n\r\nkeep\r\n').encode()
        def file_part(name, content):
            return (f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
                    'Content-Type: image/png\r\n\r\n').encode() + content + b'\r\n'
        batch = form + file_part('one.png', png()) + file_part('two.png', png()) + f'--{boundary}--\r\n'.encode()
        with call(browser, f'{API}/albums/{root["id"]}/media/batch', batch, headers) as response:
            result = json.load(response)
            assert response.status == 207 and result['created'] == 2 and result['failed'] == 0
        if os.environ.get('NGINX_TEST_LARGE_BATCH') == '1':
            invalid = b'x' * (52 * 1024**2)
            large_batch = (form + file_part('large-one.png', invalid) + file_part('large-two.png', invalid)
                           + f'--{boundary}--\r\n'.encode())
            with call(browser, f'{API}/albums/{root["id"]}/media/batch', large_batch, headers) as response:
                result = json.load(response)
                assert response.status == 207 and result['created'] == 0 and result['failed'] == 2
                assert all(item['status'] == 400 for item in result['results'])
                print(f'\nNative Nginx batch body={len(large_batch)} bytes; application rejected two invalid images.')
        site(owner, maxUploadBytes=len(png()) - 1)
        with call(browser, f'{API}/albums/{root["id"]}/media', payload, headers) as response:
            assert response.status == 413 and 'error' in json.load(response)
        for path in ('/data/secret', '/api/posts'):
            with call(guest, path) as response:
                assert response.status == 404
    finally:
        if process:
            subprocess.run(args + ['-s', 'quit'], check=True, capture_output=True, creationflags=flags)
            process.wait(timeout=10)
        backend.close()
        thread.join(timeout=5)
