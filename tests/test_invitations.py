from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import sqlalchemy as sa

from szurubooru import db
from database.models import Invitation, now
from conftest import client
from test_flow import API


def test_invitation_expiry_uses_listing_and_concurrent_redemption(app, owner, guest):
    url = API + '/admin/invitations'
    assert guest.get(url).status_code == 401
    for invalid in ({'expiresInHours': 0}, {'expiresInHours': True},
                    {'maxUses': 0}, {'maxUses': 101}, {'unknown': 1}):
        assert owner.post(url, json=invalid).status_code == 400
    invitation = owner.post(url, json={'expiresInHours': 1, 'maxUses': 2}).json
    assert invitation['maxUses'] == 2 and invitation['expiresAt']
    listed = owner.get(url).json['items'][0]
    assert listed['id'] != invitation['code'] and listed['useCount'] == 0

    browsers = [client(app) for _ in range(3)]
    barrier = Barrier(3)
    def register(index):
        barrier.wait()
        return browsers[index].post(API + '/register', json={
            'name': f'person{index}', 'password': 'testing-password',
            'inviteCode': invitation['code']}).status_code
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert sorted(pool.map(register, range(3))) == [200, 200, 400]
    listed = owner.get(url).json['items'][0]
    assert listed['useCount'] == 2 and listed['lastUsedAt']

    expired = owner.post(url, json={'expiresInHours': 1}).json
    digest = next(item['id'] for item in owner.get(url).json['items'] if item['useCount'] == 0)
    db.session.execute(sa.update(Invitation).where(Invitation.digest == digest)
                       .values(expires_at=now() - timedelta(minutes=1)))
    db.session.commit()
    response = guest.post(API + '/register', json={
        'name': 'expired', 'password': 'testing-password', 'inviteCode': expired['code']})
    assert response.status_code == 400
