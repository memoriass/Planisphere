"""Thin administrator API for formal tag and category maintenance."""
from flask import Blueprint, jsonify, request

from szurubooru import db
import app.tags.tag_governance as tag_governance
import app.tags.tag_merge as tag_merge
from routes.product_routes import body, number, require_user


api = Blueprint("gallery_tag_governance", __name__, url_prefix="/api/gallery")


@api.get("/admin/tag-categories")
@api.post("/admin/tag-categories")
def categories():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(tag_governance.categories(db.session))
    result = tag_governance.save_category(db.session, body())
    db.session.commit()
    return jsonify(result), 201


@api.patch("/admin/tag-categories/<int:category_id>")
@api.delete("/admin/tag-categories/<int:category_id>")
def update_category(category_id):
    require_user(admin=True)
    result = (tag_governance.delete_category(db.session, category_id, body())
              if request.method == "DELETE" else tag_governance.save_category(db.session, body(), category_id))
    db.session.commit()
    return jsonify(result)


@api.get("/admin/tags")
@api.post("/admin/tags")
def tags():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(tag_governance.list_tags(db.session, request.args.get("q", ""),
            number("after"), number("limit", 30, 50)))
    result = tag_governance.save_tag(db.session, body())
    db.session.commit()
    return jsonify(result), 201


@api.get("/admin/tags/<int:tag_id>")
@api.patch("/admin/tags/<int:tag_id>")
@api.delete("/admin/tags/<int:tag_id>")
def tag(tag_id):
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(tag_governance.get_tag(db.session, tag_id))
    result = (tag_governance.delete_tag(db.session, tag_id, body())
              if request.method == "DELETE" else tag_governance.save_tag(db.session, body(), tag_id))
    db.session.commit()
    return jsonify(result)


@api.post("/admin/tags/merge-preview")
def preview_merge():
    user = require_user(admin=True)
    result = tag_merge.preview(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/tags/merge")
def merge():
    user = require_user(admin=True)
    result = tag_merge.apply(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result)
