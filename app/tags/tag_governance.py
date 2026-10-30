"""Administrator maintenance of the existing Szurubooru tag dictionary."""
from datetime import datetime, timezone
import re

import sqlalchemy as sa
from flask import abort

from szurubooru import config
from szurubooru.model.post import PostTag
from szurubooru.model.tag import Tag, TagName, TagSuggestion, TagImplication
from szurubooru.model.tag_category import TagCategory
from database.models import PublishedTag


def category_values(item):
    return {"id": item.tag_category_id, "name": item.name, "color": item.color,
            "order": item.order, "version": item.version, "default": item.default}


def categories(session):
    return {"items": [category_values(row) for row in session.scalars(
        sa.select(TagCategory).order_by(TagCategory.order, TagCategory.tag_category_id))]}


def save_category(session, data, category_id=None):
    fields = {"name", "color", "order", "default", "confirm"}
    if (not isinstance(data, dict) or set(data) != fields | ({"version"} if category_id else set()) or
            data["confirm"] is not True or not isinstance(data["name"], str) or
            not 1 <= len(data["name"].strip()) <= 32 or
            not isinstance(data["color"], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", data["color"]) or
            type(data["order"]) is not int or not 1 <= data["order"] <= 10000 or
            type(data["default"]) is not bool):
        abort(400, description="请确认完整的标签分类设置。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    category = session.get(TagCategory, category_id, with_for_update=True) if category_id else None
    if category_id:
        if not category:
            abort(404, description="标签分类不存在。")
        if type(data["version"]) is not int or data["version"] != category.version:
            abort(409, description="标签分类版本已改变。")
    name = data["name"].strip()
    if any(row.tag_category_id != category_id and row.name.casefold() == name.casefold()
           for row in session.scalars(sa.select(TagCategory))):
        abort(409, description="标签分类名称已使用。")
    if category and category.default and not data["default"] and not session.scalar(
            sa.select(TagCategory.tag_category_id).where(
                TagCategory.default.is_(True), TagCategory.tag_category_id != category_id).limit(1)):
        abort(409, description="请先指定另一个默认标签分类。")
    if data["default"]:
        for previous in session.scalars(sa.select(TagCategory).where(
                TagCategory.default.is_(True), TagCategory.tag_category_id != category_id).with_for_update()):
            previous.default = False
            previous.version += 1
    if not category:
        category = TagCategory(name)
        category.default = data["default"]
        category.version = 1
        session.add(category)
    else:
        category.version += 1
        category.default = data["default"]
    category.name, category.color, category.order = name, data["color"].lower(), data["order"]
    session.flush()
    return category_values(category)


def delete_category(session, category_id, data):
    if (not isinstance(data, dict) or set(data) != {"version", "confirm"} or
            type(data["version"]) is not int or data["confirm"] is not True):
        abort(400, description="请确认删除标签分类。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    category = session.get(TagCategory, category_id, with_for_update=True)
    if not category:
        abort(404, description="标签分类不存在。")
    if category.version != data["version"]:
        abort(409, description="标签分类版本已改变。")
    if category.default or session.scalar(sa.select(sa.func.count()).select_from(Tag)
                                  .where(Tag.category_id == category_id)):
        abort(409, description="默认分类或仍有正式标签的分类不能删除；请先重新分类。")
    session.delete(category)
    session.flush()
    return {"deletedId": category_id}


def normalized_name(name):
    return re.sub(r"\s+", "_", name.strip().casefold())


def validate_names(session, values, tag_id=None):
    if not isinstance(values, list) or not 1 <= len(values) <= 20:
        abort(400, description="请提供 1–20 个主名／别名。")
    names = []
    keys = set()
    for value in values:
        if not isinstance(value, str):
            abort(400, description="标签名称无效。")
        name = value.strip()
        key = normalized_name(name)
        if (not 1 <= len(name) <= 128 or name in (".", "..") or
                not re.fullmatch(config.config["tag_name_regex"], name) or key in keys):
            abort(400, description="标签名称格式无效，或主名／别名重复。")
        names.append(name)
        keys.add(key)
    for existing_id, existing_name in session.execute(sa.select(TagName.tag_id, TagName.name)):
        if existing_id != tag_id and normalized_name(existing_name) in keys:
            abort(409, description="标签主名或别名已被其他正式标签使用。")
    return names


def validate_relations(session, tag_id, values, model):
    if (not isinstance(values, list) or len(values) > 50 or
            any(type(item) is not int or item < 1 for item in values) or
            len(set(values)) != len(values) or tag_id in values):
        abort(400, description="标签关系编号无效或包含自身。")
    if set(session.scalars(sa.select(Tag.tag_id).where(Tag.tag_id.in_(values)))) != set(values):
        abort(400, description="标签关系只能引用现有正式标签。")
    if model is TagImplication and set(session.scalars(sa.select(PublishedTag.tag_id).where(
            PublishedTag.tag_id.in_(values)))) != set(values):
        abort(400, description="蕴含目标须先由管理员发布为标准标签。")
    graph = {}
    for parent, child in session.execute(sa.select(model.parent_id, model.child_id)
                                         .where(model.parent_id != tag_id)):
        graph.setdefault(parent, set()).add(child)
    for child in values:
        seen, pending = set(), [child]
        while pending:
            current = pending.pop()
            if current == tag_id:
                abort(400, description="标签关系不能形成循环。")
            if current not in seen:
                seen.add(current)
                pending.extend(graph.get(current, ()))
    return values


def serialize_many(session, tag_ids):
    if not tag_ids:
        return []
    rows = session.execute(sa.select(Tag.tag_id, Tag.version, Tag.category_id,
        Tag.description, TagCategory.name).join(TagCategory, Tag.category_id == TagCategory.tag_category_id)
        .where(Tag.tag_id.in_(tag_ids))).all()
    items = {row[0]: {"id": row[0], "version": row[1], "categoryId": row[2],
                       "categoryName": row[4], "description": row[3] or "", "names": [],
                       "suggestionIds": [], "implicationIds": [], "postCount": 0,
                       "published": False} for row in rows}
    for tag_id in session.scalars(sa.select(PublishedTag.tag_id).where(PublishedTag.tag_id.in_(tag_ids))):
        items[tag_id]["published"] = True
    for tag_id, name in session.execute(sa.select(TagName.tag_id, TagName.name)
                                        .where(TagName.tag_id.in_(tag_ids))
                                        .order_by(TagName.tag_id, TagName.order)):
        items[tag_id]["names"].append(name)
    for model, key in ((TagSuggestion, "suggestionIds"), (TagImplication, "implicationIds")):
        for parent, child in session.execute(sa.select(model.parent_id, model.child_id)
                                             .where(model.parent_id.in_(tag_ids))
                                             .order_by(model.parent_id, model.child_id)):
            items[parent][key].append(child)
    for tag_id, count in session.execute(sa.select(PostTag.tag_id, sa.func.count())
                                         .where(PostTag.tag_id.in_(tag_ids)).group_by(PostTag.tag_id)):
        items[tag_id]["postCount"] = count
    return [items[tag_id] for tag_id in tag_ids if tag_id in items]


def list_tags(session, query="", after=None, limit=30):
    if not isinstance(query, str) or len(query) > 80 or not 1 <= limit <= 50:
        abort(400, description="标签列表参数无效。")
    statement = sa.select(Tag.tag_id)
    if query.strip():
        value = query.strip()
        statement = statement.join(TagName, TagName.tag_id == Tag.tag_id).where(sa.or_(
            TagName.name.icontains(value, autoescape=True),
            TagName.name.icontains(re.sub(r"\s+", "_", value), autoescape=True))).distinct()
    if after:
        statement = statement.where(Tag.tag_id > after)
    ids = list(session.scalars(statement.order_by(Tag.tag_id).limit(limit + 1)))
    return {"items": serialize_many(session, ids[:limit]), "next": ids[limit - 1] if len(ids) > limit else None}


def get_tag(session, tag_id):
    items = serialize_many(session, [tag_id])
    if not items:
        abort(404, description="正式标签不存在。")
    return items[0]


def save_tag(session, data, tag_id=None):
    fields = {"names", "categoryId", "description", "suggestionIds", "implicationIds", "published", "confirm"}
    if (not isinstance(data, dict) or set(data) != fields | ({"version"} if tag_id else set()) or
            data["confirm"] is not True or type(data["categoryId"]) is not int or
            data["categoryId"] < 1 or not isinstance(data["description"], str) or
            len(data["description"]) > 5000 or type(data["published"]) is not bool):
        abort(400, description="请确认完整的正式标签设置。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    current = session.execute(sa.select(Tag.tag_id, Tag.version).where(Tag.tag_id == tag_id)
                              .with_for_update()).first() if tag_id else None
    if tag_id and not current:
        abort(404, description="正式标签不存在。")
    if tag_id and (type(data["version"]) is not int or data["version"] != current.version):
        abort(409, description="正式标签版本已改变。")
    if not session.get(TagCategory, data["categoryId"]):
        abort(400, description="标签分类不存在。")
    names = validate_names(session, data["names"], tag_id)
    if tag_id and not data["published"] and session.scalar(sa.select(TagImplication.parent_id)
            .where(TagImplication.child_id == tag_id).limit(1)) is not None:
        abort(409, description="此标签仍是蕴含目标；请先解除关系再取消发布。")
    for key, model in (("suggestionIds", TagSuggestion), ("implicationIds", TagImplication)):
        validate_relations(session, tag_id, data[key], model)
    if tag_id:
        session.execute(sa.update(Tag).where(Tag.tag_id == tag_id).values(
            version=current.version + 1, category_id=data["categoryId"],
            description=data["description"] or None,
            last_edit_time=datetime.now(timezone.utc).replace(tzinfo=None)))
        session.execute(sa.delete(TagName).where(TagName.tag_id == tag_id))
        session.execute(sa.delete(TagSuggestion).where(TagSuggestion.parent_id == tag_id))
        session.execute(sa.delete(TagImplication).where(TagImplication.parent_id == tag_id))
    else:
        tag_id = session.scalar(sa.insert(Tag).values(category_id=data["categoryId"],
            version=1, description=data["description"] or None,
            creation_time=datetime.now(timezone.utc).replace(tzinfo=None)).returning(Tag.tag_id))
    for order, name in enumerate(names):
        session.execute(sa.insert(TagName).values(tag_id=tag_id, name=name, order=order))
    for key, model in (("suggestionIds", TagSuggestion), ("implicationIds", TagImplication)):
        for related_id in data[key]:
            session.execute(sa.insert(model).values(parent_id=tag_id, child_id=related_id))
    if data["published"] and not session.get(PublishedTag, tag_id):
        session.add(PublishedTag(tag_id=tag_id))
    elif not data["published"]:
        session.execute(sa.delete(PublishedTag).where(PublishedTag.tag_id == tag_id))
    session.flush()
    return get_tag(session, tag_id)


def delete_tag(session, tag_id, data):
    if (not isinstance(data, dict) or set(data) != {"version", "confirm"} or
            type(data["version"]) is not int or data["confirm"] is not True):
        abort(400, description="请确认删除正式标签。")
    session.execute(sa.text("SELECT pg_advisory_xact_lock(78128, 0)"))
    current = session.execute(sa.select(Tag.tag_id, Tag.version).where(
        Tag.tag_id == tag_id).with_for_update()).first()
    if not current:
        abort(404, description="正式标签不存在。")
    if data["version"] != current.version:
        abort(409, description="正式标签版本已改变。")
    from database.models import StyleTag, TagRedirect
    references = (
        sa.select(PostTag.post_id).where(PostTag.tag_id == tag_id),
        sa.select(StyleTag.style_id).where(StyleTag.tag_id == tag_id),
        sa.select(TagSuggestion.parent_id).where(sa.or_(TagSuggestion.parent_id == tag_id,
                                                        TagSuggestion.child_id == tag_id)),
        sa.select(TagImplication.parent_id).where(sa.or_(TagImplication.parent_id == tag_id,
                                                         TagImplication.child_id == tag_id)),
        sa.select(TagRedirect.old_id).where(TagRedirect.target_id == tag_id),
    )
    if any(session.scalar(query.limit(1)) is not None for query in references):
        abort(409, description="此标签仍被图片、风格或关系引用；请先合并或解除引用。")
    session.execute(sa.delete(TagName).where(TagName.tag_id == tag_id))
    session.execute(sa.delete(Tag).where(Tag.tag_id == tag_id))
    return {"deletedId": tag_id}
