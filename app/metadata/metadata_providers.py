"""Untrusted metadata sources: exact hash, opt-in image search, and visual suggestions."""
import base64
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import md5
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from PIL import Image, ImageOps
import requests

from szurubooru import config
import app.media.artwork as artwork
import app.storage.storage as storage

USER_AGENT = "Planisphere-Gallery/1.0 (administrator-requested metadata lookup)"
PIXIV = re.compile(r"(?:pixiv\.net/(?:en/)?artworks/|pixiv\.net/member_illust\.php.*illust_id=)(\d+)")


class ProviderError(Exception):
    def __init__(self, reason, *, retry_after=None, retryable=False, auth_failure=False):
        super().__init__(reason)
        self.retry_after = retry_after
        self.retryable = retryable
        self.auth_failure = auth_failure


def original_stream(session, media):
    location = storage.media_location(session, media)
    if location["kind"] == "s3":
        body = storage.get_object(location, "original", media.storage_key)["Body"]
        try:
            return BytesIO(body.read())
        finally:
            body.close()
    from app.storage.keys import original_path
    path = original_path(config.config["data_dir"], media.storage_key)
    return path.open("rb")


def original_md5(session, media):
    digest = md5(usedforsecurity=False)
    with original_stream(session, media) as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def reduced_png(session, media):
    with original_stream(session, media) as source:
        with Image.open(source) as image:
            picture = ImageOps.exif_transpose(image).convert("RGBA")
            picture.thumbnail((768, 768), Image.Resampling.LANCZOS)
            output = BytesIO()
            picture.save(output, "PNG", optimize=True)
            return output.getvalue()


def retry_seconds(response):
    value = response.headers.get("Retry-After")
    if value and value.isdigit():
        return min(86400, int(value))
    if value:
        try:
            deadline = parsedate_to_datetime(value)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            return min(86400, max(0, int((deadline - datetime.now(timezone.utc)).total_seconds())))
        except (TypeError, ValueError):
            pass
    return None


def response_json(response):
    if response.status_code in (401, 403):
        raise ProviderError("提供者认证失败，已暂停后续请求，请检查密钥或访问权限。", auth_failure=True)
    if response.status_code == 429:
        raise ProviderError("提供者要求稍后重试。", retry_after=retry_seconds(response), retryable=True)
    if response.status_code >= 500:
        raise ProviderError("提供者暂时不可用。", retryable=True)
    if response.status_code >= 400:
        raise ProviderError("提供者拒绝请求，请检查配置。")
    try:
        return response.json()
    except ValueError as error:
        raise ProviderError("提供者返回了无效数据。", retryable=True) from error


def request(provider, item, *, key=None, digest=None, image=None, test=False):
    """Return normalized candidates; never send a Gallery URL or credentials in the URL."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        if provider == "danbooru":
            # The official controller's md5 branch returns one post, or 404.
            response = requests.get("https://danbooru.donmai.us/posts.json", params={
                "md5": digest or '0' * 32}, headers=headers,
                timeout=item.timeout_seconds, allow_redirects=False)
            if response.status_code == 404:
                return []
            payload = response_json(response)
            if not isinstance(payload, dict):
                raise ProviderError("Danbooru 返回格式无效。")
            return [normalize_danbooru(payload, digest)] if payload.get("md5") == digest else []
        if provider == "saucenao":
            # SauceNAO's account API page is access-restricted here; keep the adapter opt-in.
            fields = {"output_type": "2", "numres": "3", "hide": "1", "api_key": key or ""}
            response = requests.post("https://saucenao.com/search.php", data=fields,
                                     files={"file": ("query.png", image, "image/png")},
                                     headers=headers, timeout=item.timeout_seconds, allow_redirects=False)
            payload = response_json(response)
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise ProviderError("SauceNAO 返回格式无效。")
            remote = payload.get("header") or {}
            try:
                status = int(remote.get("status", 0)) if isinstance(remote, dict) else -1
            except (TypeError, ValueError):
                status = -1
            if status != 0:
                raise ProviderError("SauceNAO 拒绝查询，请检查额度或密钥。", retryable=True)
            return [candidate for result in payload["results"][:3] if isinstance(result, dict)
                    if (candidate := normalize_saucenao(result))["score"] >= 0.7]
        if provider == "vision":
            url = item.base_url.rstrip("/") + "/chat/completions"
            if key:
                headers["Authorization"] = "Bearer " + key
            headers["Content-Type"] = "application/json"
            instruction = ("Describe visible content as JSON with only title and tags. "
                           "Use short literal visual tags. Never infer creator, source, Pixiv ID, or provenance.")
            if test:
                instruction = "Return JSON with only title and tags for this synthetic test image."
            content = [{"type": "text", "text": instruction},
                       {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(image).decode()}}]
            response = requests.post(url, json={"model": item.model, "messages": [
                {"role": "user", "content": content}], "temperature": 0}, headers=headers,
                timeout=item.timeout_seconds, allow_redirects=False)
            payload = response_json(response)
            try:
                content = payload["choices"][0]["message"]["content"]
                parsed = json.loads(content)
            except (KeyError, IndexError, TypeError, ValueError) as error:
                raise ProviderError("视觉模型未返回可用的 JSON 候选。") from error
            return [] if test else [normalize_vision(parsed)]
    except requests.RequestException as error:
        raise ProviderError("无法连接元数据提供者。", retryable=True) from error
    raise ProviderError("未知元数据提供者。")


def clean_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    parsed = urlsplit(value)
    return value if parsed.scheme in ("http", "https") and parsed.netloc else None


def candidate(provider, matched_by, score=None, **values):
    allowed = {"title", "creatorName", "sourceProvider", "sourceId", "sourceUrl", "tags"}
    result = {field: values.get(field) for field in allowed}
    result["tags"] = result["tags"] or []
    return {"provider": provider, "matchedBy": matched_by, "score": score,
            "values": result, "provenance": {field: {"provider": provider, "matchedBy": matched_by}
                                           for field, value in result.items() if value}}


def normalize_danbooru(post, digest):
    source = clean_url(post.get("source"))
    pixiv = PIXIV.search(source) if source else None
    tags = []
    for category in ("general", "character", "copyright", "artist"):
        raw = post.get("tag_string_" + category)
        if isinstance(raw, str):
            tags.extend({"name": name, "category": category} for name in raw.split()[:80])
    return candidate("danbooru", "md5", 1.0, title=None, creatorName=None,
                     sourceProvider="pixiv" if pixiv else "url" if source else None,
                     sourceId=pixiv.group(1) if pixiv else None,
                     sourceUrl=source, tags=tags[:100])


def normalize_saucenao(result):
    header, data = result.get("header") or {}, result.get("data") or {}
    if not isinstance(header, dict) or not isinstance(data, dict):
        raise ProviderError("SauceNAO 候选格式无效。")
    try:
        score = min(1.0, max(0.0, float(header.get("similarity", 0)) / 100))
    except (TypeError, ValueError):
        score = 0.0
    urls = data.get("ext_urls") or []
    source = next((clean_url(url) for url in urls if clean_url(url)), None) if isinstance(urls, list) else None
    pixiv = PIXIV.search(source) if source else None
    title = data.get("title")
    title = title.strip()[:500] if isinstance(title, str) and title.strip() else None
    return candidate("saucenao", "image", score, title=title,
                     sourceProvider="pixiv" if pixiv else "url" if source else None,
                     sourceId=pixiv.group(1) if pixiv else None, sourceUrl=source, tags=[])


def normalize_vision(data):
    if not isinstance(data, dict):
        raise ProviderError("视觉模型候选格式无效。")
    title = data.get("title")
    title = title.strip()[:500] if isinstance(title, str) and title.strip() else None
    tags = data.get("tags")
    if not isinstance(tags, list):
        tags = []
    tags = [{"name": name.strip()[:128], "category": "general"} for name in tags[:30]
            if isinstance(name, str) and name.strip()]
    return candidate("vision", "vision", None, title=title, tags=tags)


def filename(media):
    fields = artwork.parse(media.filename)
    if fields["metadataStatus"] != "parsed":
        stem = Path(media.filename).stem.strip()
        return [candidate("filename", "filename", 0.3, title=stem)] if stem else []
    return [candidate("filename", "filename", 1.0, title=fields["title"],
                      creatorName=fields["creatorName"], sourceProvider=fields["sourceProvider"],
                      sourceId=fields["sourceId"], sourceUrl=fields["sourceUrl"], tags=[])]
