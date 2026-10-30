"""Versioned site text and a deliberately small, escaped announcement Markdown subset."""
import html
import re
from urllib.parse import urlsplit

from flask import abort

from database.models import SiteContentSettings

FIELDS = {"keywords", "filingNumber", "footerLinkLabel", "footerLinkUrl",
          "announcementEnabled", "announcementMarkdown"}
INLINE = re.compile(r"\[([^\]\n]{1,120})\]\(([^)\s]{1,2048})\)|\*\*([^*\n]{1,500})\*\*|\*([^*\n]{1,500})\*")


def valid_url(value):
    if any(ord(char) < 32 or ord(char) == 127 or char.isspace() or char == "\\" for char in value):
        return False
    try:
        parsed = urlsplit(value)
        parsed.port
        return (parsed.scheme in ("http", "https") and bool(parsed.hostname) and
                not parsed.username and not parsed.password)
    except ValueError:
        return False


def render_inline(value):
    output = []
    start = 0
    for match in INLINE.finditer(value):
        output.append(html.escape(value[start:match.start()]))
        if match.group(1) is not None:
            label, url = match.group(1), match.group(2)
            if valid_url(url):
                output.append(f'<a href="{html.escape(url, quote=True)}" rel="noopener noreferrer">'
                              f'{html.escape(label)}</a>')
            else:
                output.append(html.escape(match.group()))
        elif match.group(3) is not None:
            output.append(f'<strong>{html.escape(match.group(3))}</strong>')
        else:
            output.append(f'<em>{html.escape(match.group(4))}</em>')
        start = match.end()
    output.append(html.escape(value[start:]))
    return "".join(output)


def render_markdown(value):
    """Only paragraphs, two heading levels, bullet lists, emphasis and safe links."""
    blocks = []
    paragraph = []
    items = []

    def flush():
        if paragraph:
            blocks.append("<p>" + "<br>".join(render_inline(line) for line in paragraph) + "</p>")
            paragraph.clear()
        if items:
            blocks.append("<ul>" + "".join(f"<li>{render_inline(line)}</li>" for line in items) + "</ul>")
            items.clear()

    for raw in value.splitlines():
        line = raw.strip()
        if not line:
            flush()
        elif line.startswith("- "):
            if paragraph:
                flush()
            items.append(line[2:])
        elif line.startswith("# ") or line.startswith("## "):
            flush()
            level = "h2" if line.startswith("# ") else "h3"
            blocks.append(f"<{level}>{render_inline(line[2:] if level == 'h2' else line[3:])}</{level}>")
        else:
            if items:
                flush()
            paragraph.append(line)
    flush()
    return "\n".join(blocks)


def get(session):
    return session.get(SiteContentSettings, 1)


def values(item):
    return {"keywords": item.keywords, "filingNumber": item.filing_number,
            "footerLinkLabel": item.footer_link_label, "footerLinkUrl": item.footer_link_url,
            "announcementEnabled": item.announcement_enabled,
            "announcementMarkdown": item.announcement_markdown}


def serialize(item):
    return {"version": item.version, "values": values(item),
            "previewHtml": render_markdown(item.announcement_markdown),
            "fieldState": {field: {"source": "database", "effective": "immediate"} for field in FIELDS}}


def public(item):
    return {"keywords": item.keywords, "filingNumber": item.filing_number,
            "footerLink": {"label": item.footer_link_label, "url": item.footer_link_url}
            if item.footer_link_url else None,
            "announcement": {"html": render_markdown(item.announcement_markdown)}
            if item.announcement_enabled else None}


def preview(data):
    if set(data) != {"markdown"} or not isinstance(data["markdown"], str) or len(data["markdown"]) > 4000:
        abort(400, description="公告 Markdown 最多 4,000 个字。")
    return {"html": render_markdown(data["markdown"])}


def save(session, data):
    if set(data) != {"version", "values"} or not isinstance(data["values"], dict) or set(data["values"]) != FIELDS:
        abort(400, description="请提供完整的站点内容设置和当前版本。")
    supplied = data["values"]
    cleaned = {}
    for field, maximum in (("keywords", 250), ("filingNumber", 100),
                           ("footerLinkLabel", 120), ("footerLinkUrl", 2048)):
        value = supplied[field]
        if not isinstance(value, str) or len(value) > maximum or any(ord(char) < 32 for char in value):
            abort(400, description=f"{field} 内容无效或过长。")
        cleaned[field] = value.strip()
    if bool(cleaned["footerLinkLabel"]) != bool(cleaned["footerLinkUrl"]):
        abort(400, description="页尾链接文字和网址须同时填写或同时留空。")
    if cleaned["footerLinkUrl"] and not valid_url(cleaned["footerLinkUrl"]):
        abort(400, description="页尾链接须为完整的 http(s) 网址。")
    markdown = supplied["announcementMarkdown"]
    enabled = supplied["announcementEnabled"]
    if (not isinstance(markdown, str) or len(markdown) > 4000 or type(enabled) is not bool or
            enabled and not markdown.strip()):
        abort(400, description="公告内容最多 4,000 个字；启用前请填写内容。")
    item = session.get(SiteContentSettings, 1, with_for_update=True, populate_existing=True)
    if type(data["version"]) is not int or data["version"] != item.version:
        abort(409, description="站点内容设置已被修改，请重新加载后再保存。")
    item.keywords, item.filing_number = cleaned["keywords"], cleaned["filingNumber"]
    item.footer_link_label, item.footer_link_url = cleaned["footerLinkLabel"], cleaned["footerLinkUrl"]
    item.announcement_enabled, item.announcement_markdown = enabled, markdown
    item.version += 1
    session.flush()
    return serialize(item)
