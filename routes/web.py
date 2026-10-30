import secrets
import os
import hashlib
from datetime import timedelta

import sqlalchemy as sa
from flask import Flask, Response, abort, g, jsonify, request, send_file, session as cookie
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.exceptions import HTTPException

from szurubooru import config, db
from szurubooru.model import User
import app.accounts.accounts as accounts
import app.accounts.bootstrap as bootstrap
import app.albums.albums as albums
import app.media.media as media
import app.accounts.personal_tokens as personal_tokens
import app.storage.storage as storage
import app.settings.upload_settings as upload_settings
import app.settings.user_preferences as user_preferences
from database.models import Account, UserUploadPreferences
from routes.product_routes import api, body, number, sign_in
from routes.security import TrustedProxy, limit_auth
from database.models import ProxySettings
from urllib.parse import urlsplit
from flask.sessions import SecureCookieSessionInterface
from config.paths import static_dir
from config.diagnostics import resources
from database.models import SiteSettings


def create_app():
    from config.validation import validate_secret
    validate_secret(config.config.get("secret"))
    from database.migrations import require_current
    require_current(db._engine)
    static = static_dir()
    app = Flask(__name__, static_folder=None)
    app.config.update(SECRET_KEY=config.config["secret"], MAX_CONTENT_LENGTH=1024 * 1024,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      SESSION_COOKIE_SECURE=os.environ.get("GALLERY_COOKIE_SECURE", "false").lower() == "true",
                      PERMANENT_SESSION_LIFETIME=timedelta(days=7),
                      SESSION_COOKIE_NAME=os.environ.get("GALLERY_SESSION_COOKIE_NAME", "gallery_session"))
    class GallerySessionInterface(SecureCookieSessionInterface):
        def get_cookie_secure(self, application):
            if os.environ.get("GALLERY_COOKIE_SECURE"):
                return os.environ["GALLERY_COOKIE_SECURE"].lower() == "true"
            policy = db.session.get(ProxySettings, 1)
            return bool(policy.secure_cookie and request.is_secure)

    app.session_interface = GallerySessionInterface()
    app.wsgi_app = TrustedProxy(app.wsgi_app, os.environ.get("GALLERY_TRUSTED_PROXIES", "").split(","), db._engine)
    from routes import library, identity_discovery, operations, media_admin  # noqa: F401
    app.register_blueprint(api)
    from routes.metadata_routes import api as metadata_api
    from routes.metadata_automation_routes import api as metadata_automation_api
    from routes.local_tag_routes import api as local_tag_api
    from routes.tag_governance_routes import api as tag_governance_api
    from routes.directory_import_routes import api as directory_import_api
    from routes.background_routes import api as background_api
    app.register_blueprint(metadata_api)
    app.register_blueprint(metadata_automation_api)
    app.register_blueprint(local_tag_api)
    app.register_blueprint(tag_governance_api)
    app.register_blueprint(directory_import_api)
    app.register_blueprint(background_api)
    root = config.config["data_dir"]

    @app.before_request
    def prepare():
        policy = db.session.get(ProxySettings, 1)
        try:
            host = urlsplit("//" + request.host).hostname
        except ValueError:
            abort(403, description="此 Host 未被站点允许。")
        if host not in set(policy.allowed_hosts) | {"localhost", "127.0.0.1"}:
            abort(403, description="此 Host 未被站点允许。")
        if policy.require_https and host not in ("localhost", "127.0.0.1") and not request.is_secure:
            abort(403, description="此站点要求使用 HTTPS。")
        if "Authorization" in request.headers:
            g.user, g.personal_token = personal_tokens.authenticate(db.session, db._engine,
                request.headers["Authorization"], request.method, request.endpoint,
                request.view_args.get("variant") if request.view_args else None)
            g.auth_kind = "bearer"
        else:
            g.auth_kind = "cookie" if cookie.get("uid") else "anonymous"
            g.user = db.session.get(User, cookie["uid"]) if cookie.get("uid") else None
            if g.user:
                account = db.session.get(Account, g.user.user_id)
                if not account or not account.enabled or cookie.get("sv") != account.session_version:
                    g.user = None
                    g.auth_kind = "anonymous"
                    cookie.pop("uid", None)
                    cookie.pop("sv", None)
        if request.endpoint in ("upload", "upload_default"):
            from app.settings.settings import get
            request.max_content_length = get(db.session).max_upload_bytes + 2 * 1024 * 1024
        elif request.endpoint == "upload_batch":
            from app.settings.upload_settings import get
            request.max_content_length = get(db.session).max_batch_bytes + 2 * 1024 * 1024
        elif request.endpoint == "gallery_product.admin_appearance":
            from app.settings.appearance import MAX_IMAGE_BYTES
            request.max_content_length = MAX_IMAGE_BYTES + 1024 * 1024
        elif request.endpoint == "gallery_product.admin_branding":
            from app.settings.branding import MAX_ASSET_BYTES
            request.max_content_length = MAX_ASSET_BYTES * 2 + 1024 * 1024
        elif request.endpoint == "gallery_product.admin_watermark_preview":
            request.max_content_length = 2 * 1024 * 1024 + 1024 * 1024
        if request.method not in ("GET", "HEAD", "OPTIONS") and g.auth_kind != "bearer":
            expected = cookie.get("csrf", "")
            if not expected or not secrets.compare_digest(expected, request.headers.get("X-CSRF-Token", "")):
                abort(403, description="会话已过期，请重新加载页面。")

    @app.after_request
    def headers(response):
        if request.path.startswith("/api/") and response.headers.get("Cache-Control") != "private, no-cache, must-revalidate":
            response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.teardown_request
    def close(error):
        db.session.rollback()
        db.session.remove()

    @app.errorhandler(HTTPException)
    def http_error(error):
        if isinstance(error, media.DuplicateUpload):
            return jsonify(error="duplicate", candidates=error.candidates, canKeep=True), 409
        payload = {"error": error.description}
        if hasattr(error, "error_code"):
            payload["errorCode"] = error.error_code
        response = jsonify(payload)
        response.status_code = error.code
        if error.code == 429 and getattr(error, "retry_after", None):
            response.headers["Retry-After"] = str(error.retry_after)
        return response

    @app.errorhandler(IntegrityError)
    def conflict(error):
        db.session.rollback()
        return jsonify(error="同一层已有这个名称，或数据已被修改。"), 409

    @app.errorhandler(Exception)
    def unavailable(error):
        # Do not log SQL parameters or connection URLs; keep failures distinct from empty lists.
        app.logger.error("Gallery request failed: %s", type(error).__name__)
        return jsonify(error="服务暂时无法完成请求，请稍后重试。"), 503 if isinstance(error, SQLAlchemyError) else 500

    def user_id(required=False):
        if required and not g.user:
            abort(401, description="请先登录。")
        return g.user.user_id if g.user else None

    @app.get("/api/gallery/session")
    def session_info():
        cookie.setdefault("csrf", secrets.token_urlsafe(32))
        return jsonify(user=accounts.serialize(g.user), csrf=cookie["csrf"],
                       needsSetup=not bool(db.session.scalar(sa.select(User.user_id).limit(1))))

    @app.get("/api/gallery/bootstrap/status")
    def bootstrap_status():
        return jsonify(needsSetup=not bool(db.session.scalar(sa.select(User.user_id).limit(1))),
                       authorizationRequired=True, **resources())

    @app.post("/api/gallery/setup")
    def setup():
        if db.session.scalar(sa.select(User.user_id).limit(1)):
            abort(409, description="站点已完成初始化，请直接登录。")
        bootstrap.require_token(request.remote_addr, request.headers.get("X-Gallery-Setup-Token"))
        data = body()
        if set(data) != {"siteName", "name", "password", "confirm"} or data["confirm"] is not True:
            abort(400, description="请填写站点和管理员并确认初始化。")
        site_name = data["siteName"]
        if not isinstance(site_name, str) or not 1 <= len(site_name.strip()) <= 120:
            abort(400, description="站点名称须为 1–120 个字。")
        db.session.execute(sa.text("SELECT pg_advisory_xact_lock(78124, 0)"))
        if db.session.scalar(sa.select(User.user_id).limit(1)):
            abort(409, description="站点已完成初始化，请直接登录。")
        db.session.get(SiteSettings, 1, with_for_update=True).name = site_name.strip()
        user = accounts.create_user(db.session, data, User.RANK_ADMINISTRATOR)
        version = db.session.get(Account, user.user_id).session_version
        db.session.commit()
        try:
            bootstrap.revoke()
        except OSError:
            app.logger.error("Bootstrap token cleanup failed after first administrator commit.")
        sign_in(user, version)
        return jsonify(user=accounts.serialize(user))

    @app.get("/api/gallery/admin/resources")
    def admin_resources():
        if not g.user:
            abort(401, description="请先登录。")
        if g.user.rank != User.RANK_ADMINISTRATOR:
            abort(403, description="仅限管理员操作。")
        return jsonify(resources(include_paths=True))

    @app.post("/api/gallery/login")
    def login():
        data = body()
        limit_auth(db._engine, "login", request.remote_addr, data.get("name"))
        user = accounts.login(db.session, data)
        version = db.session.get(Account, user.user_id).session_version
        db.session.commit()
        sign_in(user, version)
        return jsonify(user=accounts.serialize(user))

    @app.post("/api/gallery/logout")
    def logout():
        cookie.clear()
        return jsonify(ok=True)

    @app.post("/api/gallery/users")
    def add_user():
        user_id(True)
        if g.user.rank != User.RANK_ADMINISTRATOR:
            abort(403, description="仅限管理员操作。")
        user = accounts.create_user(db.session, body())
        db.session.commit()
        return jsonify(user=accounts.serialize(user)), 201

    @app.get("/api/gallery/albums")
    def list_albums():
        scope = request.args.get("scope", "mine" if g.user and request.args.get("parent") else "public")
        return jsonify(albums.list_children(db.session, number("parent"), user_id(),
                       scope, number("after", 0), number("limit", 24, 100)))

    @app.post("/api/gallery/albums")
    @app.patch("/api/gallery/albums/<int:album_id>")
    def save_album(album_id=None):
        result = albums.save_album(db.session, user_id(True), body(), album_id)
        db.session.commit()
        return jsonify(result), 200 if album_id else 201

    @app.get("/api/gallery/albums/<int:album_id>/media")
    def list_images(album_id):
        scope = request.args.get("scope", "mine" if g.user else "public")
        if scope not in ("public", "mine"):
            abort(400, description="相册范围无效。")
        if scope == "mine" and not g.user:
            abort(401, description="请先登录。")
        before, after = number("before"), number("after")
        if before is not None and after is not None:
            abort(400, description="before 和 after 不能同时使用。")
        limit = number("limit", maximum=100)
        if limit is None:
            from app.settings.upload_settings import get as upload_policy
            limit = upload_policy(db.session).list_page_size
        return jsonify(media.list_media(db.session, album_id, user_id() if scope == "mine" else None,
                                        before, limit, after=after))

    @app.post("/api/gallery/albums/<int:album_id>/media")
    def upload(album_id):
        uid = user_id(True)
        if "file" not in request.files:
            abort(400, description="请选择图片。")
        return jsonify(media.accept_upload(db.session, root, album_id, uid, request.files["file"],
                                          request.form.get("duplicateAction", "check"))), 201

    @app.post("/api/gallery/albums/<int:album_id>/media/batch")
    def upload_batch(album_id):
        uid = user_id(True)
        if request.form.get("confirm") != "true":
            abort(400, description="请确认批次上传。")
        albums.require_album(db.session, album_id, uid, write=True)
        policy = upload_settings.get(db.session)
        files = request.files.getlist("files")
        if not files or len(files) > policy.max_batch_files:
            abort(413, description="批次文件数超过站点上限。")
        action = request.form.get("duplicateAction", "check")
        if action not in ("check", "keep"):
            abort(400, description="重复图片操作无效。")
        total = 0
        for candidate in files:
            candidate.stream.seek(0, 2)
            total += candidate.stream.tell()
            candidate.stream.seek(0)
        if total > policy.max_batch_bytes:
            abort(413, description="批次总大小超过站点上限。")
        results = []
        for index, candidate in enumerate(files):
            try:
                item = media.accept_upload(db.session, root, album_id, uid, candidate, action)
                results.append({"index": index, "status": 201, "media": item})
            except HTTPException as error:
                db.session.rollback()
                result = {"index": index, "status": error.code, "error": error.description}
                if isinstance(error, media.DuplicateUpload):
                    result.update(error="duplicate", candidates=error.candidates, canKeep=True)
                results.append(result)
        return jsonify(results=results, created=sum(item["status"] == 201 for item in results),
                       failed=sum(item["status"] != 201 for item in results)), 207

    @app.post("/api/gallery/media/default")
    def upload_default():
        uid = user_id(True)
        preference = db.session.get(UserUploadPreferences, uid)
        if not preference or not user_preferences.valid_album(db.session, uid, preference.default_album_id):
            abort(409, description="默认相册不存在或已失效，请重新选择相册。")
        if "file" not in request.files:
            abort(400, description="请选择图片。")
        return jsonify(media.accept_upload(db.session, root, preference.default_album_id,
                                            uid, request.files["file"],
                                            request.form.get("duplicateAction", "check"))), 201

    @app.post("/api/gallery/media/<int:media_id>/retry")
    def retry(media_id):
        item = media.authorized_media(db.session, media_id, user_id(True), write=True)
        if item.status == "failed":
            item.status, item.error = "pending", None
            db.session.commit()
        return jsonify(media.serialize(item))

    @app.get("/api/gallery/media/<int:media_id>/<variant>")
    def file(media_id, variant):
        item = media.authorized_media(db.session, media_id, user_id())
        path, mime = media.media_file(root, item, variant)
        location = storage.media_location(db.session, item)
        etag = (hashlib.sha256(f"{item.post_id}:{item.variant_key}:{variant}".encode()).hexdigest()
                if variant != "original" else None)
        def cache_headers(response):
            response.set_etag(etag)
            response.headers["Cache-Control"] = "private, no-cache, must-revalidate"
            response.headers["Vary"] = "Cookie, Authorization"
            return response
        def unchanged():
            return etag and (request.if_none_match.star_tag or request.if_none_match.contains_weak(etag))
        if location["kind"] == "s3":
            category = "original" if variant == "original" else "variant"
            identifier = item.storage_key if category == "original" else item.variant_key
            result = storage.get_object(location, category, identifier,
                                        name=variant if category == "variant" else None)
            body = result["Body"]
            if unchanged():
                body.close()
                return cache_headers(Response(status=304))
            def chunks():
                try:
                    while chunk := body.read(1024 * 1024):
                        yield chunk
                finally:
                    body.close()
            if request.method == "HEAD":
                body.close()
                response = Response(status=200, mimetype=mime)
            else:
                response = Response(chunks(), mimetype=mime, direct_passthrough=True)
            response.content_length = result["ContentLength"]
            if variant == "original" and request.args.get("inline") != "1":
                response.headers.set("Content-Disposition", "attachment", filename=item.filename)
            return cache_headers(response) if etag else response
        if not path.is_file():
            abort(404, description="图片文件不存在。")
        if unchanged():
            return cache_headers(Response(status=304))
        response = send_file(path, mimetype=mime, conditional=False, etag=False,
                             as_attachment=variant == "original" and request.args.get("inline") != "1",
                             download_name=item.filename)
        response.headers.pop("Last-Modified", None)
        return cache_headers(response) if etag else response

    @app.get("/")
    def index():
        return send_file(static / "index.html")

    @app.get("/assets/<path:name>")
    def assets(name):
        from flask import send_from_directory
        return send_from_directory(static / "assets", name)

    @app.get("/<path:name>")
    def spa_path(name):
        if name.startswith(("api/", "data/", "assets/")):
            abort(404, description="页面不存在。")
        return send_file(static / "index.html")

    # Deliberately no upstream API or /data static mount: they lack album ACLs.
    return app
