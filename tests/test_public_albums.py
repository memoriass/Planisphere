"""Public navigation remains public even for a logged-in owner."""
from szurubooru import config
from workers.runner import run_one
from test_flow import API, album, upload, update


def test_public_scope_nested_path_counts_cover_and_pagination(owner, guest):
    root = album(owner, 'root', visibility='public')
    public = album(owner, 'public', root['id'], 'public')
    secret = album(owner, 'secret', root['id'], 'private')
    hidden_leaf = album(owner, 'public below secret', secret['id'], 'public')
    visible_leaf = album(owner, 'visible', public['id'], 'public')
    second_public = album(owner, 'second public', root['id'], 'public')
    visible = upload(owner, visible_leaf['id'])
    hidden = upload(owner, hidden_leaf['id'])  # Newer private media must not become public cover.
    assert run_one(config.config['data_dir'])
    assert run_one(config.config['data_dir'])
    assert owner.get(API + '/albums?scope=mine').json['items'][0]['cover'] == f'{API}/media/{hidden["id"]}/thumb'
    for viewer in (owner, guest):
        roots = viewer.get(API + '/albums?scope=public').json
        assert [item['id'] for item in roots['items']] == [root['id']]
        assert roots['items'][0]['childCount'] == 2
        assert roots['items'][0]['photoCount'] == 0
        assert roots['items'][0]['cover'] == f'{API}/media/{visible["id"]}/thumb'
        children = viewer.get(f'{API}/albums?scope=public&parent={root["id"]}&limit=1').json
        assert [item['id'] for item in children['items']] == [public['id']]
        assert children['items'][0]['childCount'] == 1
        assert children['items'][0]['photoCount'] == 0
        assert children['next'] == public['id']
        later = viewer.get(f'{API}/albums?scope=public&parent={root["id"]}&after={children["next"]}&limit=1').json
        assert [item['id'] for item in later['items']] == [second_public['id']]
        assert later['next'] is None
        assert children['canEdit'] is False and children['effectivePublic'] is True
        assert [p['id'] for p in children['path']] == [root['id']]
        assert viewer.get(f'{API}/albums?scope=public&parent={secret["id"]}').status_code == 404
        assert viewer.get(f'{API}/albums?scope=public&parent={hidden_leaf["id"]}').status_code == 404
        assert viewer.get(f'{API}/albums/{hidden_leaf["id"]}/media?scope=public').status_code == 404
        assert [p['id'] for p in viewer.get(f'{API}/albums?scope=public&parent={visible_leaf["id"]}').json['path']] == [root['id'], public['id'], visible_leaf['id']]
        assert [item['id'] for item in viewer.get(f'{API}/albums/{visible_leaf["id"]}/media?scope=public').json['items']] == [visible['id']]
    assert len(owner.get(f'{API}/albums?scope=mine&parent={root["id"]}').json['items']) == 3
    assert owner.get(f'{API}/media/{hidden["id"]}/details?scope=public').status_code == 404
    assert owner.get(f'{API}/media/{visible["id"]}/details?scope=public').status_code == 200
    assert owner.get(f'{API}/albums?scope=mine&parent={root["id"]}').json['items'][1]['id'] == secret['id']
    assert guest.get(f'{API}/albums/{root["id"]}/media?scope=mine').status_code == 401
    update(owner, root, visibility='private')
    assert guest.get(API + '/albums?scope=public').json['items'] == []
    assert owner.get(f'{API}/albums?scope=public&parent={visible_leaf["id"]}').status_code == 404
