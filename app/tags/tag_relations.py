"""Shared alias resolution and implication closure for future tag writes."""
import sqlalchemy as sa
from flask import abort

from szurubooru.model.tag import TagName, TagImplication
from app.tags.tag_governance import normalized_name


def name_index(session):
    result = {}
    for tag_id, name in session.execute(sa.select(TagName.tag_id, TagName.name)):
        key = normalized_name(name)
        if key in result and result[key] != tag_id:
            result[key] = None
        else:
            result[key] = tag_id
    return result


def resolve(index, name):
    key = normalized_name(name)
    if key in index and index[key] is None:
        abort(409, description="现有正式标签的名称有歧义，请管理员先整理别名。")
    return index.get(key)


def implied_ids(session, seeds):
    graph = {}
    for parent, child in session.execute(sa.select(TagImplication.parent_id, TagImplication.child_id)):
        graph.setdefault(parent, set()).add(child)
    result, seen, pending = [], set(), list(seeds)
    while pending:
        tag_id = pending.pop(0)
        if tag_id in seen:
            continue
        seen.add(tag_id)
        result.append(tag_id)
        if len(result) > 100:
            abort(400, description="标签蕴含展开超过 100 项，请管理员整理关系。")
        pending.extend(sorted(graph.get(tag_id, ())))
    return result
