"""Additive review of WD candidates through the existing Szurubooru tag tables."""
import logging

from flask import abort
import sqlalchemy as sa
from werkzeug.exceptions import HTTPException

from szurubooru.model.post import PostTag
from szurubooru.model.tag import Tag, TagName
from szurubooru.model.tag_category import TagCategory
import app.metadata.local_tag_policy as local_tag_policy
import app.metadata.metadata_apply as metadata_apply
import app.metadata.metadata_jobs as metadata_jobs
import app.tags.tag_relations as tag_relations
from database.models import LocalTagCandidate, LocalTagJob, LocalTagPolicy, LocalTagRejection, Media

log = logging.getLogger(__name__)


def category_for(session, name, category):
    existing = tag_relations.resolve(tag_relations.name_index(session), name)
    if existing is not None:
        return None  # Reuse the existing tag and its manually maintained category/aliases.
    if category == "general":
        return None  # Existing default category.
    selected = session.scalar(sa.select(TagCategory).where(sa.func.lower(TagCategory.name).in_(
        ("角色", "character", "characters"))).order_by(TagCategory.tag_category_id).limit(1))
    if not selected:
        selected = TagCategory(name="角色")
        selected.default, selected.color, selected.order = False, "#b16b96", 2
        session.add(selected)
        session.flush()
    return selected.tag_category_id


def apply_one(session, owner_id, candidate, *, automatic=False):
    job = session.get(LocalTagJob, candidate.job_id, with_for_update=True)
    policy = session.get(LocalTagPolicy, owner_id)
    media = metadata_jobs.allowed_media(session, candidate.media_id, owner_id)
    if (not job or job.owner_id != owner_id or not policy or not policy.active or
            job.policy_version != policy.active_version or not local_tag_policy.in_scope(session, media, policy)):
        abort(409, description="候选已不在当前独立打标策略范围。")
    if candidate.status != "pending":
        abort(409, description="打标候选已处理。")
    if session.get(LocalTagRejection, (candidate.media_id, candidate.model_revision,
                                       candidate.category, candidate.name)):
        abort(409, description="此模型标签已被拒绝。")
    if automatic and (policy.active["reviewMode"] != "auto_general" or candidate.category != "general"):
        abort(409, description="此类别须人工审核。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78126, 0)"))
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    category_id = category_for(session, candidate.name, candidate.category)
    tag_ids = metadata_apply.append_tags(session, media.post_id, [{"name": candidate.name}],
                                          category_id=category_id)
    candidate.status = "applied" if tag_ids else "no_change"
    session.flush()
    return {"candidateId": candidate.id, "status": candidate.status, "tagIds": tag_ids}


def reject_one(session, owner_id, candidate):
    job = session.get(LocalTagJob, candidate.job_id)
    policy = session.get(LocalTagPolicy, owner_id)
    media = metadata_jobs.allowed_media(session, candidate.media_id, owner_id)
    if (not job or job.owner_id != owner_id or not policy or not policy.active or
            job.policy_version != policy.active_version or not local_tag_policy.in_scope(session, media, policy)):
        abort(409, description="候选已不在当前独立打标策略范围。")
    if candidate.status == "rejected":
        return {"candidateId": candidate.id, "status": "rejected"}
    if candidate.status != "pending":
        abort(409, description="打标候选已处理。")
    key = (candidate.media_id, candidate.model_revision, candidate.category, candidate.name)
    if not session.get(LocalTagRejection, key):
        session.add(LocalTagRejection(media_id=candidate.media_id,
            model_revision=candidate.model_revision, category=candidate.category,
            name=candidate.name, rejected_by=owner_id))
    session.execute(sa.update(LocalTagCandidate).where(
        LocalTagCandidate.media_id == candidate.media_id,
        LocalTagCandidate.model_revision == candidate.model_revision,
        LocalTagCandidate.category == candidate.category,
        LocalTagCandidate.name == candidate.name,
        LocalTagCandidate.status == "pending").values(status="rejected"))
    session.flush()
    return {"candidateId": candidate.id, "status": "rejected"}


def store(session, job, predictions, *, automatic=False):
    seen, candidates = set(), []
    for prediction in predictions:
        name = metadata_apply.normalize_tag(prediction["name"])
        category = prediction["category"]
        if not name or category not in ("general", "character") or (category, name) in seen:
            continue
        seen.add((category, name))
        rejected = session.get(LocalTagRejection, (job.media_id, job.model_revision, category, name))
        candidate = LocalTagCandidate(job_id=job.id, media_id=job.media_id,
            model_revision=job.model_revision, name=name, category=category,
            score=prediction["score"], status="rejected" if rejected else "pending")
        session.add(candidate)
        candidates.append(candidate)
    session.flush()
    if automatic:
        for candidate in candidates:
            if candidate.status == "pending" and candidate.category == "general":
                apply_one(session, job.owner_id, candidate, automatic=True)
    return candidates


def batch(session, owner_id, data):
    if (not isinstance(data, dict) or set(data) != {"confirm", "actions"} or
            data["confirm"] is not True or not isinstance(data["actions"], list) or
            not 1 <= len(data["actions"]) <= 20):
        abort(400, description="请选择 1–20 个标签候选并确认。")
    seen = set()
    for action in data["actions"]:
        if (not isinstance(action, dict) or set(action) != {"candidateId", "decision"} or
                type(action["candidateId"]) is not int or action["candidateId"] <= 0 or
                action["candidateId"] in seen or action["decision"] not in ("accept", "reject")):
            abort(400, description="标签审批项目无效或重复。")
        seen.add(action["candidateId"])
    outcomes = []
    for action in data["actions"]:
        try:
            with session.begin_nested():
                candidate = session.get(LocalTagCandidate, action["candidateId"], with_for_update=True)
                if not candidate:
                    abort(404, description="找不到标签候选。")
                result = (apply_one(session, owner_id, candidate) if action["decision"] == "accept"
                          else reject_one(session, owner_id, candidate))
            outcomes.append(result)
        except HTTPException as error:
            outcomes.append({"candidateId": action["candidateId"], "status": "failed",
                             "error": error.description})
        except Exception:
            log.exception("Local tag review item failed")
            outcomes.append({"candidateId": action["candidateId"], "status": "failed",
                             "error": "此标签未处理，请稍后重试。"})
    return {"items": outcomes}


def media_view(session, owner_id, media_id):
    metadata_jobs.allowed_media(session, media_id, owner_id)
    jobs = list(session.scalars(sa.select(LocalTagJob).where(
        LocalTagJob.owner_id == owner_id, LocalTagJob.media_id == media_id)
        .order_by(LocalTagJob.created_at.desc()).limit(5)))
    ids = [job.id for job in jobs]
    candidates = list(session.scalars(sa.select(LocalTagCandidate).where(
        LocalTagCandidate.job_id.in_(ids)).order_by(LocalTagCandidate.score.desc()))) if ids else []
    tags = list(session.execute(sa.select(Tag.tag_id, TagName.name, TagCategory.name).join(
        TagName, sa.and_(TagName.tag_id == Tag.tag_id, TagName.order == 0)).join(
        TagCategory, TagCategory.tag_category_id == Tag.category_id).join(
        PostTag, PostTag.tag_id == Tag.tag_id).where(PostTag.post_id == media_id)
        .order_by(TagName.name)))
    return {"mediaId": media_id,
            "tags": [{"tagId": tag_id, "name": name, "categoryName": category}
                     for tag_id, name, category in tags],
            "tasks": [{"id": job.id, "status": job.status, "error": job.error,
                       "modelRevision": job.model_revision, "durationMs": job.duration_ms}
                      for job in jobs],
            "candidates": [{"id": item.id, "name": item.name, "category": item.category,
                            "score": item.score, "modelRevision": item.model_revision,
                            "status": item.status} for item in candidates]}


def tasks(session, owner_id, state, after, limit):
    if state not in ("review", "failed", "recent") or not 1 <= limit <= 50:
        abort(400, description="打标任务查询无效。")
    query = sa.select(LocalTagJob, Media.filename).join(Media, Media.post_id == LocalTagJob.media_id).where(
        LocalTagJob.owner_id == owner_id)
    if state == "failed":
        query = query.where(LocalTagJob.status == "failed")
    elif state == "review":
        query = query.where(sa.exists(sa.select(LocalTagCandidate.id).where(
            LocalTagCandidate.job_id == LocalTagJob.id,
            LocalTagCandidate.status == "pending")))
    if after:
        cursor = session.get(LocalTagJob, after)
        if not cursor or cursor.owner_id != owner_id:
            abort(400, description="打标任务游标无效。")
        query = query.where(sa.tuple_(LocalTagJob.created_at, LocalTagJob.id) <
                            sa.tuple_(cursor.created_at, cursor.id))
    rows = list(session.execute(query.order_by(LocalTagJob.created_at.desc(),
        LocalTagJob.id.desc()).limit(limit + 1)))
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [{"id": item.id, "mediaId": item.media_id, "mediaName": filename,
                       "status": item.status, "error": item.error,
                       "candidateCount": item.candidate_count, "createdAt": item.created_at.isoformat(),
                       "modelRevision": item.model_revision, "durationMs": item.duration_ms}
                      for item, filename in rows],
            "next": rows[-1][0].id if more else None}
