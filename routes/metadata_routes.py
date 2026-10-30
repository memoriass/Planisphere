"""Thin administrator API wiring for metadata candidates."""
from flask import Blueprint, abort, g, jsonify, request

from szurubooru import db
from szurubooru.model import User
import app.metadata.metadata_apply as metadata_apply
import app.metadata.metadata_diagnostics as metadata_diagnostics
import app.metadata.metadata_jobs as metadata_jobs
import app.metadata.metadata_providers as metadata_providers
import app.metadata.metadata_review as metadata_review
import app.metadata.metadata_settings as metadata_settings
from app.metadata.metadata_worker import synthetic_png

api = Blueprint("gallery_metadata", __name__, url_prefix="/api/gallery/admin/metadata")


def admin_id():
    if not g.user:
        abort(401, description="请先登录。")
    if g.user.rank != User.RANK_ADMINISTRATOR:
        abort(403, description="仅限管理员操作。")
    return g.user.user_id


def body():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400, description="请提供 JSON 对象。")
    return data


@api.get("/providers")
def providers():
    admin_id()
    return jsonify(metadata_settings.list_providers(db.session))


@api.patch("/providers/<provider>")
def provider_save(provider):
    admin_id()
    result = metadata_settings.save(db.session, provider, body())
    db.session.commit()
    return jsonify(result)


@api.post("/providers/<provider>/test")
def provider_test(provider):
    admin_id()
    if provider not in metadata_settings.PROVIDERS:
        abort(404, description="找不到元数据提供者。")
    if body() != {"confirmTransmission": True}:
        abort(400, description="请确认测试调用的目标服务。")
    try:
        item = metadata_settings.reserve(db.session, provider)
        secret = metadata_settings.key_for(item)
        db.session.commit()
    except metadata_settings.WaitUntil as wait:
        db.session.rollback()
        return jsonify(ok=False, detail="本地间隔或额度限制尚未结束。",
                       nextAllowedAt=wait.when.isoformat()), 429
    from time import monotonic
    started = monotonic()
    try:
        metadata_providers.request(provider, item, key=secret, digest="0" * 32,
                                   image=synthetic_png() if provider in ("saucenao", "vision") else None,
                                   test=provider == "vision")
    except metadata_providers.ProviderError as error:
        db.session.rollback()
        if error.auth_failure:
            metadata_settings.pause_auth(db.session, provider)
        else:
            metadata_settings.finish(db.session, provider, retry_after=error.retry_after)
        db.session.commit()
        return jsonify(ok=False, detail=str(error), nextAllowedAt=None,
                       latencyMs=round((monotonic() - started) * 1000)), 502
    db.session.rollback()
    metadata_settings.finish(db.session, provider)
    db.session.commit()
    return jsonify(ok=True, detail="测试调用成功。", nextAllowedAt=None,
                   latencyMs=round((monotonic() - started) * 1000))


@api.post("/providers/<provider>/diagnostics")
def provider_diagnostics(provider):
    admin_id()
    result = metadata_diagnostics.run(db.session, provider, body())
    db.session.commit()
    return jsonify(result)


@api.post("/preview")
def preview():
    result = metadata_jobs.preview(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/jobs")
def create_job():
    result = metadata_jobs.create(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result), 202


@api.get("/jobs")
def list_jobs():
    uid = admin_id()
    try:
        limit = int(request.args.get("limit", 20))
        if not 1 <= limit <= 50:
            raise ValueError()
    except ValueError:
        abort(400, description="任务列表数量无效。")
    return jsonify(metadata_jobs.list_jobs(db.session, uid, limit))


@api.get("/jobs/<job_id>")
def job_details(job_id):
    job = metadata_jobs.require_job(db.session, job_id, admin_id())
    return jsonify(metadata_jobs.serialize_job(db.session, job))


@api.post("/jobs/<job_id>/cancel")
def cancel_job(job_id):
    job = metadata_jobs.require_job(db.session, job_id, admin_id())
    result = metadata_jobs.cancel(db.session, job)
    db.session.commit()
    return jsonify(result)


@api.post("/jobs/<job_id>/retry")
def retry_job(job_id):
    job = metadata_jobs.require_job(db.session, job_id, admin_id())
    result = metadata_jobs.retry(db.session, job, body())
    db.session.commit()
    return jsonify(result)


@api.get("/media/<int:media_id>/candidates")
def candidates(media_id):
    return jsonify(metadata_jobs.candidates(db.session, media_id, admin_id()))


@api.post("/media/<int:media_id>/candidates/<candidate_id>/apply")
def apply(media_id, candidate_id):
    result = metadata_apply.apply(db.session, admin_id(), media_id, candidate_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/candidates/batch")
def batch_decisions():
    result = metadata_review.batch(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)
