from __future__ import annotations

import feedparser

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt


async def fetch_rss_source(source: Source) -> CrawlResult:
    headers: dict[str, str] = {
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    }
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified

    cfg = source.config_json or {}
    max_items = int(cfg.get("max_items", 20))
    ai_filter_only = bool(cfg.get("ai_filter_only", False))
    title_ai_filter_only = bool(cfg.get("title_ai_filter_only", False))

    try:
        async with build_http_client(headers) as client:
            resp = await safe_http_get(client, source.url)
    except Exception as exc:
        return CrawlResult(status="error", error=f"HTTP error: {exc}")

    if resp.status_code == 304:
        return CrawlResult(
            status="not_modified",
            etag=resp.headers.get("etag") or source.etag,
            last_modified=resp.headers.get("last-modified") or source.last_modified,
        )

    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"HTTP {resp.status_code}")

    parsed = feedparser.parse(resp.text)
    if parsed.bozo and not parsed.entries:
        return CrawlResult(status="error", error=f"Invalid feed XML: {parsed.bozo_exception}")

    entries: list[CrawledEntry] = []
    for raw in parsed.entries[:max_items]:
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

        pub_raw = raw.get("published_parsed") or raw.get("updated_parsed") or raw.get("published") or raw.get("updated")
        tags = [t.get("term", "").strip() for t in (raw.get("tags") or []) if isinstance(t, dict) and t.get("term")]

        entries.append(
            CrawledEntry(
                external_id=str(raw.get("id") or link)[:512],
                url=link,
                title=title[:500],
                excerpt=excerpt,
                author=(raw.get("author") or None),
                published_at=parse_datetime_utc(pub_raw),
                language=source.language,
                tags=tags[:8],
            )
        )

    return CrawlResult(
        status="ok",
        entries=entries,
        etag=resp.headers.get("etag"),
        last_modified=resp.headers.get("last-modified"),
    )
