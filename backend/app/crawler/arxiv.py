from __future__ import annotations

import asyncio
import time

import feedparser

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.extractor import clean_html_to_excerpt

_ARXIV_LOCK = asyncio.Lock()
_LAST_ARXIV_REQUEST_TS = 0.0
_ARXIV_MIN_INTERVAL_SECONDS = 3.1


async def fetch_arxiv_papers(source: Source) -> CrawlResult:
    """Respect arXiv official guidance: single connection & >= 3 seconds between calls."""
    global _LAST_ARXIV_REQUEST_TS

    cfg = source.config_json or {}
    max_results = int(cfg.get("max_results", 10))

    async with _ARXIV_LOCK:
        elapsed = time.monotonic() - _LAST_ARXIV_REQUEST_TS
        if elapsed < _ARXIV_MIN_INTERVAL_SECONDS:
            await asyncio.sleep(_ARXIV_MIN_INTERVAL_SECONDS - elapsed)
        try:
            async with build_http_client({"Accept": "application/atom+xml, application/xml"}) as client:
                resp = await safe_http_get(client, source.url)
        except Exception as exc:
            return CrawlResult(status="error", error=f"arXiv HTTP error: {format_crawler_error(exc)}")
        finally:
            _LAST_ARXIV_REQUEST_TS = time.monotonic()

    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"arXiv HTTP {resp.status_code}")

    parsed = feedparser.parse(resp.text)
    entries: list[CrawledEntry] = []
    for raw in parsed.entries[:max_results]:
        title = " ".join((raw.get("title") or "").split())
        link = (raw.get("link") or "").strip()
        if not title or not link:
            continue
        summary = clean_html_to_excerpt(raw.get("summary") or "", max_chars=560)
        authors = [a.get("name", "") for a in (raw.get("authors") or []) if isinstance(a, dict) and a.get("name")]
        pub_raw = raw.get("published_parsed") or raw.get("updated_parsed") or raw.get("published")

        entries.append(
            CrawledEntry(
                external_id=str(raw.get("id") or link)[:512],
                url=link,
                title=title[:500],
                excerpt=summary,
                author=", ".join(authors[:3]) or None,
                published_at=parse_datetime_utc(pub_raw),
                language="en",
                tags=["arxiv", "paper"],
            )
        )

    return CrawlResult(status="ok", entries=entries)
