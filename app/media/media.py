import hashlib
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from flask import abort
from PIL import Image, UnidentifiedImageError, features
from werkzeug.exceptions import Conflict

from szurubooru.model import Post, User
from szurubooru.model.post import PostTag
from szurubooru.model.tag import TagName
from app.albums.albums import require_album
from database.models import Account, Album, Media, UploadGroup
import app.settings.groups as groups
import app.settings.settings as settings
import app.storage.storage as storage
import app.settings.upload_settings as upload_settings
from app.storage import keys
from app.media.variants import MAX_DECODED_PIXELS, MAX_FRAMES
from config.paths import temp_dir

FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}
if features.check("avif"):
    FORMATS["AVIF"] = "image/avif"
Image.MAX_IMAGE_PIXELS = 40_000_000


class DuplicateUpload(Conflict):
    def __init__(self, candidates):
        super().__init__(description="发现相同原图，请确认是否保留独立副本。")
        self.candidates = candidates


def accept_upload(session, root, album_id, user_id, upload, duplicate_action="check", *, before_commit=None):
    if duplicate_action not in ("check", "keep"):
        abort(400, description="重复图片操作无效。")
    require_album(session, album_id, user_id, write=True)
    policy = upload_settings.get(session)
    if not policy.enabled:
        abort(403, description="本站目前已暂停上传。")
    site = settings.get(session)
    preliminary_account = session.get(Account, user_id)
    if not preliminary_account or not preliminary_account.enabled:
        abort(401, description="账号已停用。")
    maximum, allowed_formats = groups.upload_limits(session, preliminary_account, site, policy)
    resource_id = uuid.uuid4().hex
    staging = temp_dir() / "uploads"
    staging.mkdir(parents=True, exist_ok=True)
    staged = staging / resource_id
    dest = incoming = None
    digest = hashlib.sha1()
    digest_sha256 = hashlib.sha256()
    size = 0
    stored_remotely = False
    committed = False
    location_config = None
    try:
        with staged.open("xb") as handle:
            while chunk := upload.stream.read(1024 * 1024):
                size += len(chunk)
                if size > maximum:
                    abort(413, description="图片超过当前账号的单文件上限。")
                handle.write(chunk)
                digest.update(chunk)
                digest_sha256.update(chunk)
        try:
            with Image.open(staged) as image:
                format_name = image.format
                mime = FORMATS.get(format_name)
                if not mime or format_name not in allowed_formats:
                    abort(400, description="当前账号不允许上传这种图片格式。")
                if image.width * image.height > policy.max_pixels:
                    abort(400, description="图片超过站点像素上限。")
                width, height = image.size
                image.verify()
            with Image.open(staged) as checked:
                count = getattr(checked, "n_frames", 1)
                # Fully decode bounded animation now; larger originals may still
                # be stored with an explicit static-only preview in the worker.
                length = count if count <= MAX_FRAMES and width * height * count <= MAX_DECODED_PIXELS else 1
                for index in range(length):
                    checked.seek(index)
                    checked.load()
        except (UnidentifiedImageError, OSError, EOFError, ValueError, Image.DecompressionBombError):
            abort(400, description="文件不是可读取的图片。")
        if duplicate_action == "check":
            candidates = exact_candidates(session, user_id, digest_sha256.hexdigest(), size)
            if candidates:
                raise DuplicateUpload(candidates)
        account = session.get(Account, user_id, with_for_update=True, populate_existing=True)
        if not account or not account.enabled:
            abort(401, description="账号已停用。")
        session.get(UploadGroup, account.group_id, with_for_update={"read": True}, populate_existing=True)
        current_maximum, current_formats = groups.upload_limits(session, account, site, policy)
        if size > current_maximum or format_name not in current_formats:
            abort(409, description="上传期间角色组限制已变更，请重新选择图片。")
        quota = groups.effective_quota(session, account)
        if quota is not None and account.used_bytes + size > quota:
            abort(409, description="当前账号的可用上传配额不足，请联系管理员调整配额。")
        groups.check_upload_throttle(session, account)
        location = storage.choose_upload(session, account)
        location = storage.ensure_capacity(session, location, size)
        location_config = storage.snapshot(location)
        key = keys.new_original_key(user_id, resource_id, format_name)
        if location_config["kind"] == "s3":
            storage.put_file(location_config, "original", key, staged, mime=mime)
            stored_remotely = True
        else:
            dest = keys.original_path(root, key)
            dest.parent.mkdir(parents=True, exist_ok=True)
            incoming = dest.with_name(dest.name + ".pending")
            shutil.copyfile(staged, incoming)
            incoming.replace(dest)
        account.used_bytes += size
        # Core insert intentionally avoids legacy ORM hooks that synchronously run FFmpeg.
        # This is still the upstream Post record, not a second image catalogue.
        post_id = session.execute(sa.insert(Post.__table__).values(
            user_id=user_id, version=1, creation_time=datetime.now(timezone.utc).replace(tzinfo=None),
            safety="safe", type="image", checksum=digest.hexdigest(),
            file_size=size, **{"image_width": width, "image_height": height,
                              "mime-type": mime, "flags": ""}
        ).returning(Post.post_id)).scalar_one()
        filename = (upload.filename or "image").replace("\\", "/").split("/")[-1][:255]
        item = Media(post_id=post_id, album_id=album_id, filename=filename,
                     storage_key=key, storage_location_id=location.id,
                     mime=mime, width=width, height=height, sha256=digest_sha256.hexdigest())
        session.add(item)
        session.flush()
        if before_commit is not None:
            before_commit(session, item)
        result = serialize(item)
        session.commit()
        committed = True
        return result
    except Exception:
        session.rollback()
        if not committed and dest is not None:
            dest.unlink(missing_ok=True)
        if stored_remotely and not committed:
            storage.delete_object(location_config, "original", key)
        raise
    finally:
        staged.unlink(missing_ok=True)
        if incoming is not None:
            incoming.unlink(missing_ok=True)


def exact_candidates(session, user_id, sha256, size):
    """Only the owner's and fully public media can be disclosed at upload time."""
    import app.search.search as search
    from szurubooru.model import Post
    own = sa.select(Media.post_id).join(Album).join(Post, Post.post_id == Media.post_id).where(
        Album.owner_id == user_id, Media.status != "trashed", Media.sha256 == sha256, Post.file_size == size)
    public, _ = search.public_query()
    public = public.join(Post, Post.post_id == Media.post_id).where(
        Media.sha256 == sha256, Post.file_size == size).with_only_columns(Media.post_id)
    ids = list(session.scalars(sa.union(own, public).limit(5)))
    visible = visible_candidates(session, ids, user_id)
    return [serialize(visible[media_id]) for media_id in ids if media_id in visible]


def visible_candidates(session, ids, user_id):
    """Recheck current ACL in the final batched read before serialization."""
    if not ids:
        return {}
    import app.search.search as search
    own = sa.select(Media.post_id).join(Album).where(
        Album.owner_id == user_id, Media.status != "trashed")
    public, _ = search.public_query()
    allowed = sa.union(own, public.with_only_columns(Media.post_id)).subquery()
    rows = session.scalars(sa.select(Media).join(
        allowed, allowed.c.post_id == Media.post_id).where(Media.post_id.in_(ids))).all()
    return {item.post_id: item for item in rows}


def serialize(item, can_edit=False):
    from app.media.artwork import fields
    base = f"/api/gallery/media/{item.post_id}"
    owner = item.album.owner
    return {"id": item.post_id, "albumId": item.album_id, "name": item.filename, **fields(item),
            "uploadOwner": {"id": owner.user_id, "name": owner.name}, "canEdit": can_edit,
            "createdAt": item.created_at.isoformat(),
            "width": item.width, "height": item.height, "status": item.status,
            "hasAlpha": item.has_alpha, "alphaState": item.alpha_state, "alphaError": item.alpha_error,
            "animated": item.animated,
            "animationStatus": item.animation_status or "none",
            "animationReason": item.animation_error,
            "animationPreview": base + "/animation" if item.animation_status == "ready" else None,
            "error": item.error, "thumbnail": base + "/thumb" if item.status == "ready" else None,
            "preview": base + "/preview" if item.status == "ready" else None,
            "original": base + "/original"}


def list_media(session, album_id, user_id, before, limit, after=None):
    require_album(session, album_id, user_id)
    query = sa.select(Media).options(
        sa.orm.joinedload(Media.album).joinedload(Album.owner), sa.orm.joinedload(Media.artwork)
    ).where(Media.album_id == album_id, Media.status != "trashed")
    if after:
        rows = list(session.scalars(query.where(Media.post_id > after)
                                    .order_by(Media.post_id.asc()).limit(limit + 1)))
        more = len(rows) > limit
        rows = list(reversed(rows[:limit]))
        return {"items": [serialize(item, can_edit=bool(user_id and item.album.owner_id == user_id)) for item in rows],
                "next": None, "previous": rows[0].post_id if more else None}
    if before:
        query = query.where(Media.post_id < before)
    rows = list(session.scalars(query.order_by(Media.post_id.desc()).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [serialize(item, can_edit=bool(user_id and item.album.owner_id == user_id)) for item in rows],
            "next": rows[-1].post_id if more else None, "previous": None}


def authorized_media(session, media_id, user_id, write=False):
    item = session.get(Media, media_id)
    if not item or (item.status == "trashed" and not write):
        abort(404, description="找不到图片，或你没有访问权限。")
    require_album(session, item.album_id, user_id, write=write)
    return item




def details(session, media_id, user_id):
    item = session.get(Media, media_id)
    if not item or item.status == "trashed":
        abort(404, description="找不到图片，或你没有访问权限。")
    path = require_album(session, item.album_id, user_id)
    size, owner, source = session.execute(sa.select(Post.file_size, User.name, Post.source).select_from(Post)
        .join(Media, Media.post_id == Post.post_id).join(Album, Album.id == Media.album_id)
        .join(User, User.user_id == Album.owner_id).where(Media.post_id == media_id)).one()
    formal_tags = list(session.execute(sa.select(TagName.tag_id, TagName.name)
        .join(PostTag, PostTag.tag_id == TagName.tag_id)
        .where(PostTag.post_id == media_id, TagName.order == 0).order_by(TagName.name)))
    return {**serialize(item, can_edit=bool(user_id and item.album.owner_id == user_id)),
            "sizeBytes": size, "mime": item.mime, "createdAt": item.created_at.isoformat(),
            "albumId": item.album_id, "ownerName": owner,
            "source": source, "tags": [name for _, name in formal_tags],
            "tagIds": [tag_id for tag_id, _ in formal_tags],
            "albumPath": [{"id": a["id"], "name": a["name"]} for a in path]}


def media_file(root, item, variant):
    if variant == "original":
        return keys.original_path(root, item.storage_key), item.mime
    if variant not in ("thumb", "preview", "animation") or item.status != "ready":
        abort(404, description="图片尚未生成此预览，或文件不存在。")
    if variant == "animation" and item.animation_status != "ready":
        abort(404, description="此图片没有可播放的动画预览。")
    return keys.variant_path(root, item.variant_key, variant), "image/webp"
