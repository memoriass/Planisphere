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


@api.get("/admin/settings/homepage")
@api.patch("/admin/settings/homepage")
def admin_homepage():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(homepage.serialize(homepage.get(db.session)))
    result = homepage.save(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.get("/admin/settings/proxy")
@api.patch("/admin/settings/proxy")
def admin_proxy():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(proxy_settings.serialize(proxy_settings.get(db.session)))
    result = proxy_settings.save(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.get("/admin/settings/proxy/snippets")
def admin_proxy_snippets():
    require_user(admin=True)
    return jsonify(proxy_settings.snippets(proxy_settings.get(db.session)))


@api.get("/admin/settings/upload")
@api.patch("/admin/settings/upload")
def admin_upload_settings():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(upload_settings.serialize(upload_settings.get(db.session)))
    result = upload_settings.save(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.get("/admin/settings/watermark")
@api.patch("/admin/settings/watermark")
def admin_watermark():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(watermark.serialize(watermark.get(db.session)))
    result = watermark.save(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/settings/watermark/preview")
def admin_watermark_preview():
    require_user(admin=True)
    try:
        values = json.loads(request.form.get("values", ""))
    except ValueError:
        abort(400, description="请提供水印预览设置。")
    return send_file(watermark.preview(values, request.files.get("file")), mimetype="image/webp")


@api.get("/admin/maintenance/failed-media")
def admin_failed_media():
    require_user(admin=True)
    return jsonify(maintenance.failed_media(db.session, number("after"), number("limit", 30, 100)))


@api.post("/admin/maintenance/retry-preview")
def admin_retry_preview():
    result = maintenance.retry_preview(db.session, require_user(admin=True).user_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/maintenance/retry")
def admin_retry():
    result = maintenance.apply(db.session, require_user(admin=True).user_id, "retry", body())
    db.session.commit()
    return jsonify(result), 201


@api.post("/admin/maintenance/rebuild-preview")
def admin_rebuild_preview():
    result = maintenance.rebuild_preview(db.session, require_user(admin=True).user_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/maintenance/rebuild")
def admin_rebuild():
    result = maintenance.apply(db.session, require_user(admin=True).user_id, "rebuild", body())
    db.session.commit()
    return jsonify(result), 201


@api.get("/admin/maintenance/jobs")
def admin_maintenance_jobs():
    require_user(admin=True)
    return jsonify(maintenance.list_jobs(db.session, request.args.get("after"), number("limit", 30, 100)))


@api.get("/admin/maintenance/jobs/<job_id>")
def admin_maintenance_job(job_id):
    require_user(admin=True)
    return jsonify(maintenance.detail(db.session, job_id))


@api.post("/admin/maintenance/jobs/<job_id>/cancel")
def admin_maintenance_cancel(job_id):
    require_user(admin=True)
    result = maintenance.cancel(db.session, job_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/storage/migrations/preview")
def admin_storage_migration_preview():
    result = storage_migration.preview(db.session, require_user(admin=True).user_id, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/storage/migrations")
def admin_storage_migration_apply():
    result = storage_migration.apply(db.session, require_user(admin=True).user_id, body())
    db.session.commit()
    return jsonify(result), 201


@api.get("/admin/storage/migrations")
def admin_storage_migration_jobs():
    require_user(admin=True)
    return jsonify(storage_migration.list_jobs(db.session, request.args.get("after"), number("limit", 30, 100)))


@api.get("/admin/storage/migrations/<job_id>")
def admin_storage_migration_job(job_id):
    require_user(admin=True)
    return jsonify(storage_migration.detail(db.session, job_id))


@api.post("/admin/storage/migrations/<job_id>/cancel")
def admin_storage_migration_cancel(job_id):
    require_user(admin=True)
    result = storage_migration.cancel(db.session, job_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/admin/settings/email")
@api.patch("/admin/settings/email")
def admin_email_settings():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(email_settings.serialize(email_settings.get(db.session)))
    result = email_settings.save(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/settings/email/test")
def admin_email_test():
    require_user(admin=True)
    data = body()
    if set(data) != {"to"}:
        abort(400, description="请提供测试收件地址。")
    return jsonify(email_settings.send_test(email_settings.get(db.session), data["to"]))


@api.get("/admin/storage")
@api.patch("/admin/storage")
def admin_storage():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(storage.list_locations(db.session))
    result = storage.save_policy(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/storage/locations")
def admin_storage_location():
    require_user(admin=True)
    result = storage.create_location(db.session, body())
    db.session.commit()
    return jsonify(result), 201


@api.post("/admin/storage/locations/<int:location_id>/test")
def admin_storage_test(location_id):
    require_user(admin=True)
    if body():
        abort(400, description="连接测试不接受其他字段。")
    result = storage.test_location(db.session, location_id)
    db.session.commit()
    return jsonify(result)


@api.get("/admin/storage/locations/<int:location_id>/impact")
def admin_storage_impact(location_id):
    require_user(admin=True)
    return jsonify(storage.location_impact(db.session, location_id))


@api.patch("/admin/storage/locations/<int:location_id>")
@api.delete("/admin/storage/locations/<int:location_id>")
def admin_storage_location_change(location_id):
    require_user(admin=True)
    if request.method == "PATCH":
        result = storage.update_location(db.session, location_id, body())
    else:
        result = storage.delete_location(db.session, location_id, body())
    db.session.commit()
    return jsonify(result)


@api.get("/admin/groups")
@api.patch("/admin/groups")
def admin_groups():
    require_user(admin=True)
    if request.method == "GET":
        return jsonify(groups.list_groups(db.session))
    result = groups.save_policy(db.session, body())
    db.session.commit()
    return jsonify(result)


@api.post("/admin/groups")
def admin_group_create():
    require_user(admin=True)
    result = groups.save(db.session, body())
    db.session.commit()
    return jsonify(result), 201


@api.patch("/admin/groups/<int:group_id>")
def admin_group_update(group_id):
    require_user(admin=True)
    result = groups.save(db.session, body(), group_id)
    db.session.commit()
    return jsonify(result)
