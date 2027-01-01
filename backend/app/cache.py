"""Lightweight in-process TTL response cache and memoization helpers for public read-only APIs."""
from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

T = TypeVar("T")

_UUID_SEG = r"[0-9a-fA-F-]{36}"
_CACHE_POLICY_RULES: tuple[tuple[re.Pattern[str], int, int], ...] = (
    # (path_regex, server_ttl_seconds, browser_max_age_seconds)
    (re.compile(r"^/api/digests/profiles$"), 300, 120),
    (re.compile(r"^/api/studio/public-skills$"), 300, 120),
    (re.compile(r"^/api/rankings/heat$"), 90, 60),
    (re.compile(r"^/api/rankings$"), 30, 20),
    (re.compile(r"^/api/editions$"), 60, 30),
    (re.compile(r"^/api/editions/weekly$"), 60, 30),
    (re.compile(r"^/api/editions/intraday$"), 30, 20),
    (re.compile(r"^/api/topics(?:/[^/]+)?$"), 45, 25),
    (re.compile(r"^/api/insights(?:/[^/]+)?$"), 45, 25),
    (re.compile(r"^/api/repos$"), 45, 25),
    (re.compile(r"^/api/graph$"), 45, 25),
    (re.compile(r"^/api/muse$"), 60, 30),
    (re.compile(r"^/api/discourse$"), 30, 20),
    (re.compile(r"^/api/express/accounts$"), 60, 30),
    (re.compile(r"^/api/express$"), 15, 15),
    (re.compile(r"^/api/events/entities/[^/]+$"), 30, 20),
    (re.compile(rf"^/api/events/(?:{_UUID_SEG}|[^/]+)/related$"), 30, 20),
    (re.compile(rf"^/api/events/(?:{_UUID_SEG}|[^/]+)$"), 25, 20),
    (re.compile(r"^/api/events$"), 15, 15),
    (re.compile(r"^/api/search/command$"), 20, 15),
)

# Endpoints whose POST requests are pure read-only queries/previews and do NOT mutate DB state
READONLY_POST_PATHS = frozenset({
    "/api/express/ask",
    "/api/studio/preview",
    "/api/studio/relay",
    "/api/digests/preview",
    "/mcp",
})


def get_cache_policy(path: str) -> tuple[int, int] | None:
    """Return (server_ttl_seconds, browser_max_age_seconds) if path is eligible for public caching & ETag."""
    for pattern, ttl, max_age in _CACHE_POLICY_RULES:
        if pattern.match(path):
            return ttl, max_age
    return None


@dataclass(slots=True)
class CachedHttpEntry:
    body: bytes
    etag: str
    content_type: str
    cache_control: str
    expires_at: float


class PublicResponseCache:
    """Thread-safe bounded LRU+TTL response cache strictly for anonymous read-only JSON responses."""

    def __init__(self, max_entries: int = 512, max_entry_bytes: int = 1_500_000) -> None:
        self._max_entries = max_entries
        self._max_entry_bytes = max_entry_bytes
        self._store: OrderedDict[str, CachedHttpEntry] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> CachedHttpEntry | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None
            if entry.expires_at <= now:
                self._store.pop(key, None)
                self._misses += 1
                return None
            self._store.move_to_end(key)
            self._hits += 1
            return entry

    def put(
        self,
        key: str,
        *,
        body: bytes,
        etag: str,
        content_type: str,
        cache_control: str,
        ttl_seconds: int,
    ) -> None:
        if ttl_seconds <= 0 or len(body) > self._max_entry_bytes:
            return
        entry = CachedHttpEntry(
            body=body,
            etag=etag,
            content_type=content_type,
            cache_control=cache_control,
            expires_at=time.monotonic() + ttl_seconds,
        )
        with self._lock:
            self._store[key] = entry
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def invalidate_all(self) -> None:
        with self._lock:
            self._store.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "entries": len(self._store),
                "hits": self._hits,
                "misses": self._misses,
            }


class TtlValueCache:
    """Small thread-safe TTL cache for internal query helpers (e.g., brief selected IDs)."""

    def __init__(self, max_entries: int = 128) -> None:
        self._max_entries = max_entries
        self._store: OrderedDict[Any, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get_or_set(self, key: Any, ttl_seconds: float, factory: Callable[[], T]) -> T:
        if ttl_seconds <= 0:
            return factory()
        now = time.monotonic()
        with self._lock:
            hit = self._store.get(key)
            if hit is not None and hit[0] > now:
                self._store.move_to_end(key)
                return hit[1]
        value = factory()
        with self._lock:
            self._store[key] = (time.monotonic() + ttl_seconds, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)
        return value

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


public_response_cache = PublicResponseCache()
internal_ttl_cache = TtlValueCache()


def compute_weak_etag(body: bytes) -> str:
    return f'W/"{hashlib.sha256(body).hexdigest()[:16]}"'


def clear_all_caches() -> None:
    public_response_cache.invalidate_all()
    internal_ttl_cache.clear()
