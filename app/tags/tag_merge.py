"""Versioned tag merge preview and transactional reference rewrites."""
from datetime import timedelta
import hashlib
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from flask import abort

from szurubooru.model.post import PostTag
from szurubooru.model.tag import Tag, TagName, TagSuggestion, TagImplication
from database.models import PublishedTag, StyleTag, TagMergePreview, TagRedirect, now
import app.tags.tag_governance as tag_governance


RELATIONS = (TagSuggestion, TagImplication)


def tag_versions(session, source_id, target_id, *, lock=False):
    if type(source_id) is not int or type(target_id) is not int or source_id < 1 or target_id < 1 or source_id == target_id:
        abort(400, description="请选择两个不同的正式标签。")
    query = sa.select(Tag.tag_id, Tag.version).where(Tag.tag_id.in_([source_id, target_id])).order_by(Tag.tag_id)
    if lock:
        query = query.with_for_update()
    versions = dict(session.execute(query).all())
    if set(versions) != {source_id, target_id}:
        abort(404, description="正式标签不存在。")
    return versions


def fingerprint(session, source_id, target_id, versions):
    digest = hashlib.sha256()
    digest.update(repr(sorted(versions.items())).encode())
    checks = (
        sa.select(TagName.tag_id, TagName.order, TagName.name).where(
            TagName.tag_id.in_([source_id, target_id])).order_by(TagName.tag_id, TagName.order),
        sa.select(PostTag.tag_id, PostTag.post_id).where(
            PostTag.tag_id.in_([source_id, target_id])).order_by(PostTag.tag_id, PostTag.post_id),
        sa.select(StyleTag.tag_id, StyleTag.style_id).where(
            StyleTag.tag_id.in_([source_id, target_id])).order_by(StyleTag.tag_id, StyleTag.style_id),
        sa.select(PublishedTag.tag_id).where(PublishedTag.tag_id.in_([source_id, target_id]))
          .order_by(PublishedTag.tag_id),
        *(sa.select(model.parent_id, model.child_id).where(sa.or_(
            model.parent_id.in_([source_id, target_id]), model.child_id.in_([source_id, target_id])))
          .order_by(model.parent_id, model.child_id) for model in RELATIONS),
    )
    for index, statement in enumerate(checks):
        digest.update(str(index).encode())
        for row in session.execute(statement):
            digest.update(repr(tuple(row)).encode())
            digest.update(b"\n")
    return digest.hexdigest()


def redirected_edges(session, model, source_id, target_id):
    edges = set(session.execute(sa.select(model.parent_id, model.child_id)))
    rewritten = {(target_id if parent == source_id else parent,
                  target_id if child == source_id else child) for parent, child in edges}
    rewritten = {edge for edge in rewritten if edge[0] != edge[1]}
    graph = {}
    for parent, child in rewritten:
        graph.setdefault(parent, set()).add(child)
    state = {}
    def walk(start):
        state[start] = 1
        pending = [(start, iter(graph.get(start, ())))]
        while pending:
            node, children = pending[-1]
            child = next(children, None)
            if child is None:
                state[node] = 2
                pending.pop()
            elif state.get(child) == 1:
                abort(409, description="合并后标签关系会形成循环。")
            elif state.get(child) != 2:
                state[child] = 1
                pending.append((child, iter(graph.get(child, ()))))
    for node in graph:
        if node not in state:
            walk(node)
    affected = {(parent, child) for parent, child in edges if source_id in (parent, child)}
    return affected, {(target_id if parent == source_id else parent,
                       target_id if child == source_id else child)
                      for parent, child in affected if (target_id if parent == source_id else parent) !=
                                                     (target_id if child == source_id else child)}


def summary(session, source_id, target_id):
    source = tag_governance.get_tag(session, source_id)
    target = tag_governance.get_tag(session, target_id)
    combined_names = {tag_governance.normalized_name(name) for name in
                      [*source["names"], *target["names"]]}
    if len(combined_names) > 20:
        abort(409, description="合并后主名与别名超过 20 个，请先整理标签名称。")
    target_posts = sa.orm.aliased(PostTag)
    overlap = session.scalar(sa.select(sa.func.count()).select_from(PostTag)
        .join(target_posts, target_posts.post_id == PostTag.post_id)
        .where(PostTag.tag_id == source_id, target_posts.tag_id == target_id)) or 0
    source_styles = set(session.scalars(sa.select(StyleTag.style_id).where(StyleTag.tag_id == source_id)))
    target_styles = set(session.scalars(sa.select(StyleTag.style_id).where(StyleTag.tag_id == target_id)))
    relation_edges = {}
    for name, model in (("suggestions", TagSuggestion), ("implications", TagImplication)):
        affected = sorted(set(session.execute(sa.select(model.parent_id, model.child_id)
            .where(sa.or_(model.parent_id == source_id, model.child_id == source_id)))))
        existing = set(session.execute(sa.select(model.parent_id, model.child_id)
            .where(model.parent_id != source_id, model.child_id != source_id)))
        changes = []
        for parent, child in affected:
            next_parent = target_id if parent == source_id else parent
            next_child = target_id if child == source_id else child
            if next_parent == next_child:
                action = "removeSelfEdge"
            elif (next_parent, next_child) in existing:
                action = "deduplicate"
            else:
                action = "rewrite"
                existing.add((next_parent, next_child))
            changes.append({"fromId": parent, "toId": child,
                            "resultFromId": None if action == "removeSelfEdge" else next_parent,
                            "resultToId": None if action == "removeSelfEdge" else next_child,
                            "action": action})
        relation_edges[name] = changes
    related_ids = {value for changes in relation_edges.values() for item in changes
                   for key, value in item.items() if key.endswith("Id") and value is not None}
    related_names = {tag_id: name for tag_id, name in session.execute(
        sa.select(TagName.tag_id, TagName.name).where(
            TagName.order == 0, TagName.tag_id.in_(related_ids)))}
    for changes in relation_edges.values():
        for item in changes:
            for key, label in (("fromId", "fromName"), ("toId", "toName"),
                               ("resultFromId", "resultFromName"), ("resultToId", "resultToName")):
                item[label] = related_names.get(item[key])
    return {"source": source, "target": target, "sourcePostCount": source["postCount"],
            "duplicatePostCount": overlap, "styleIds": sorted(source_styles | target_styles),
            "duplicateStyleCount": len(source_styles & target_styles),
            "relationEdges": relation_edges,
            "relationCounts": {name: len(edges) for name, edges in relation_edges.items()},
            "publishedResult": source["published"] or target["published"],
            "redirectedIdCount": 1 + (session.scalar(sa.select(sa.func.count()).select_from(TagRedirect)
                .where(TagRedirect.target_id == source_id)) or 0)}


def preview(session, admin_id, data):
    if (not isinstance(data, dict) or set(data) != {"sourceId", "targetId", "sourceVersion", "targetVersion"} or
            type(data["sourceVersion"]) is not int or type(data["targetVersion"]) is not int):
        abort(400, description="请提供源、目标标签及当前版本。")
    source_id, target_id = data["sourceId"], data["targetId"]
    versions = tag_versions(session, source_id, target_id)
    if versions[source_id] != data["sourceVersion"] or versions[target_id] != data["targetVersion"]:
        abort(409, description="正式标签版本已改变，请重新加载。")
    for model in RELATIONS:
        redirected_edges(session, model, source_id, target_id)
    session.execute(sa.delete(TagMergePreview).where(TagMergePreview.expires_at < now()))
    record = TagMergePreview(id=uuid4().hex, admin_id=admin_id,
        source_id=source_id, target_id=target_id, source_version=versions[source_id],
        target_version=versions[target_id], fingerprint=fingerprint(session, source_id, target_id, versions),
        expires_at=now() + timedelta(minutes=10))
    session.add(record)
    return {"previewId": record.id, "expiresAt": record.expires_at.isoformat(),
            **summary(session, source_id, target_id)}


def apply(session, admin_id, data):
    if (not isinstance(data, dict) or set(data) != {"previewId", "confirm"} or
            not isinstance(data["previewId"], str) or len(data["previewId"]) != 32 or
            data["confirm"] is not True):
        abort(400, description="请确认合并预览。")
    for lock_id in (78126, 78127, 78128):
        session.execute(sa.text(f"SELECT pg_advisory_xact_lock({lock_id}, 0)"))
    record = session.get(TagMergePreview, data["previewId"], with_for_update=True)
    if not record or record.admin_id != admin_id or record.expires_at <= now():
        abort(409, description="合并预览已过期，请重新预览。")
    source_id, target_id = record.source_id, record.target_id
    versions = tag_versions(session, source_id, target_id, lock=True)
    if (versions[source_id] != record.source_version or versions[target_id] != record.target_version or
            fingerprint(session, source_id, target_id, versions) != record.fingerprint):
        abort(409, description="标签或引用已改变，请重新预览。")
    rewritten = {model: redirected_edges(session, model, source_id, target_id) for model in RELATIONS}
    impact = summary(session, source_id, target_id)
    source_names = list(session.execute(sa.select(TagName.tag_name_id, TagName.name)
        .where(TagName.tag_id == source_id).order_by(TagName.order)))
    target_names = list(session.scalars(sa.select(TagName.name)
        .where(TagName.tag_id == target_id).order_by(TagName.order)))
    keys = {tag_governance.normalized_name(name) for name in target_names}
    session.execute(pg_insert(PostTag).from_select(["post_id", "tag_id"],
        sa.select(PostTag.post_id, sa.literal(target_id)).where(PostTag.tag_id == source_id))
        .on_conflict_do_nothing(index_elements=["post_id", "tag_id"]))
    session.execute(sa.delete(PostTag).where(PostTag.tag_id == source_id))
    session.execute(pg_insert(StyleTag).from_select(["style_id", "tag_id"],
        sa.select(StyleTag.style_id, sa.literal(target_id)).where(StyleTag.tag_id == source_id))
        .on_conflict_do_nothing(index_elements=["style_id", "tag_id"]))
    session.execute(sa.delete(StyleTag).where(StyleTag.tag_id == source_id))
    if impact["publishedResult"]:
        session.execute(pg_insert(PublishedTag).values(tag_id=target_id)
                        .on_conflict_do_nothing(index_elements=["tag_id"]))
    session.execute(sa.delete(PublishedTag).where(PublishedTag.tag_id == source_id))
    for name_id, name in source_names:
        key = tag_governance.normalized_name(name)
        if key in keys:
            session.execute(sa.delete(TagName).where(TagName.tag_name_id == name_id))
        else:
            session.execute(sa.update(TagName).where(TagName.tag_name_id == name_id)
                            .values(tag_id=target_id, order=len(target_names)))
            target_names.append(name)
            keys.add(key)
    for model, (affected, replacement) in rewritten.items():
        if affected:
            session.execute(sa.delete(model).where(sa.or_(model.parent_id == source_id,
                                                          model.child_id == source_id)))
            for parent, child in sorted(replacement):
                session.execute(pg_insert(model).values(parent_id=parent, child_id=child)
                                .on_conflict_do_nothing(index_elements=["parent_id", "child_id"]))
    session.execute(sa.update(Tag).where(Tag.tag_id == target_id).values(version=versions[target_id] + 1))
    session.execute(sa.update(TagRedirect).where(TagRedirect.target_id == source_id)
                    .values(target_id=target_id))
    session.add(TagRedirect(old_id=source_id, target_id=target_id))
    session.delete(record)
    session.flush()
    session.execute(sa.delete(Tag).where(Tag.tag_id == source_id))
    return {"target": tag_governance.get_tag(session, target_id),
            "mergedSourceId": source_id, "sourcePostCount": impact["sourcePostCount"],
            "duplicatePostCount": impact["duplicatePostCount"],
            "styleIds": impact["styleIds"], "redirectedIdCount": impact["redirectedIdCount"]}
