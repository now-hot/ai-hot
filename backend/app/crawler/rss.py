from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import feedparser

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt


# Match only the footer added by Discourse, never counts quoted in a post.
_DISCOURSE_FOOTER = re.compile(
    r"(?:<p>\s*)?<small>\s*([0-9]{1,9})\s*(?:posts?|个帖子)\s*-\s*"
    r"([0-9]{1,9})\s*(?:participants?|位参与者)\s*</small>\s*(?:</p>\s*)?"
    r"(?:(?:<p>\s*)?<a\b[^>]*>\s*(?:Read full topic|阅读完整话题)\s*</a>\s*(?:</p>\s*)?)?\Z",
    re.IGNORECASE,
)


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
    metadata_only = bool(cfg.get("metadata_only"))
    day_only = bool(cfg.get("day_only"))
    ai_filter_only = bool(cfg.get("ai_filter_only", False))
    title_ai_filter_only = bool(cfg.get("title_ai_filter_only", False))
    forum = urlsplit(source.url) if cfg.get("discourse_forum") is True else None
    if forum:
        # A Discourse install can live in a subdirectory. Exclude /t/<id>/<reply>.
        prefix = re.escape(forum.path.rpartition("/")[0])
        topic_path = re.compile(prefix + r"/t/(?:(?![0-9]+/)[\w%-]+/)?([1-9][0-9]*)/?")

    try:
        async with build_http_client(headers) as client:
            request_options = {"max_redirects": 0, "max_retries": 0} if metadata_only else {}
            resp = await safe_http_get(client, source.url, **request_options)
    except Exception as exc:
        return CrawlResult(status="error", error=f"HTTP error: {format_crawler_error(exc)}")

    if resp.status_code == 304:
        return CrawlResult(
            status="not_modified",
            etag=resp.headers.get("etag") or source.etag,
            last_modified=resp.headers.get("last-modified") or source.last_modified,
        )

    if resp.status_code != 200:
        return CrawlResult(status="error", error=f"HTTP {resp.status_code}")

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        return CrawlResult(status="error", error=f"Invalid feed XML: {parsed.bozo_exception}")
    if (metadata_only or forum) and not parsed.version:
        return CrawlResult(status="error", error="Expected RSS or Atom")

    entries: list[CrawledEntry] = []
    found_counts = False
    dated_entry = False
    seen_topics: set[str] = set()
    now = utc_now()
    for raw in parsed.entries if metadata_only or forum else parsed.entries[:max_items]:
        title = (raw.get("title") or "").strip()
        link = (raw.get("link") or "").strip()
        if not title or not link:
            continue

        external_id = str(raw.get("id") or link)[:512]
        metrics = {}
        if forum:
            try:
                target = urlsplit(link)
                published_at = parsedate_to_datetime(raw.get("published") or "")
                if published_at.tzinfo is None:
                    continue
                published_at = published_at.astimezone(timezone.utc)
            except (ValueError, OverflowError):
                continue
            if published_at > now + timedelta(minutes=5):
                continue
            if target.scheme != "https" or target.netloc.lower() != forum.hostname:
                continue
            topic = topic_path.fullmatch(target.path)
            if not topic:
                continue
            link = target._replace(query="", fragment="").geturl()
            external_id = f"{forum.hostname}-topic-{topic[1]}"
            if external_id in seen_topics:
                continue
        elif metadata_only:
            target = urlsplit(link)
            stamp = raw.get("published_parsed")
            if target.scheme != "https" or not target.hostname or target.username is not None or not stamp:
                continue
            published_at = datetime(*stamp[:6], tzinfo=timezone.utc)
            if published_at > now + timedelta(minutes=5):
                continue
            dated_entry = True
            if day_only or len(raw.get("published") or "") == 10:
                published_at = published_at.replace(hour=0, minute=0, second=0)
                metrics["published_precision"] = "day"
        else:
            pub_raw = raw.get("published_parsed") or raw.get("updated_parsed") or raw.get("published") or raw.get("updated")
            published_at = parse_datetime_utc(pub_raw)

        raw_summary = "" if metadata_only and not forum else raw.get("summary") or raw.get("description") or ""
        if not metadata_only and not raw_summary and raw.get("content"):
            content_blocks = raw.get("content")
            if isinstance(content_blocks, list) and content_blocks:
                raw_summary = content_blocks[0].get("value", "")

        if forum:
            footer = _DISCOURSE_FOOTER.search(raw_summary)
            if not footer:
                continue
            found_counts = True
            posts, participants = map(int, footer.groups())
            if posts < 2 or participants < 2:
                continue
            metrics = {"platform": "Discourse", "post_count": posts, "participants": participants}
            raw_summary = "" if metadata_only else raw_summary[:footer.start()]

        excerpt = clean_html_to_excerpt(raw_summary, max_chars=560)
        if title_ai_filter_only:
            if not is_ai_relevant(title, title_only=True):
                continue
        elif ai_filter_only and not is_ai_relevant(title, excerpt):
            continue

        tags = [t.get("term", "").strip() for t in (raw.get("tags") or []) if isinstance(t, dict) and t.get("term")]

        if forum:
            seen_topics.add(external_id)
        entries.append(
            CrawledEntry(
                external_id=external_id,
                url=link,
                discussion_url=link if forum else None,
                title=title[:500],
                excerpt=excerpt,
                author=(raw.get("author") or None),
                published_at=published_at,
                language=source.language,
                raw_metrics=metrics,
                tags=tags[:8],
            )
        )
        if len(entries) >= max_items:
            break

    if forum and parsed.entries and not found_counts:
        return CrawlResult(status="error", error="No dated Discourse topics with post and participant counts")
    if metadata_only and not dated_entry and not (forum and found_counts):
        return CrawlResult(status="error", error="Feed has no usable dated entries")
    return CrawlResult(
        status="ok",
        entries=entries,
        etag=resp.headers.get("etag"),
        last_modified=resp.headers.get("last-modified"),
    )
