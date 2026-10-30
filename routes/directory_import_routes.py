"""Administrator-only server-local import controls."""
import sqlalchemy as sa
from flask import Blueprint, jsonify, request
from szurubooru import db

from app.maintenance import directory_import as imports
from database.import_models import DirectoryImport, DirectoryImportFolder
from routes.product_routes import body, number, require_user

api = Blueprint('gallery_directory_import', __name__, url_prefix='/api/gallery/admin/directory-imports')


@api.post('/preview')
def preview():
    user = require_user(admin=True)
    result = imports.scan(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result), 201


@api.get('')
def list_jobs():
    user = require_user(admin=True)
    rows = db.session.scalars(sa.select(DirectoryImport).where(DirectoryImport.owner_id == user.user_id)
                              .order_by(DirectoryImport.created_at.desc(), DirectoryImport.id.desc()).limit(50)).all()
    return jsonify(items=[imports.describe(db.session, row) for row in rows])


@api.get('/<job_id>')
def detail(job_id):
    user = require_user(admin=True)
    return jsonify(imports.describe(db.session, imports.get_job(db.session, user.user_id, job_id)))


@api.get('/<job_id>/items')
def items(job_id):
    user = require_user(admin=True)
    job = imports.get_job(db.session, user.user_id, job_id)
    return jsonify(imports.list_items(db.session, job, number('after', 0), number('limit', 50, 100),
                                      request.args.get('status')))


@api.get('/<job_id>/folders')
def folders(job_id):
    user = require_user(admin=True)
    job = imports.get_job(db.session, user.user_id, job_id)
    after, limit = request.args.get('after', ''), number('limit', 50, 100)
    status = request.args.get('status')
    if status and status not in ('pending', 'ready', 'failed'):
        from flask import abort
        abort(400, description='目录状态无效。')
    query = sa.select(DirectoryImportFolder).where(
        DirectoryImportFolder.job_id == job.id, DirectoryImportFolder.path > after)
    if status:
        query = query.where(DirectoryImportFolder.status == status)
    rows = db.session.scalars(query.order_by(DirectoryImportFolder.path).limit(limit + 1)).all()
    more, rows = len(rows) > limit, rows[:limit]
    return jsonify(items=[{'path': x.path, 'parentPath': x.parent_path, 'name': x.name,
                           'depth': x.depth, 'status': x.status, 'albumId': x.album_id, 'error': x.error}
                          for x in rows], next=rows[-1].path if more else None)


@api.post('/<job_id>/items/<int:ordinal>/retry')
def retry_item(job_id, ordinal):
    user = require_user(admin=True)
    job = imports.get_job(db.session, user.user_id, job_id)
    result = imports.retry_item(db.session, job, ordinal, body())
    db.session.commit()
    return jsonify(result)


@api.post('/<job_id>/<action>')
def change(job_id, action):
    from flask import abort
    user = require_user(admin=True)
    job = imports.get_job(db.session, user.user_id, job_id)
    actions = {'confirm': imports.confirm, 'pause': imports.pause, 'cancel': imports.cancel,
               'resume': imports.resume, 'retry': imports.retry}
    if action not in actions:
        abort(404)
    result = actions[action](db.session, job, body())
    db.session.commit()
    return jsonify(result)
