"""Thin administrator HTTP routes for the separate local-tagging workflow."""
from flask import Blueprint, abort, jsonify, request

from szurubooru import db
import app.metadata.local_tag_backfill as local_tag_backfill
import app.metadata.local_tag_policy as local_tag_policy
import app.metadata.local_tag_review as local_tag_review
from routes.metadata_routes import admin_id, body

api = Blueprint("gallery_local_tags", __name__, url_prefix="/api/gallery/admin/local-tags")


@api.get("")
def get_policy():
    owner_id = admin_id()
    result = local_tag_policy.serialize(db.session, local_tag_policy.policy_for(db.session, owner_id))
    db.session.commit()
    return jsonify(result)


@api.patch("")
def save_policy():
    result = local_tag_policy.save(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/activation-preview")
def activation_preview():
    result = local_tag_policy.activation_preview(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/activate")
def activate():
    result = local_tag_policy.activate(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/<action>")
def control_policy(action):
    if action not in ("pause", "resume"):
        abort(404, description="找不到打标操作。")
    if body() != {"confirm": True}:
        abort(400, description="请确认打标策略操作。")
    result = local_tag_policy.control(db.session, admin_id(), action)
    db.session.commit()
    return jsonify(result)


@api.post("/backfill/preview")
def backfill_preview():
    result = local_tag_backfill.preview(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/backfill")
def backfill_create():
    result = local_tag_backfill.create(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result), 202


@api.get("/backfill")
def backfill_latest():
    return jsonify(local_tag_backfill.latest(db.session, admin_id()))


@api.post("/backfill/<task_id>/<action>")
def backfill_control(task_id, action):
    if action not in ("pause", "resume", "cancel"):
        abort(404, description="找不到历史任务操作。")
    if body() != {"confirm": True}:
        abort(400, description="请确认历史任务操作。")
    result = local_tag_backfill.control(db.session, admin_id(), task_id, action)
    db.session.commit()
    return jsonify(result)


@api.get("/tasks")
def tasks():
    try:
        limit = int(request.args.get("limit", "20"))
    except ValueError:
        abort(400, description="打标任务分页大小无效。")
    return jsonify(local_tag_review.tasks(db.session, admin_id(),
        request.args.get("state", "recent"), request.args.get("after"), limit))


@api.get("/media/<int:media_id>")
def media_candidates(media_id):
    return jsonify(local_tag_review.media_view(db.session, admin_id(), media_id))


@api.post("/candidates/batch")
def batch_review():
    result = local_tag_review.batch(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)
