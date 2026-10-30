"""Gallery HTTP adapters; writes and queries are delegated to services."""
import json
from io import BytesIO
from flask import abort, g, jsonify, request, send_file, session as cookie
from szurubooru import db
from szurubooru.model import User
import app.accounts.accounts as accounts
import app.media.alpha_backfill as alpha_backfill
import app.settings.appearance as appearance
import app.media.artwork as artwork
import app.settings.branding as branding
import app.albums.collections as collections
import app.media.duplicates as duplicates
import app.accounts.email_auth as email_auth
import app.accounts.email_settings as email_settings
import app.settings.groups as groups
import app.settings.homepage as homepage
import app.settings.interface_preferences as interface_preferences
import app.maintenance.maintenance as maintenance
import app.media.media as media
import app.search.metadata_search as metadata_search
import app.accounts.personal_tokens as personal_tokens
import app.settings.proxy_settings as proxy_settings
import app.search.search as search
import app.settings.settings as settings
import app.settings.site_content as site_content
import app.storage.storage as storage
import app.storage.storage_migration as storage_migration
import app.tags.styles as styles
import app.tags.tag_batches as tag_batches
import app.tags.tag_writes as tag_writes
import app.media.transparency as transparency
import app.albums.trash as trash
import app.settings.upload_settings as upload_settings
import app.settings.user_preferences as user_preferences
import app.settings.watermark as watermark
from database.models import Account, SiteAppearance, SiteBranding
from routes.security import limit_auth
from routes.product_routes import api, body, number, require_user, sign_in


@api.get("/media/<int:media_id>/details")
def details(media_id):
    scope = request.args.get("scope")
    if scope not in (None, "public", "mine"):
        abort(400, description="作品范围无效。")
    if scope == "mine" and not g.user:
        abort(401, description="请先登录。")
    return jsonify(media.details(db.session, media_id,
                                None if scope == "public" else g.user.user_id if g.user else None))


@api.get("/media/<int:media_id>/status")
def media_status(media_id):
    item = media.authorized_media(db.session, media_id, g.user.user_id if g.user else None)
    return jsonify(id=item.post_id, status=item.status, error=item.error,
                   readyAt=item.ready_at.isoformat() if item.ready_at else None)


@api.post("/media/<int:media_id>/tags")
def append_media_tags(media_id):
    user = require_user()
    result = tag_writes.append_existing(db.session, media_id, user.user_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/media/tags/batch-preview")
def preview_media_tags_batch():
    user = require_user()
    result = tag_batches.preview(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/media/tags/batch")
def apply_media_tags_batch():
    user = require_user()
    result = tag_batches.apply(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result)


@api.patch("/media/<int:media_id>/metadata")
def edit_metadata(media_id):
    user = require_user()
    item = media.authorized_media(db.session, media_id, user.user_id, write=True)
    artwork.update(db.session, item, body())
    db.session.commit()
    return jsonify(media.details(db.session, media_id, user.user_id))


@api.get("/admin/settings")
@api.patch("/admin/settings")
def admin_settings():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(settings.serialize(settings.get(db.session)))
    result = settings.save(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.get("/admin/settings/site-content")
@api.patch("/admin/settings/site-content")
def admin_site_content():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(site_content.serialize(site_content.get(db.session)))
    result = site_content.save(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/settings/site-content/preview")
def admin_site_content_preview():
    require_user(admin=True)
    return jsonify(site_content.preview(body()))


@api.get("/admin/users")
def users():
    require_user(admin=True)
    return jsonify(accounts.list_users(db.session, number("after", 0), number("limit", 30, 100)))


@api.patch("/admin/users/<int:user_id>")
def user(user_id):
    require_user(admin=True)
    result = accounts.update_user(db.session, user_id, body())
    db.session.commit()
    return jsonify(user=result)


@api.post("/admin/invitations")
def invitation():
    user = require_user(admin=True)
    result = accounts.invite(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/admin/invitations")
def invitations():
    require_user(admin=True)
    after = request.args.get("after")
    if after is not None and (len(after) != 64 or any(char not in "0123456789abcdef" for char in after)):
        abort(400, description="邀请列表游标无效。")
    return jsonify(accounts.list_invitations(db.session, after, number("limit", 30, 100)))
