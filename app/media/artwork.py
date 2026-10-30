"""Conservative artwork parsing and explicit owner edits."""
from pathlib import PurePath
import re
from urllib.parse import urlparse

from flask import abort
from database.models import ArtworkMetadata

EXAMPLE = re.compile(r"^(?P<prefix>\d+-\d+) - (?P<author>.+?) - (?P<title>.+?)\[pid=(?P<pid>\d+)\]$", re.I)


def parse(filename):
    stem = PurePath(filename).stem.strip()
    match = EXAMPLE.fullmatch(stem)
    if match:
        fields = match.groupdict()
        if fields["author"].strip() and fields["title"].strip() and " - " not in fields["title"]:
            pid = fields["pid"]
            return {"title": fields["title"].strip(), "creatorName": fields["author"].strip(),
                    "sourceProvider": "pixiv", "sourceId": pid,
                    "sourceUrl": f"https://www.pixiv.net/artworks/{pid}", "pageIndex": None,
                    "sourcePublishedAt": None, "metadataStatus": "parsed", "metadataOrigin": "filename"}
    ambiguous = "[pid=" in stem.lower() or (" - " in stem and re.match(r"^\d+-\d+ - ", stem))
    return {"title": None, "creatorName": None, "sourceProvider": None, "sourceId": None,
            "sourceUrl": None, "pageIndex": None, "sourcePublishedAt": None,
            "metadataStatus": "ambiguous" if ambiguous else "unparsed", "metadataOrigin": "fallback"}


def fields(item):
    proposed = parse(item.filename)
    record = item.artwork
    if record:
        proposed.update(title=record.title, creatorName=record.creator_name,
                        sourceProvider=record.source_provider, sourceId=record.source_id,
                        sourceUrl=record.source_url, pageIndex=record.page_index,
                        sourcePublishedAt=record.source_published_at.isoformat() if record.source_published_at else None,
                        metadataStatus=record.status, metadataOrigin=record.origin)
    return {**proposed, "displayTitle": proposed["title"] or PurePath(item.filename).stem or item.filename,
            "metadataVersion": record.version if record else 0}


def update(session, item, data):
    names = {"title", "creatorName", "sourceProvider", "sourceId", "sourceUrl", "pageIndex", "sourcePublishedAt"}
    if set(data) != names | {"version"} or type(data["version"]) is not int:
        abort(400, description="请提供完整的作品资料和当前版本。")
    record = session.get(ArtworkMetadata, item.post_id, with_for_update=True)
    version = record.version if record else 0
    if data["version"] != version:
        abort(409, description="作品资料已被修改，请重新加载后再保存。")
    for key, maximum in (("title", 500), ("creatorName", 200), ("sourceId", 128), ("sourceUrl", 2048)):
        value = data[key]
        if value is not None and (not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum):
            abort(400, description=f"{key} 的值无效。")
    if data["sourceProvider"] not in (None, "pixiv", "url", "other"):
        abort(400, description="来源平台无效。")
    if data["sourceUrl"] and (urlparse(data["sourceUrl"]).scheme not in ("http", "https") or not urlparse(data["sourceUrl"]).netloc):
        abort(400, description="来源链接须为完整的 http(s) 网址。")
    if data["pageIndex"] is not None and (type(data["pageIndex"]) is not int or not 0 <= data["pageIndex"] <= 99999):
        abort(400, description="页面编号无效。")
    from datetime import datetime
    published = data["sourcePublishedAt"]
    if published is not None:
        try:
            published = datetime.fromisoformat(published)
            if published.tzinfo is None:
                raise ValueError()
        except (ValueError, TypeError):
            abort(400, description="原作日期须包含时区。")
    if not record:
        record = ArtworkMetadata(post_id=item.post_id)
        session.add(record)
    record.version = version + 1
    record.title, record.creator_name = data["title"], data["creatorName"]
    record.source_provider, record.source_id, record.source_url = data["sourceProvider"], data["sourceId"], data["sourceUrl"]
    record.page_index, record.source_published_at = data["pageIndex"], published
    record.status, record.origin, record.manually_edited = "reviewed", "manual", True
    session.flush()
    return record
