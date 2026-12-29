from __future__ import annotations

import feedparser

from app.config import settings
from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

_BRIDGE_PLATFORMS = {
    "rsshub": "X",
    "wewe_rss": "微信公众号",
}


def _resolve_bridge_base_url(bridge_kind: str) -> str | None:
    if bridge_kind == "rsshub":
        return (settings.rsshub_base_url or "").strip().rstrip("/")
    if bridge_kind == "wewe_rss":
        return (settings.wewe_rss_base_url or "").strip().rstrip("/")
    return None


def _is_valid_route_path(route_path: str) -> bool:
    if not route_path or not route_path.startswith("/"):
        return False
    if route_path.startswith("//") or "://" in route_path:
        return False
    path_only = route_path.split("?", 1)[0].split("#", 1)[0]
    if ".." in path_only.split("/"):
        return False
    return True


async def fetch_rsshub_bridge(source: Source) -> CrawlResult:
    """Optional pluggable bridge for self-hosted RSSHub (X) or WeWe-RSS (WeChat OA).

    When the corresponding base URL environment variable is empty, returns `not_modified`
    silently without making any network requests or polluting error metrics.
    """
    cfg = source.config_json or {}
    bridge_kind = str(cfg.get("bridge_kind") or "rsshub").strip().lower()
    base_url = _resolve_bridge_base_url(bridge_kind)
    if base_url is None:
        return CrawlResult(status="error", error=f"Unsupported bridge_kind: {bridge_kind}")
    if not base_url:
        return CrawlResult(status="not_modified", entries=[])

    route_path = str(cfg.get("route_path") or "").strip()
    if not _is_valid_route_path(route_path):
        return CrawlResult(status="error", error="Invalid bridge route_path")

    max_items = max(1, int(cfg.get("max_items", 20)))
    ai_filter_only = bool(cfg.get("ai_filter_only", False))
    title_ai_filter_only = bool(cfg.get("title_ai_filter_only", False))
    platform = str(cfg.get("platform") or _BRIDGE_PLATFORMS.get(bridge_kind, "RSSHub")).strip()

    target_url = f"{base_url}{route_path}"
    headers: dict[str, str] = {
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    }
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified

    try:
        async with build_http_client(headers) as client:
            resp = await safe_http_get(
                client,
                target_url,
                allow_private=settings.allow_private_source_urls,
            )
    except Exception as exc:
        return CrawlResult(status="error", error=f"Bridge HTTP error: {format_crawler_error(exc)}")

    if resp.status_code == 304:
        return CrawlResult(
            status="not_modified",
            etag=resp.headers.get("etag") or source.etag,
            last_modified=resp.headers.get("last-modified") or source.last_modified,
        )

    if resp.status_code != 200:
        return CrawlResult(status="error", error=f"Bridge HTTP {resp.status_code}")

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        return CrawlResult(status="error", error=f"Invalid bridge feed XML: {parsed.bozo_exception}")

    entries: list[CrawledEntry] = []
    for raw in parsed.entries:
        title = (raw.get("title") or "").strip()
        link = (raw.get("link") or "").strip()
        if not title or not link:
            continue

        raw_summary = raw.get("summary") or raw.get("description") or ""
        if not raw_summary and raw.get("content"):
            content_blocks = raw.get("content")
            if isinstance(content_blocks, list) and content_blocks:
                raw_summary = content_blocks[0].get("value", "")

        excerpt = clean_html_to_excerpt(raw_summary, max_chars=560)
        if title_ai_filter_only:
            if not is_ai_relevant(title, title_only=True):
                continue
        elif ai_filter_only and not is_ai_relevant(title, excerpt):
            continue

        pub_raw = (
            raw.get("published_parsed")
            or raw.get("updated_parsed")
            or raw.get("published")
            or raw.get("updated")
        )
        feed_tags = [
            t.get("term", "").strip()
            for t in (raw.get("tags") or [])
            if isinstance(t, dict) and t.get("term")
        ]
        tags = [bridge_kind, *feed_tags][:8]

        entries.append(
            CrawledEntry(
                external_id=f"{bridge_kind}:{raw.get('id') or link}"[:512],
                url=link,
                discussion_url=link if source.content_kind == "discourse" else None,
                title=title[:500],
                excerpt=excerpt,
                author=(raw.get("author") or None),
                published_at=parse_datetime_utc(pub_raw),
                language=source.language or ("zh" if bridge_kind == "wewe_rss" else None),
                tags=tags,
                raw_metrics={
                    "platform": platform,
                    "bridge_kind": bridge_kind,
                    "route_path": route_path,
                },
            )
        )
        if len(entries) >= max_items:
            break

    return CrawlResult(
        status="ok",
        entries=entries,
        etag=resp.headers.get("etag"),
        last_modified=resp.headers.get("last-modified"),
    )
