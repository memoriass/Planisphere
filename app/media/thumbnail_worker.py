"""Persistent thumbnail jobs; run separately from the HTTP process."""
import logging
import shutil
import time
import uuid
from datetime import timedelta
from pathlib import Path

import sqlalchemy as sa
from szurubooru import db, config
from database.models import Album, Media, now
import app.albums.albums as albums
import app.albums.covers as covers
import app.storage.storage as storage
import app.media.transparency as transparency
import app.settings.upload_settings as upload_settings
import app.settings.watermark as watermark
from app.media import variants as variant_renderer
from app.storage import keys

log = logging.getLogger(__name__)


def run_one(root):
    session = db.session
    try:
        item = session.scalar(sa.select(Media).where(sa.or_(
            Media.status == "pending",
            sa.and_(Media.status == "processing", Media.lease_until < now())
        )).order_by(Media.post_id).with_for_update(skip_locked=True).limit(1))
        if item is None:
            session.rollback()
            return False
        claim = uuid.uuid4().hex
        item.status, item.claim = "processing", claim
        item.lease_until, item.attempts = now() + timedelta(minutes=5), item.attempts + 1
        media_id, key, album_id = item.post_id, item.storage_key, item.album_id
        policy = upload_settings.get(session)
        thumbnail_edge, preview_edge, quality = policy.thumbnail_edge, policy.preview_edge, policy.webp_quality
        watermark_settings = watermark.get(session)
        watermark_policy = watermark.values(watermark_settings)
        watermark_version = watermark_settings.version
        location = storage.media_location(session, item)
        session.commit()
        # No database transaction or HTTP request stays open while decoding images.
        variant_key = keys.new_variant_prefix(media_id, claim)
        folder = Path(root) / variant_key
        folder.mkdir(parents=True)
        remote_variants = []
        committed = False
        try:
            source_path = keys.original_path(root, key)
            if location["kind"] == "s3":
                source_path = folder / "source"
                response = storage.get_object(location, "original", key)
                body = response["Body"]
                try:
                    with source_path.open("wb") as handle:
                        shutil.copyfileobj(body, handle)
                finally:
                    body.close()
            analysis, animation_status, animation_error, names = variant_renderer.render(
                source_path, folder, thumbnail_edge, preview_edge, quality, watermark_policy)
            if location["kind"] == "s3":
                for name in names:
                    storage.put_file(location, "variant", variant_key, folder / f"{name}.webp", name=name)
                    remote_variants.append(name)
            owner_id = session.scalar(sa.select(Album.owner_id).where(Album.id == album_id))
            albums.lock_owner(session, owner_id)
            result = session.execute(sa.update(Media).where(
                Media.post_id == media_id, Media.claim == claim
            ).values(status="ready", ready_at=now(), variant_key=variant_key, error=None,
                     animation_status=animation_status, animation_error=animation_error,
                     lease_until=None, variant_watermark_version=watermark_version, **analysis))
            if result.rowcount:
                covers.refresh_ancestors(session, album_id)
                from app.maintenance.maintenance import mark_retry_result
                mark_retry_result(session, media_id, True)
                from app.metadata.metadata_automation import enqueue_ready
                enqueue_ready(session, media_id)
                from app.metadata.local_tag_policy import enqueue_ready as enqueue_local_tags
                enqueue_local_tags(session, media_id)
            session.commit()
            committed = True
            if result.rowcount == 0:
                for name in remote_variants:
                    storage.delete_object(location, "variant", variant_key, name)
            if location["kind"] == "s3" or result.rowcount == 0:
                shutil.rmtree(folder)
        except Exception:
            session.rollback()
            if committed:
                log.exception("Thumbnail cleanup failed for media %s", media_id)
                return True
            log.exception("Thumbnail job failed for media %s", media_id)
            for name in remote_variants:
                storage.delete_object(location, "variant", variant_key, name)
            shutil.rmtree(folder)
            failed = session.execute(sa.update(Media).where(Media.post_id == media_id, Media.claim == claim)
                                     .values(status="failed", error="缩略图处理失败，请重试。", lease_until=None))
            if failed.rowcount:
                from app.maintenance.maintenance import mark_retry_result
                mark_retry_result(session, media_id, False)
            session.commit()
        return True
    finally:
        session.remove()
