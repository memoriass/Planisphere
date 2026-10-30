"""Canonical owner-only album selections shared by enqueue, backfill, and review."""
from flask import abort
import sqlalchemy as sa

import app.albums.albums as albums


def normalize(scope):
    if isinstance(scope, dict) and set(scope) == {"albumId", "includeDescendants"}:
        value = scope["albumId"]
        scope = {"albums": [{"albumId": value, "includeDescendants": scope["includeDescendants"]}]
                 if value is not None else []}
    if not isinstance(scope, dict) or set(scope) != {"albums"} or not isinstance(scope["albums"], list):
        abort(400, description="相册范围格式无效。")
    if len(scope["albums"]) > 50:
        abort(400, description="一次最多选择 50 个相册。")
    choices = {}
    for item in scope["albums"]:
        if (not isinstance(item, dict) or set(item) != {"albumId", "includeDescendants"} or
                type(item["albumId"]) is not int or item["albumId"] <= 0 or
                type(item["includeDescendants"]) is not bool):
            abort(400, description="相册选择无效。")
        album_id = item["albumId"]
        choices[album_id] = choices.get(album_id, False) or item["includeDescendants"]
    return {"albums": [{"albumId": album_id, "includeDescendants": choices[album_id]}
                       for album_id in sorted(choices)]}


def validate(session, owner_id, scope):
    normalized = normalize(scope)
    for item in normalized["albums"]:
        albums.require_album(session, item["albumId"], owner_id, write=True)
    return normalized


def contains(session, media, owner_id, scope):
    if not media or media.status != "ready" or media.album.owner_id != owner_id:
        return False
    choices = normalize(scope)["albums"]
    if any(item["albumId"] == media.album_id for item in choices):
        return True
    if not any(item["includeDescendants"] for item in choices):
        return False
    ancestors = {row["id"] for row in albums.path_to(session, media.album_id)}
    return any(item["albumId"] in ancestors and item["includeDescendants"] for item in choices)


def branch(scope):
    """Return a bounded recursive SQL prefix and binds for a non-empty canonical scope."""
    choices = normalize(scope)["albums"]
    if not choices:
        abort(400, description="请先选择相册范围。")
    values = ", ".join(f"(:root{index}, :desc{index})" for index in range(len(choices)))
    params = {key: value for index, item in enumerate(choices)
              for key, value in ((f"root{index}", item["albumId"]),
                                 (f"desc{index}", item["includeDescendants"]))}
    sql = f"""WITH RECURSIVE roots(id, descendants) AS (VALUES {values}), branch(id, descendants) AS (
      SELECT a.id, roots.descendants FROM gallery_album a JOIN roots ON roots.id = a.id
      WHERE a.owner_id = :owner
      UNION
      SELECT child.id, TRUE FROM gallery_album child JOIN branch parent ON child.parent_id = parent.id
      WHERE parent.descendants AND child.owner_id = :owner
    ) """
    return sql, params
