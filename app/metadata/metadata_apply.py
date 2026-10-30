"""Explicit, additive candidate review; real Szurubooru tag relations are updated."""
from datetime import datetime, timezone
import re

from flask import abort
import sqlalchemy as sa

from szurubooru.model.post import Post, PostTag
from szurubooru.model.tag import Tag, TagName
from szurubooru.model.tag_category import TagCategory
import app.metadata.metadata_jobs as metadata_jobs
import app.metadata.metadata_providers as metadata_providers
import app.tags.tag_relations as tag_relations
from database.models import ArtworkMetadata, MetadataAppliedChange, MetadataCandidate, MetadataRejection

FIELDS = {"title": "title", "creatorName": "creator_name", "sourceProvider": "source_provider",
          "sourceId": "source_id", "sourceUrl": "source_url"}


def normalize_tag(value):
    if not isinstance(value, str):
        return None
    name = re.sub(r"\s+", "_", value.strip().casefold())
    if not 1 <= len(name) <= 128 or any(ord(char) < 32 for char in name):
        return None
    return name


def append_tags(session, media_id, values, *, category_id=None):
    # Serialize tag creation; additions never remove or replace manually attached tags.
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78126, 0)"))
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    session.execute(sa.select(Post.post_id).where(Post.post_id == media_id).with_for_update()).scalar_one()
    attached_ids = set(session.scalars(sa.select(PostTag.tag_id).where(PostTag.post_id == media_id)))
    names = tag_relations.name_index(session)
    category = session.get(TagCategory, category_id) if category_id is not None else None
    if not category:
        category = session.scalar(sa.select(TagCategory).where(TagCategory.default.is_(True)).limit(1))
    if not category:
        category = session.scalar(sa.select(TagCategory).order_by(TagCategory.tag_category_id).limit(1))
    if not category:
        category = TagCategory(name="通用")
        category.default, category.color, category.order = True, "#808080", 1
        session.add(category)
        session.flush()
    added = []
    for candidate in values[:100]:
        name = normalize_tag(candidate.get("name") if isinstance(candidate, dict) else None)
        if not name:
            continue
        tag_id = tag_relations.resolve(names, name)
        if tag_id is None:
            tag = Tag()
            tag.category_id = category.tag_category_id
            tag.creation_time = datetime.now(timezone.utc).replace(tzinfo=None)
            tag.version = 1
            session.add(tag)
            session.flush()
            tag_name = TagName(name, 0)
            tag_name.tag_id = tag.tag_id
            session.add(tag_name)
            session.flush()
            tag_id = tag.tag_id
            names[tag_relations.normalized_name(name)] = tag_id
        for applied_id in tag_relations.implied_ids(session, [tag_id]):
            if applied_id not in attached_ids:
                session.add(PostTag(media_id, applied_id))
                attached_ids.add(applied_id)
                added.append(applied_id)
    return added


def apply(session, admin_id, media_id, candidate_id, data, *, automatic=False, policy_version=None):
    if (set(data) != {"version", "fields", "confirm"} or data["confirm"] is not True or
            type(data["version"]) is not int or not isinstance(data["fields"], list) or
            not data["fields"] or len(set(data["fields"])) != len(data["fields"]) or
            any(field not in {*FIELDS, "tags"} for field in data["fields"])):
        abort(400, description="请选择候选字段并确认应用。")
    metadata_jobs.allowed_media(session, media_id, admin_id)
    candidate = session.get(MetadataCandidate, candidate_id, with_for_update=True)
    if not candidate or candidate.media_id != media_id:
        abort(404, description="找不到此图片的候选。")
    if candidate.status != "pending":
        abort(409, description="候选已处理，请刷新列表。")
    digest = candidate.fingerprint or metadata_jobs.fingerprint({
        "provider": candidate.provider, "matchedBy": candidate.matched_by, "values": candidate.values})
    if session.get(MetadataRejection, (media_id, candidate.provider, digest)):
        abort(409, description="此候选已被拒绝，不能应用。")
    record = session.get(ArtworkMetadata, media_id, with_for_update=True)
    version = record.version if record else 0
    if version != data["version"]:
        abort(409, description="作品资料版本已改变，请重新加载。")
    source_fields = {"sourceProvider", "sourceId", "sourceUrl"}
    selected_source = source_fields.intersection(data["fields"])
    if selected_source:
        proposed_provider = candidate.values.get("sourceProvider")
        current_provider = record.source_provider if record else None
        current_id = record.source_id if record else None
        current_url = record.source_url if record else None
        proposed_id = candidate.values.get("sourceId")
        proposed_url = candidate.values.get("sourceUrl")
        pixiv_match = metadata_providers.PIXIV.search(proposed_url) if proposed_url else None
        if (current_provider and proposed_provider != current_provider or
                current_url and proposed_url != current_url or
                current_id and proposed_id != current_id or
                (selected_source - {"sourceProvider"} and not current_provider and
                 ("sourceProvider" not in selected_source or not proposed_provider)) or
                (proposed_provider == "pixiv" and proposed_id and proposed_url and
                 (not pixiv_match or pixiv_match.group(1) != proposed_id))):
            abort(409, description="来源平台或已有来源不一致，请先人工核对。")
    applied, skipped, tag_ids = [], [], []
    for field in data["fields"]:
        if field == "tags":
            tag_ids = append_tags(session, media_id, candidate.values.get("tags") or [])
            if tag_ids:
                applied.append("tags")
            else:
                skipped.append("tags")
            continue
        value = candidate.values.get(field)
        current = getattr(record, FIELDS[field]) if record else None
        if value is None or current not in (None, ""):
            skipped.append(field)
            continue
        if not record:
            record = ArtworkMetadata(post_id=media_id)
            session.add(record)
        setattr(record, FIELDS[field], value)
        applied.append(field)
    if record and any(field != "tags" for field in applied):
        record.version = version + 1
        record.status, record.origin = "reviewed", "automatic" if automatic else "manual"
        record.manually_edited = record.manually_edited or not automatic
        if automatic:
            record.automation_provider = candidate.provider
    if applied:
        session.add(MetadataAppliedChange(media_id=media_id, provider=candidate.provider,
            automatic=automatic, policy_version=policy_version if automatic else None,
            fields=applied, tag_ids=tag_ids))
    unresolved = automatic and any(
        value and (field not in data["fields"] or field in skipped and
                   field != "tags" and getattr(record, FIELDS[field]) != value)
        for field, value in candidate.values.items() if field in {*FIELDS, "tags"})
    if applied and not unresolved:
        candidate.status = "applied"
    session.flush()
    return {"appliedFields": applied, "skippedFields": skipped,
            "metadataVersion": record.version if record else version,
            "status": "applied" if applied else "no_change"}


def reject(session, admin_id, media_id, candidate_id, version):
    metadata_jobs.allowed_media(session, media_id, admin_id)
    candidate = session.get(MetadataCandidate, candidate_id, with_for_update=True)
    if not candidate or candidate.media_id != media_id:
        abort(404, description="找不到此图片的候选。")
    if candidate.status == "rejected":
        return {"status": "rejected", "candidateId": candidate.id}
    if candidate.status != "pending":
        abort(409, description="候选已处理，请刷新列表。")
    record = session.get(ArtworkMetadata, media_id, with_for_update=True)
    if type(version) is not int or version != (record.version if record else 0):
        abort(409, description="作品资料版本已改变，请重新加载。")
    digest = candidate.fingerprint or metadata_jobs.fingerprint({
        "provider": candidate.provider, "matchedBy": candidate.matched_by, "values": candidate.values})
    if not session.get(MetadataRejection, (media_id, candidate.provider, digest)):
        session.add(MetadataRejection(media_id=media_id, provider=candidate.provider,
                                      fingerprint=digest, rejected_by=admin_id))
    for existing in session.scalars(sa.select(MetadataCandidate).where(
            MetadataCandidate.media_id == media_id, MetadataCandidate.provider == candidate.provider,
            MetadataCandidate.status == "pending")):
        existing_digest = existing.fingerprint or metadata_jobs.fingerprint({
            "provider": existing.provider, "matchedBy": existing.matched_by, "values": existing.values})
        if existing_digest == digest:
            existing.fingerprint, existing.status = digest, "rejected"
    session.flush()
    return {"status": "rejected", "candidateId": candidate.id}


def apply_automatic(session, owner_id, media_id, candidate, rules, policy_version):
    if candidate.provider == "filename" and candidate.matched_by == "filename" and candidate.score == 1.0 and rules["filenameFields"]:
        fields = [field for field in FIELDS if candidate.values.get(field)]
    elif candidate.provider == "danbooru" and candidate.matched_by == "md5" and candidate.score == 1.0 and rules["exactMd5Source"]:
        fields = [field for field in ("sourceProvider", "sourceId", "sourceUrl") if candidate.values.get(field)]
    elif candidate.provider == "vision" and rules["visionTags"] and candidate.values.get("tags"):
        fields = ["tags"]
    else:
        return None
    if not fields:
        return None
    record = session.get(ArtworkMetadata, media_id)
    if any(field in fields for field in ("sourceProvider", "sourceId", "sourceUrl")) and record:
        proposed = candidate.values
        if (record.source_provider and record.source_provider != proposed.get("sourceProvider") or
                record.source_id and record.source_id != proposed.get("sourceId") or
                record.source_url and record.source_url != proposed.get("sourceUrl")):
            return None
    return apply(session, owner_id, media_id, candidate.id,
                 {"version": record.version if record else 0, "fields": fields, "confirm": True},
                 automatic=True, policy_version=policy_version)
