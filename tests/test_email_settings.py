import socketserver
from threading import Thread

from szurubooru import db
from database.models import EmailSettings
from test_flow import API


class CaptureServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


class CaptureHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b'220 local capture\r\n')
        lines = []
        data_mode = False
        while line := self.rfile.readline():
            command = line.decode('utf8').rstrip('\r\n')
            if data_mode:
                if command == '.':
                    self.server.messages.append('\n'.join(lines))
                    self.wfile.write(b'250 stored\r\n')
                    lines, data_mode = [], False
                else:
                    lines.append(command)
            elif command.upper().startswith('DATA'):
                data_mode = True
                self.wfile.write(b'354 send data\r\n')
            elif command.upper().startswith('QUIT'):
                self.wfile.write(b'221 bye\r\n')
                break
            else:
                self.wfile.write(b'250 ok\r\n')


def test_email_settings_secret_and_real_local_smtp_capture(owner, guest, other):
    url = API + '/admin/settings/email'
    assert guest.get(url).status_code == 401
    assert other.get(url).status_code == 403
    original = owner.get(url).json
    assert original['values']['enabled'] is False and original['hasPassword'] is False
    assert owner.post(url + '/test', json={'to': 'admin@example.test'}).status_code == 409

    with CaptureServer(('127.0.0.1', 0), CaptureHandler) as capture:
        capture.messages = []
        thread = Thread(target=capture.serve_forever, daemon=True)
        thread.start()
        values = {**original['values'], 'enabled': True, 'host': '127.0.0.1',
                  'port': capture.server_address[1], 'security': 'none',
                  'fromEmail': 'sender@example.test', 'contactEmail': 'contact@example.test'}
        for invalid in ({'fromEmail': 'bad\naddress'}, {'port': 0}, {'security': 'bad'}):
            assert owner.patch(url, json={'version': original['version'], 'values': {**values, **invalid},
                                          'passwordAction': 'keep'}).status_code == 400
        saved = owner.patch(url, json={'version': original['version'], 'values': values,
                                       'passwordAction': 'keep'})
        assert saved.status_code == 200 and saved.json['values'] == values
        assert owner.get(url).json['values'] == values
        assert owner.patch(url, json={'version': original['version'], 'values': values,
                                      'passwordAction': 'keep'}).status_code == 409
        result = owner.post(url + '/test', json={'to': 'admin@example.test'})
        assert result.status_code == 200 and result.json['sent'] is True
        assert len(capture.messages) == 1
        assert 'admin@example.test' in capture.messages[0]
        assert 'sender@example.test' in capture.messages[0]
        capture.shutdown()
        thread.join(timeout=3)

    assert owner.post(url + '/test', json={'to': 'admin@example.test'}).status_code == 503

    secret = owner.patch(url, json={'version': saved.json['version'], 'values': values,
                                    'passwordAction': 'replace', 'password': 'local-secret'})
    assert secret.status_code == 200 and secret.json['hasPassword'] is True
    assert 'password' not in str(owner.get(url).json).lower().replace('haspassword', '')
    stored = db.session.get(EmailSettings, 1).password_cipher
    assert b'local-secret' not in stored
    db.session.remove()
    failed = owner.post(url + '/test', json={'to': 'invalid-address'})
    assert failed.status_code == 400
