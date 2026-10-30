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


@api.get("/site")
def site():
    return jsonify(**settings.serialize(settings.get(db.session), public=True),
                   appearance=appearance.serialize(db.session),
                   branding=branding.values(branding.get(db.session)),
                   homepage=homepage.values(homepage.get(db.session)),
                   upload=upload_settings.values(upload_settings.get(db.session)),
                   uploadCapabilities={"formats": list(upload_settings.FORMATS),
                                       "animationPreview": {"format": "image/webp", "maxFrames": 120,
                                                            "maxDurationSeconds": 60,
                                                            "maxDecodedPixels": 120000000}},
                   alphaBackfillCapabilities={"version": 2, "subtree": True, "cursor": True,
                                              "resume": True, "explicitUnknownRetry": True},
                   transparency=transparency.site(db.session)["values"],
                   siteContent=site_content.public(site_content.get(db.session)),
                   externalBaseUrl=proxy_settings.get(db.session).external_base_url)


@api.get("/admin/settings/transparency")
@api.patch("/admin/settings/transparency")
def admin_transparency():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(transparency.site(db.session))
    result = transparency.save_site(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.get("/me/transparency-preferences")
@api.patch("/me/transparency-preferences")
@api.delete("/me/transparency-preferences")
def transparency_preferences():
    user = require_user()
    if request.method == "GET":
        return jsonify(transparency.user(db.session, user.user_id))
    result = (transparency.delete_user(db.session, user.user_id, body())
              if request.method == "DELETE" else transparency.save_user(db.session, user.user_id, body()))
    db.session.commit()
    return jsonify(result)


@api.post("/me/alpha-backfill/preview")
def alpha_backfill_preview():
    result = alpha_backfill.preview(db.session, require_user().user_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/me/alpha-backfill")
def alpha_backfill_apply():
    result = alpha_backfill.apply(db.session, require_user().user_id, body())
    db.session.commit()
    return jsonify(result), 201


@api.get("/me/alpha-backfill/jobs")
def alpha_backfill_jobs():
    return jsonify(alpha_backfill.jobs(db.session, require_user().user_id,
                  request.args.get("after"), number("limit", 30, 100)))


@api.get("/me/alpha-backfill/jobs/<job_id>")
def alpha_backfill_detail(job_id):
    return jsonify(alpha_backfill.detail(db.session, require_user().user_id, job_id))


@api.get("/me/alpha-backfill/jobs/<job_id>/items")
def alpha_backfill_items(job_id):
    return jsonify(alpha_backfill.items(db.session, require_user().user_id, job_id,
                                       number("after", 0), number("limit", 50, 100), request.args.get("status")))


@api.post("/me/alpha-backfill/jobs/<job_id>/cancel")
def alpha_backfill_cancel(job_id):
    result = alpha_backfill.cancel(db.session, require_user().user_id, job_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/me/alpha-backfill/jobs/<job_id>/resume")
def alpha_backfill_resume(job_id):
    result = alpha_backfill.resume(db.session, require_user().user_id, job_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/collection-categories")
def collection_categories():
    return jsonify(collections.categories(db.session))


@api.get("/collections")
def collection_list():
    return jsonify(collections.list_collections(db.session, request.args.get("scope", "public"),
                  g.user.user_id if g.user else None, number("after", 0), number("limit", 30, 100)))


@api.post("/collections")
def collection_create():
    result = collections.create(db.session, require_user().user_id, body())
    db.session.commit()
    return jsonify(result), 201


@api.get("/collections/<int:collection_id>")
def collection_detail(collection_id):
    user_id = g.user.user_id if g.user else None
    row, viewer_id = collections.view(db.session, collection_id, user_id, request.args.get("scope"))
    return jsonify(collections.serialize(db.session, row, viewer_id))


@api.patch("/collections/<int:collection_id>")
def collection_update(collection_id):
    result = collections.update(db.session, require_user().user_id, collection_id, body())
    db.session.commit()
    return jsonify(result)


@api.delete("/collections/<int:collection_id>")
def collection_delete(collection_id):
    result = collections.delete(db.session, require_user().user_id, collection_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/collections/<int:collection_id>/media")
def collection_media(collection_id):
    after = request.args.get("after")
    if after is not None and (not after.isascii() or not after.isdigit() or int(after) <= 0):
        abort(400, description="集合分页游标无效。")
    return jsonify(collections.members(db.session, collection_id, g.user.user_id if g.user else None,
                  int(after) if after else None, number("limit", 48, 100), request.args.get("scope")))


@api.post("/collections/<int:collection_id>/media")
def collection_media_add(collection_id):
    result = collections.add_media(db.session, require_user().user_id, collection_id, body())
    db.session.commit()
    return jsonify(result)


@api.delete("/collections/<int:collection_id>/media/<int:media_id>")
def collection_media_remove(collection_id, media_id):
    result = collections.remove_media(db.session, require_user().user_id, collection_id, media_id, body())
    db.session.commit()
    return jsonify(result)


@api.put("/collections/<int:collection_id>/order")
def collection_order(collection_id):
    result = collections.reorder(db.session, require_user().user_id, collection_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/media/<int:media_id>/duplicates")
def duplicate_candidates(media_id):
    return jsonify(duplicates.candidates(db.session, require_user().user_id, media_id,
                  request.args.get("kind", "exact"), number("after", 0), number("limit", 20, 100)))


@api.post("/media/<int:media_id>/trash-preview")
def trash_preview(media_id):
    result = trash.preview(db.session, require_user().user_id, media_id)
    db.session.commit()
    return jsonify(result)


@api.get("/me/trash")
def trash_list():
    return jsonify(trash.list_items(db.session, require_user().user_id,
                  number("after"), number("limit", 30, 100)))


@api.get("/me/trash/<int:media_id>")
def trash_detail(media_id):
    return jsonify(trash.detail(db.session, require_user().user_id, media_id))


@api.post("/media/<int:media_id>/trash")
def trash_apply(media_id):
    result = trash.apply(db.session, require_user().user_id, media_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/media/<int:media_id>/restore")
def trash_restore(media_id):
    result = trash.restore(db.session, require_user().user_id, media_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/site/background")
def background():
    item = db.session.get(SiteAppearance, 1)
    if not item.image_digest:
        abort(404, description="背景图片未设置。")
    from app.settings.site_assets import read
    return send_file(BytesIO(read("background", item.image_digest, item.image_data)),
                     mimetype="image/webp", etag=item.image_digest)


@api.get("/site/<asset>")
def brand_asset(asset):
    if asset not in ("logo", "favicon"):
        abort(404, description="找不到品牌图片。")
    item = db.session.get(SiteBranding, 1)
    digest = item.logo_digest if asset == "logo" else item.favicon_digest
    if not digest:
        abort(404, description="品牌图片未设置。")
    data = item.logo_data if asset == "logo" else item.favicon_data
    from app.settings.site_assets import read
    return send_file(BytesIO(read(asset, digest, data)),
                     mimetype="image/webp" if asset == "logo" else "image/png", etag=digest)


@api.get("/admin/settings/branding")
@api.patch("/admin/settings/branding")
def admin_branding():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(branding.serialize(branding.get(db.session)))
    result = branding.save(db.session, request.form, request.files)
    db.session.commit()
    return jsonify(result)


@api.get("/admin/appearance")
@api.patch("/admin/appearance")
def admin_appearance():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(appearance.serialize(db.session))
    result = appearance.save(db.session, request.form, request.files.get("image"))
    db.session.commit()
    return jsonify(result)
