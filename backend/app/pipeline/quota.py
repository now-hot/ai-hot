"""Configurable greedy quota balancer and runtime editorial quota settings."""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.config import settings
from app.models import Event, EventItem, SystemSetting

T = TypeVar("T")

SETTING_KEY_EDITORIAL = "editorial_quota"

_X_HOSTS = frozenset({"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"})
_ROLE_RANK = {"official": 5, "code": 4, "paper": 3, "media": 2, "community": 1}


def _is_x_url(url: str | None) -> bool:
    if not url:
        return False
    host = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    return host in _X_HOSTS


def _anchor_event_item(ev: Event) -> EventItem | None:
    links = [lk for lk in (ev.item_links or []) if lk.raw_item is not None]
    if not links:
        return None
    return max(
        links,
        key=lambda lk: (
            _ROLE_RANK.get(lk.role or "", 0),
            int((lk.raw_item.source.priority if lk.raw_item.source else 0) or 0),
        ),
    )


def load_editorial_quota(db: Session | None = None) -> dict[str, Any]:
    """Load effective editorial quota settings (DB admin override -> env defaults)."""
    base = {
        "max_per_source": max(1, int(settings.quota_max_per_source)),
        "max_per_category": max(1, int(settings.quota_max_per_category)),
        "max_x_share": max(0.0, min(1.0, float(settings.quota_max_x_share))),
    }
    if db is None:
        return base
    try:
        row = db.get(SystemSetting, SETTING_KEY_EDITORIAL)
        if row and isinstance(row.value_json, dict):
            raw = row.value_json
            if isinstance(raw.get("max_per_source"), int):
                base["max_per_source"] = max(1, min(20, raw["max_per_source"]))
            if isinstance(raw.get("max_per_category"), int):
                base["max_per_category"] = max(1, min(30, raw["max_per_category"]))
            if isinstance(raw.get("max_x_share"), (int, float)):
                base["max_x_share"] = max(0.0, min(1.0, float(raw["max_x_share"])))
    except Exception:
        pass
    return base


def save_editorial_quota(
    db: Session,
    *,
    max_per_source: int,
    max_per_category: int,
    max_x_share: float,
) -> dict[str, Any]:
    clean = {
        "max_per_source": max(1, min(20, int(max_per_source))),
        "max_per_category": max(1, min(30, int(max_per_category))),
        "max_x_share": round(max(0.0, min(1.0, float(max_x_share))), 3),
    }
    row = db.get(SystemSetting, SETTING_KEY_EDITORIAL)
    if row is None:
        db.add(SystemSetting(key=SETTING_KEY_EDITORIAL, value_json=clean))
    else:
        row.value_json = clean
    db.commit()
    return clean


@dataclass(frozen=True)
class QuotaPolicy:
    """Bounds repetition by source, category, and platform share during greedy selection."""

    limit: int
    max_per_source: int | None = None
    max_per_category: int | None = None
    max_platform_share: float | None = None
    capped_platforms: frozenset[str] = frozenset({"x", "social"})
    # When True (strict), items exceeding quotas are skipped rather than appended back.
    strict: bool = False


def default_digest_quota(limit: int, db: Session | None = None) -> QuotaPolicy:
    cfg = load_editorial_quota(db)
    return QuotaPolicy(
        limit=limit,
        max_per_source=cfg["max_per_source"],
        max_per_category=cfg["max_per_category"],
        max_platform_share=cfg["max_x_share"],
        strict=True,
    )


def event_source_key(ev: Event) -> str:
    anchor = _anchor_event_item(ev)
    if anchor and anchor.raw_item and anchor.raw_item.source:
        ri = anchor.raw_item
        if ri.source.source_type == "x_express" and ri.author:
            return f"x_express:{ri.author.strip().lower()}"
        return ri.source.slug or ri.source.id
    return f"event:{ev.id}"


def event_platform_key(ev: Event) -> str:
    anchor = _anchor_event_item(ev)
    if anchor and anchor.raw_item:
        ri = anchor.raw_item
        if _is_x_url(ri.canonical_url) or _is_x_url(ri.discussion_url):
            return "x"
        metrics = ri.raw_metrics_json if isinstance(ri.raw_metrics_json, dict) else {}
        if str(metrics.get("platform") or "").strip().lower() in ("x", "twitter"):
            return "x"
        if ri.source and ri.source.source_type:
            st = ri.source.source_type.lower()
            if st in ("x", "x_rankings", "x_express"):
                return "x"
            if st == "rsshub_bridge":
                cfg = ri.source.config_json if isinstance(ri.source.config_json, dict) else {}
                if str(cfg.get("bridge_kind") or "").lower() == "rsshub":
                    return "x"
            if st in ("social", "bluesky", "mastodon"):
                return "social"
            return st
    if _is_x_url(ev.primary_url):
        return "x"
    return "web"


def apply_quota(
    items: Sequence[T],
    policy: QuotaPolicy,
    *,
    source_key: Callable[[T], str],
    category_key: Callable[[T], str] | None = None,
    platform_key: Callable[[T], str] | None = None,
) -> list[T]:
    """Greedily pick up to `policy.limit` items respecting source, category, and platform caps."""
    if policy.limit <= 0 or not items:
        return []

    selected: list[T] = []
    deferred: list[T] = []
    src_counts: Counter[str] = Counter()
    cat_counts: Counter[str] = Counter()
    capped_plat_count = 0

    platform_cap: int | None = None
    if policy.max_platform_share is not None:
        share = max(0.0, min(1.0, float(policy.max_platform_share)))
        if share == 0.0:
            platform_cap = 0
        else:
            raw_cap = math.floor(policy.limit * share)
            platform_cap = max(1, raw_cap) if policy.limit >= 3 else raw_cap

    for item in items:
        if len(selected) >= policy.limit:
            break

        src = source_key(item) or "unknown"
        cat = category_key(item) if category_key else ""
        plat = platform_key(item) if platform_key else ""

        exceeds = False
        if policy.max_per_source is not None and src_counts[src] >= policy.max_per_source:
            exceeds = True
        if policy.max_per_category is not None and cat and cat_counts[cat] >= policy.max_per_category:
            exceeds = True
        if (
            platform_cap is not None
            and plat
            and plat in policy.capped_platforms
            and capped_plat_count >= platform_cap
        ):
            exceeds = True

        if exceeds:
            if not policy.strict:
                deferred.append(item)
            continue

        selected.append(item)
        src_counts[src] += 1
        if cat:
            cat_counts[cat] += 1
        if plat and plat in policy.capped_platforms:
            capped_plat_count += 1

    if not policy.strict and len(selected) < policy.limit and deferred:
        need = policy.limit - len(selected)
        selected.extend(deferred[:need])

    return selected


def balance_events(
    events: Sequence[Event],
    *,
    limit: int,
    max_per_source: int | None = None,
    max_per_category: int | None = None,
    max_platform_share: float | None = None,
    strict: bool = False,
) -> list[Event]:
    """Convenience wrapper for applying QuotaPolicy to ranked Event sequences."""
    policy = QuotaPolicy(
        limit=limit,
        max_per_source=max_per_source,
        max_per_category=max_per_category,
        max_platform_share=max_platform_share,
        strict=strict,
    )
    return apply_quota(
        events,
        policy,
        source_key=event_source_key,
        category_key=lambda ev: ev.category or "industry",
        platform_key=event_platform_key,
    )
