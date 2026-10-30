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


@api.post("/register")
def register():
    data = body()
    limit_auth(db._engine, "register", request.remote_addr, data.get("name"))
    user = accounts.register(db.session, data)
    version = db.session.get(Account, user.user_id).session_version
    db.session.commit()
    sign_in(user, version)
    return jsonify(user=accounts.serialize(user))


@api.get("/me")
def me():
    return jsonify(accounts.profile(db.session, require_user()))


@api.get("/me/email")
def my_email():
    return jsonify(email_auth.me(db.session, require_user().user_id))


@api.post("/me/email/verification")
def email_verification_request():
    user = require_user()
    limit_auth(db._engine, "email_verification", request.remote_addr, user.name)
    base = email_auth.delivery_base(db.session)
    result = email_auth.request_verification(db.session, user.user_id, body(), base)
    db.session.commit()
    return jsonify(result), 202


@api.post("/email/verify")
def email_verify():
    limit_auth(db._engine, "email_verify", request.remote_addr, None)
    result = email_auth.verify(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.post("/password-reset/request")
def password_reset_request():
    data = body()
    limit_auth(db._engine, "password_reset", request.remote_addr, data.get("email"))
    base = email_auth.delivery_base(db.session)
    result = email_auth.request_reset(db.session, data, base)
    db.session.commit()
    return jsonify(result), 202


@api.post("/password-reset/confirm")
def password_reset_confirm():
    limit_auth(db._engine, "password_confirm", request.remote_addr, None)
    result = email_auth.reset_password(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.get("/me/tokens")
@api.post("/me/tokens")
def tokens():
    user = require_user()
    if g.auth_kind != "cookie":
        abort(403, description="个人令牌只能在浏览器会话中管理。")
    if request.method == "GET":
        return jsonify(personal_tokens.list_tokens(db.session, user.user_id))
    result = personal_tokens.create(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result), 201


@api.delete("/me/tokens/<string:token_id>")
def revoke_token(token_id):
    user = require_user()
    if g.auth_kind != "cookie":
        abort(403, description="个人令牌只能在浏览器会话中管理。")
    result = personal_tokens.revoke(db.session, user.user_id, token_id)
    db.session.commit()
    return jsonify(result)


@api.get("/me/upload-preferences")
@api.patch("/me/upload-preferences")
def upload_preferences():
    user = require_user()
    if request.method == "GET":
        return jsonify(user_preferences.serialize(db.session, user.user_id))
    result = user_preferences.save(db.session, user.user_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/me/interface-preferences")
@api.patch("/me/interface-preferences")
def personal_interface_preferences():
    user = require_user()
    if request.method == "GET":
        return jsonify(interface_preferences.serialize(db.session, user.user_id))
    result = interface_preferences.save(db.session, user.user_id, request.get_json(silent=True))
    db.session.commit()
    return jsonify(result)


@api.patch("/me/password")
def password():
    user = require_user()
    limit_auth(db._engine, "password", request.remote_addr, user.name)
    version = accounts.change_password(db.session, user.user_id, body())
    db.session.commit()
    cookie["sv"] = version
    return jsonify(ok=True)


@api.get("/explore")
def explore():
    selected = styles.enabled_ids(db.session, request.args.get("styleIds", ""))
    included = search.parse_tag_ids(request.args.get("includeTagIds", ""))
    excluded = search.parse_tag_ids(request.args.get("excludeTagIds", ""))
    limit = number("limit", maximum=100)
    if limit is None:
        limit = upload_settings.get(db.session).list_page_size
    return jsonify(search.explore(db.session, number("before"), limit,
                                 request.args.get("q", ""), request.args.get("orientation", ""),
                                 request.args.get("format", ""), request.args.get("order", "newest"),
                                 request.args.get("scope", "public"), g.user.user_id if g.user else None,
                                 number("albumId"), selected, included, excluded,
                                 metadata_search.parse_filters(request.args)))


@api.get("/tags/suggest")
def tag_suggestions():
    selected = styles.enabled_ids(db.session, request.args.get("styleIds", ""))
    included = search.parse_tag_ids(request.args.get("includeTagIds", ""))
    excluded = search.parse_tag_ids(request.args.get("excludeTagIds", ""))
    return jsonify(search.suggest_tags(db.session, request.args.get("q", ""),
        request.args.get("scope", "public"), g.user.user_id if g.user else None,
        number("limit", 20, 50), number("albumId"), request.args.get("contextQ", ""),
        selected, included, excluded, metadata_search.parse_filters(request.args)))


@api.get("/tags/categories")
def tag_categories():
    selected = styles.enabled_ids(db.session, request.args.get("styleIds", ""))
    included = search.parse_tag_ids(request.args.get("includeTagIds", ""))
    excluded = search.parse_tag_ids(request.args.get("excludeTagIds", ""))
    return jsonify(search.tag_categories(db.session, request.args.get("scope", "public"),
        g.user.user_id if g.user else None, number("albumId"),
        request.args.get("contextQ", ""), selected, included, excluded,
        metadata_search.parse_filters(request.args)))


@api.get("/styles")
def style_catalog():
    selected = styles.enabled_ids(db.session, request.args.get("styleIds", ""))
    included = search.parse_tag_ids(request.args.get("includeTagIds", ""))
    excluded = search.parse_tag_ids(request.args.get("excludeTagIds", ""))
    return jsonify(search.style_catalog(db.session, request.args.get("scope", "public"),
        g.user.user_id if g.user else None, number("albumId"),
        request.args.get("q", ""), selected, included, excluded,
        metadata_search.parse_filters(request.args)))


@api.get("/admin/styles")
def admin_styles():
    require_user(admin=True)
    return jsonify(styles.admin_list(db.session))


@api.post("/admin/styles/<int:style_id>/preview")
def preview_style(style_id):
    user = require_user(admin=True)
    result = styles.preview(db.session, style_id, body(), user.user_id)
    db.session.commit()
    return jsonify(result)


@api.patch("/admin/styles/<int:style_id>")
def save_style(style_id):
    require_user(admin=True)
    result = styles.apply(db.session, style_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/explore/sample")
def explore_sample():
    configuration = homepage.get(db.session)
    return jsonify(search.sample(db.session, min(number("limit", configuration.photo_count, 48), configuration.photo_count),
                                 configuration.source_album_id, configuration.include_descendants))
