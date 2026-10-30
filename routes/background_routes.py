from flask import Blueprint, abort, jsonify, request, send_file
import sqlalchemy as sa
from szurubooru import db
from database.models import now
from app.media import background_model, background_removal as service
from routes.product_routes import body, require_user

api = Blueprint('gallery_background_removal', __name__, url_prefix='/api/gallery')


@api.get('/background-removal/status')
def status():
    require_user()
    return jsonify(background_model.status())


@api.post('/media/<int:media_id>/background-removal')
def create(media_id):
    user = require_user()
    if body().get('confirm') is not True:
        abort(400, description='请确认本机抠图处理。')
    result = service.create(db.session, media_id, user.user_id)
    return jsonify(jobId=result['id'], status=result['status'], expiresAt=result['expiresAt']), 202


@api.get('/media/<int:media_id>/background-removal/jobs')
def recent(media_id):
    user = require_user()
    service.source(db.session, media_id, user.user_id)
    from database.models import BackgroundRemovalJob
    jobs = db.session.scalars(sa.select(BackgroundRemovalJob).where(
        BackgroundRemovalJob.media_id == media_id, BackgroundRemovalJob.owner_id == user.user_id
    ).order_by(BackgroundRemovalJob.created_at.desc(), BackgroundRemovalJob.id.desc()).limit(10)).all()
    return jsonify(items=[service.serialize(job) for job in jobs])


@api.get('/background-removal/jobs/<job_id>')
def detail(job_id):
    user = require_user()
    return jsonify(service.serialize(service.job_for(db.session, job_id, user.user_id)))


@api.get('/background-removal/jobs/<job_id>/preview')
@api.get('/background-removal/jobs/<job_id>/download')
def result(job_id):
    user = require_user()
    job = service.job_for(db.session, job_id, user.user_id, lock=True)
    if job.expires_at <= now():
        abort(410, description='处理结果已过期。')
    if job.status != 'ready':
        abort(409, description='处理结果尚未就绪。')
    path = service.output_path(job.id)
    try:
        stream = path.open('rb')
    except FileNotFoundError:
        abort(410, description='临时处理结果已不存在。')
    try:
        if job.expires_at <= now():
            abort(410, description='处理结果已过期。')
        download = request.path.endswith('/download') and request.method == 'GET'
        if download:
            job.expires_at = max(job.expires_at, now() + service.TTL)
        response = send_file(stream, mimetype='image/png', as_attachment=download,
                             download_name='background-removed.png', conditional=False)
        if download:
            response.headers['X-Background-Expires-At'] = job.expires_at.isoformat()
        db.session.commit()
        return response
    except Exception:
        stream.close()
        raise


@api.post('/background-removal/jobs/<job_id>/save')
def save(job_id):
    user = require_user()
    data = body()
    album_id = data.get('albumId')
    if data.get('confirm') is not True or type(album_id) is not int or album_id < 1:
        abort(400, description='请选择本人相册并确认另存。')
    return jsonify(service.save(db.session, job_id, user.user_id, album_id))
