from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import struct_time
from typing import Any

import httpx
from dateutil import parser as date_parser

from app.config import settings
from app.database import utc_now


@dataclass
class CrawledEntry:
    url: str
    title: str
    excerpt: str = ""
    external_id: str | None = None
    author: str | None = None
    published_at: datetime | None = None
    language: str | None = None
    discussion_url: str | None = None
    raw_metrics: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)


@dataclass
class CrawlResult:
    status: str  # ok | not_modified | error
    entries: list[CrawledEntry] = field(default_factory=list)
    etag: str | None = None
    last_modified: str | None = None
    error: str | None = None


def format_crawler_error(exc: Exception) -> str:
    """Return a non-empty error description including the exception type when helpful."""
    name = type(exc).__name__
    detail = str(exc).strip()
    if name == "UnsafeUrlError" and detail:
        return detail
    if not detail:
        return name
    if detail.startswith(f"{name}:") or name in detail:
        return detail
    return f"{name}: {detail}"


def parse_datetime_utc(value: Any) -> datetime:
    now = utc_now()
    if value is None:
        return now
    try:
        if isinstance(value, datetime):
            dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
            dt = dt.astimezone(timezone.utc)
        elif isinstance(value, struct_time):
            dt = datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc)
        elif isinstance(value, (int, float)):
            dt = datetime.fromtimestamp(value, tz=timezone.utc)
        elif isinstance(value, str) and value.strip():
            dt = date_parser.parse(value.strip())
            dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            dt = dt.astimezone(timezone.utc)
        else:
            return now
        # Clamp malformed far-future timestamps
        if dt > now:
            return now
        return dt
    except Exception:
        return now


def build_http_client(
    extra_headers: dict[str, str] | None = None,
    *,
    timeout_seconds: float | None = None,
) -> httpx.AsyncClient:
    headers = {
        "User-Agent": settings.crawler_user_agent,
        "Accept": "*/*",
    }
    if extra_headers:
        headers.update(extra_headers)
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_seconds or settings.http_timeout_seconds),
        follow_redirects=True,
        headers=headers,
        proxy=settings.crawler_proxy or None,
    )
