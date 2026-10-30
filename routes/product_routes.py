"""Product API wiring. Validation and writes live in service modules."""
import json
from io import BytesIO
from flask import Blueprint, abort, g, jsonify, request, send_file, session as cookie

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

api = Blueprint("gallery_product", __name__, url_prefix="/api/gallery")


def body():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400, description="请提供 JSON 对象。")
    return data


def number(name, default=None, maximum=None):
    value = request.args.get(name)
    if value is None:
        return default
    try:
        result = int(value)
        if result < 1 or (maximum and result > maximum):
            raise ValueError()
        return result
    except ValueError:
        abort(400, description="分页参数无效。")


def require_user(admin=False):
    if not g.user:
        abort(401, description="请先登录。")
    if admin and g.user.rank != User.RANK_ADMINISTRATOR:
        abort(403, description="仅限管理员操作。")
    return g.user


def sign_in(user, version):
    cookie["uid"], cookie["sv"] = user.user_id, version
