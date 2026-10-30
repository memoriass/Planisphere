"""Administrator endpoints for confirmed ongoing metadata policy and backfill."""
from flask import Blueprint, abort, jsonify, request

from szurubooru import db
import app.metadata.metadata_automation as automation
import app.metadata.metadata_backfill as metadata_backfill
from routes.metadata_routes import admin_id, body

api = Blueprint("gallery_metadata_automation", __name__, url_prefix="/api/gallery/admin/metadata/automation")


@api.get("")
def get_policy():
    uid = admin_id()
    return jsonify(automation.serialize(db.session, automation.policy_for(db.session, uid)))


@api.patch("")
def save_policy():
    result = automation.save(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/activation-preview")
def activation_preview():
    result = automation.preview_activation(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/activate")
def activate():
    result = automation.activate(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/pause")
def pause():
    uid = admin_id()
    if body() != {"confirm": True}:
        abort(400, description="请确认暂停自动策略。")
    policy = automation.policy_for(db.session, uid)
    policy.paused = True
    db.session.commit()
    return jsonify(automation.serialize(db.session, policy))


@api.post("/resume")
def resume():
    uid = admin_id()
    if body() != {"confirm": True}:
        abort(400, description="请确认恢复自动策略。")
    policy = automation.policy_for(db.session, uid)
    policy.paused = False
    if not automation.valid(db.session, policy):
        abort(409, description="策略确认已失效，请重新预览启用。")
    db.session.commit()
    return jsonify(automation.serialize(db.session, policy))


@api.post("/backfill/preview")
def backfill_preview():
    result = metadata_backfill.preview(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result)


@api.post("/backfill")
def backfill_create():
    result = metadata_backfill.create(db.session, admin_id(), body())
    db.session.commit()
    return jsonify(result), 202


@api.get("/backfill")
def backfill_get():
    return jsonify(metadata_backfill.latest(db.session, admin_id()))


@api.post("/backfill/<task_id>/<action>")
def backfill_control(task_id, action):
    if action not in ("pause", "resume", "cancel"):
        abort(404)
    if body() != {"confirm": True}:
        abort(400, description="请确认历史任务操作。")
    result = metadata_backfill.control(db.session, admin_id(), task_id, action)
    db.session.commit()
    return jsonify(result)


@api.get("/activity")
def activity():
    uid = admin_id()
    try:
        after, limit = int(request.args.get("after", 0)), int(request.args.get("limit", 20))
    except ValueError:
        abort(400, description="活动分页无效。")
    return jsonify(metadata_backfill.activity(db.session, uid, request.args.get("state", "recent"), after, limit))
