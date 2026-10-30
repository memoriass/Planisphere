"""Real database queues and disk-backed thumbnails, with SMTP and WD inference stubbed."""
from io import BytesIO
from time import perf_counter

from PIL import Image
import sqlalchemy as sa

from szurubooru import config, db
from database.models import LocalTagJob, Media, now
from database.maintenance_models import EmailAction
import app.accounts.email_settings as email_settings
import app.metadata.local_tagger as local_tagger
from workers import runner
from test_email_auth import enabled_smtp
from test_flow import API, album, upload
from test_local_tags import activate, choice


def test_real_queues_progress_with_thumbnail_backlog_and_retry(owner, monkeypatch, local_model_ready):
    root = album(owner, 'scheduler fixture')
    activate(owner, [choice(root)], processNewUploads=True, readyDelaySeconds=0, reviewMode='all_manual')
    monkeypatch.setattr(local_tagger, 'infer', lambda *_: [
        {'name': 'fixture_tag', 'category': 'general', 'score': 0.95}])
    enabled_smtp()
    attempts = []

    def send_stub(*_):
        attempts.append(perf_counter())
        if len(attempts) == 1:
            raise RuntimeError('synthetic SMTP failure')

    monkeypatch.setattr(email_settings, 'send_message', send_stub)
    queued = owner.post(API + '/me/email/verification', json={
        'email': 'fixture@example.test', 'currentPassword': 'testing-password', 'confirm': True})
    assert queued.status_code == 202
    delivery_id = queued.json['deliveryId']

    encoded = []
    jpeg = BytesIO()
    Image.new('RGB', (900, 600), (50, 120, 180)).save(jpeg, 'JPEG')
    encoded.append(('normal.jpg', jpeg.getvalue()))
    png = BytesIO()
    Image.new('RGBA', (600, 900), (50, 120, 180, 100)).save(png, 'PNG')
    encoded.append(('normal.png', png.getvalue()))
    gif = BytesIO()
    frames = [Image.new('RGB', (800, 600), color) for color in ((220, 40, 40), (40, 80, 220))]
    frames[0].save(gif, 'GIF', save_all=True, append_images=frames[1:], duration=[120, 200], loop=0)
    encoded.append(('normal.gif', gif.getvalue()))
    media_ids = []
    for name, data in encoded:
        response = owner.post(f'{API}/albums/{root["id"]}/media',
                              data={'file': (BytesIO(data), name), 'duplicateAction': 'keep'})
        assert response.status_code == 201, response.json
        media_ids.append(response.json['id'])
    media_ids.extend(upload(owner, root['id'], f'backlog-{index}.png')['id'] for index in range(12))

    cursor, failures, retried = 0, {}, False
    started = perf_counter()
    for _ in range(60):
        worked, cursor = runner.poll_once(config.config['data_dir'], 'all', cursor, failures)
        assert worked
        action = db.session.get(EmailAction, delivery_id)
        if action.status == 'queued' and action.attempts == 1 and not retried:
            action.next_attempt_at = now()
            db.session.commit()
            retried = True
        states = dict(db.session.execute(sa.select(Media.post_id, Media.status)
                                         .where(Media.post_id.in_(media_ids))).all())
        local_ready = db.session.scalar(sa.select(sa.func.count()).select_from(LocalTagJob)
                                        .where(LocalTagJob.status == 'ready')) or 0
        sent = action.status == 'sent'
        db.session.remove()
        if sent and local_ready and all(states[item] == 'ready' for item in media_ids[:3]):
            break
    pending = sum(state == 'pending' for state in states.values())
    assert sent and retried and len(attempts) == 2 and local_ready >= 1
    assert all(states[item] == 'ready' for item in media_ids[:3]) and pending > 0
    print(f'\n15 queued thumbnails: JPEG/PNG/GIF ready, {pending} still pending; '
          f'SMTP stub failed then sent, WD stub ready in {perf_counter()-started:.2f}s')
