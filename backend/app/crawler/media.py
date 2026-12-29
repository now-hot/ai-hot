from __future__ import annotations

import feedparser

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

# Podcast feeds carry full episode history and are often 3-5 MB; allow a larger cap than generic feeds.
PODCAST_MAX_BYTES = 12 * 1024 * 1024


def _parse_duration_seconds(raw: object) -> int:
    """Parse itunes:duration values like '3813', '38:01' or '3:48:01' into seconds."""
    text = str(raw or "").strip()
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    parts = text.split(":")
    if not all(p.isdigit() for p in parts):
        return 0
    seconds = 0
    for p in parts:
        seconds = seconds * 60 + int(p)
    return seconds


async def _fetch_feed(source: Source, accept: str, max_bytes: int | None = None):
    headers = {"Accept": accept}
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified
    async with build_http_client(headers) as client:
        return await safe_http_get(client, source.url, max_bytes=max_bytes)


def _feed_title(parsed) -> str:
    return ((parsed.get("feed") or {}).get("title") or "").strip()


async def fetch_youtube_channel(source: Source) -> CrawlResult:
    """Fetch latest videos from a YouTube channel's public Atom feed (no API key)."""
    cfg = source.config_json or {}
    max_items = int(cfg.get("max_items", 6))
    ai_filter = bool(cfg.get("ai_filter_only", False))

    try:
        resp = await _fetch_feed(source, "application/atom+xml, application/xml, */*")
    except Exception as exc:
        return CrawlResult(status="error", error=f"YouTube HTTP error: {format_crawler_error(exc)}")

    if resp.status_code == 304:
        return CrawlResult(status="not_modified", etag=source.etag, last_modified=source.last_modified)
    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"YouTube HTTP {resp.status_code}")

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        return CrawlResult(status="error", error=f"Invalid YouTube feed: {parsed.bozo_exception}")

    channel = _feed_title(parsed) or source.name
    entries: list[CrawledEntry] = []
    for raw in parsed.entries[:max_items]:
        title = (raw.get("title") or "").strip()
        link = (raw.get("link") or "").strip()
        if not title or not link:
            continue
        desc = clean_html_to_excerpt(raw.get("summary") or "", max_chars=480)
        if ai_filter and not is_ai_relevant(title, desc):
            continue

        stats = raw.get("media_statistics") or {}
        rating = raw.get("media_starrating") or {}
        views = int(str(stats.get("views") or 0)) if str(stats.get("views") or "0").isdigit() else 0
        likes = int(str(rating.get("count") or 0)) if str(rating.get("count") or "0").isdigit() else 0
        video_id = (raw.get("yt_videoid") or "").strip()

        entries.append(
            CrawledEntry(
                external_id=f"youtube:{video_id or link}",
                url=link,
                discussion_url=link,
                title=title[:500],
                excerpt=(desc or f"{channel} 发布新视频。")[:560],
                author=channel,
                published_at=parse_datetime_utc(raw.get("published_parsed") or raw.get("published")),
                language=source.language,
                tags=["youtube", "video"],
                raw_metrics={
                    "platform": "YouTube",
                    "channel": channel,
                    "video_id": video_id,
                    "views": views,
                    "points": likes,
                    "num_comments": 0,
                },
            )
        )

    return CrawlResult(
        status="ok",
        entries=entries,
        etag=resp.headers.get("etag"),
        last_modified=resp.headers.get("last-modified"),
    )


async def fetch_podcast(source: Source) -> CrawlResult:
    """Fetch latest episodes from a podcast RSS feed, keeping duration and audio enclosure metadata."""
    cfg = source.config_json or {}
    max_items = int(cfg.get("max_items", 4))
    ai_filter = bool(cfg.get("ai_filter_only", False))
    max_bytes = int(cfg.get("max_bytes", PODCAST_MAX_BYTES))

    try:
        resp = await _fetch_feed(
            source,
            "application/rss+xml, application/xml, text/xml, */*",
            max_bytes=max_bytes,
        )
    except Exception as exc:
        return CrawlResult(status="error", error=f"Podcast HTTP error: {format_crawler_error(exc)}")

    if resp.status_code == 304:
        return CrawlResult(status="not_modified", etag=source.etag, last_modified=source.last_modified)
    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"Podcast HTTP {resp.status_code}")

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        return CrawlResult(status="error", error=f"Invalid podcast feed: {parsed.bozo_exception}")

    show = _feed_title(parsed) or source.name
    entries: list[CrawledEntry] = []
    for raw in parsed.entries[:max_items]:
        title = (raw.get("title") or "").strip()
        enclosures = raw.get("enclosures") or []
        audio_url = ""
        for enc in enclosures:
            href = (enc.get("href") or "").strip()
            if href:
                audio_url = href
                break
        link = (raw.get("link") or "").strip() or audio_url
        if not title or not link:
            continue

        desc = clean_html_to_excerpt(raw.get("summary") or raw.get("description") or "", max_chars=480)
        if ai_filter and not is_ai_relevant(title, desc):
            continue
        duration_s = _parse_duration_seconds(raw.get("itunes_duration"))
        minutes = round(duration_s / 60) if duration_s else 0
        fallback = f"{show} 新一期节目" + (f"（约 {minutes} 分钟）。" if minutes else "。")

        entries.append(
            CrawledEntry(
                external_id=f"podcast:{raw.get('id') or link}"[:512],
                url=link,
                discussion_url=link,
                title=title[:500],
                excerpt=(desc or fallback)[:560],
                author=show,
                published_at=parse_datetime_utc(raw.get("published_parsed") or raw.get("published")),
                language=source.language,
                tags=["podcast", "audio"],
                raw_metrics={
                    "platform": "Podcast",
                    "show": show,
                    "duration_seconds": duration_s,
                    "audio_url": audio_url,
                    "points": 0,
                    "num_comments": 0,
                },
            )
        )

    return CrawlResult(
        status="ok",
        entries=entries,
        etag=resp.headers.get("etag"),
        last_modified=resp.headers.get("last-modified"),
    )
