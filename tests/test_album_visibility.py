"""Changing a branch's visibility affects only that branch and its descendants."""
from szurubooru import config
from workers.runner import run_one
from test_flow import API, album, update, upload


def children(viewer, parent, scope='mine'):
    return {item['name']: item for item in viewer.get(
        f'{API}/albums?scope={scope}&parent={parent["id"]}').json['items']}


def test_branch_visibility_cascades_and_preserves_siblings(owner, guest):
    root = album(owner, visibility='public')
    branch = album(owner, 'branch', root['id'], 'public')
    child = album(owner, 'child', branch['id'])
    leaf = album(owner, 'leaf', child['id'])
    sibling = album(owner, 'sibling', root['id'], 'public')
    photo = upload(owner, leaf['id'])
    assert run_one(config.config['data_dir'])
    cover = f'{API}/media/{photo["id"]}/thumb'
    assert guest.get(cover).status_code == 404

    # The caller may save a name with the same visibility; this must not cascade.
    branch = update(owner, branch, name='renamed branch').json
    assert children(owner, branch)['child']['visibility'] == 'private'
    assert owner.patch(f'{API}/albums/{branch["id"]}', json={
        'name': branch['name'], 'parentId': root['id'], 'version': branch['version'],
        'applyVisibilityToDescendants': True,
    }).status_code == 200
    child_after = children(owner, branch)['child']
    leaf_after = children(owner, child_after)['leaf']
    assert child_after['visibility'] == leaf_after['visibility'] == 'public'
    assert child_after['version'] == child['version'] + 1
    assert leaf_after['version'] == leaf['version'] + 1
    assert children(owner, root)['sibling'] == sibling
    assert guest.get(cover).status_code == 200
    assert children(guest, root, 'public')['renamed branch']['cover'] == cover
    assert children(guest, branch, 'public')['child']['cover'] == cover

    branch = children(owner, root)['renamed branch']
    response = update(owner, branch, visibility='private')
    assert response.status_code == 200
    branch = response.json
    assert children(owner, branch)['child']['visibility'] == 'private'
    assert children(owner, children(owner, branch)['child'])['leaf']['visibility'] == 'private'
    assert children(owner, root)['sibling'] == sibling
    assert children(owner, root)['renamed branch']['cover'] == cover
    assert children(guest, root, 'public')['sibling']['visibility'] == 'public'
    assert 'renamed branch' not in children(guest, root, 'public')
    assert guest.get(cover).status_code == 404
    assert update(owner, child, name='stale').status_code == 409


def test_new_child_inherits_parent_and_private_ancestor_stays_private(owner, guest):
    public = album(owner, visibility='public')
    inherited = owner.post(API+'/albums', json={'name':'inherited','parentId':public['id']})
    assert inherited.status_code == 201
    assert inherited.json['visibility'] == 'public'
    private = album(owner, 'private root')
    hidden = owner.post(API+'/albums', json={'name':'hidden','parentId':private['id']})
    assert hidden.status_code == 201
    assert hidden.json['visibility'] == 'private'
    explicit = album(owner, 'explicit', private['id'], 'public')
    assert guest.get(f'{API}/albums?scope=public&parent={explicit["id"]}').status_code == 404
    assert owner.post(API+'/albums', json={
        'name':'invalid', 'parentId':public['id'], 'applyVisibilityToDescendants':True
    }).status_code == 400
    assert owner.post(API+'/albums', json={
        'name':'invalid', 'parentId':public['id'], 'applyVisibilityToDescendants':False
    }).status_code == 400
    assert update(owner, public, applyVisibilityToDescendants='true').status_code == 400
