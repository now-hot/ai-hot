from __future__ import annotations

import math
from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session, load_only, selectinload

from app.crawler.x_rankings import BOARDS
from app.database import ensure_utc, get_db, utc_now
from app.models import Event, EventItem, RawItem, Source
from app.pipeline.classifier import VENDOR_ENTITIES
from app.pipeline.clustering import tokenize_text, x_engagement
from app.routers.admin_auth import guest_access

router = APIRouter(prefix="/api/discourse", tags=["discourse"])


def _channel(source: Source) -> str:
    if source.source_type == "x_rankings" or source.slug.startswith("bridge-x-"):
        return "x"
    if (source.source_type in {"hackernews", "v2ex", "juejin", "lobsters", "reddit"}
            or source.slug.startswith(("v2ex-", "reddit-")) or (source.config_json or {}).get("discourse_forum")):
        return "forum"
    if source.source_type in {"bluesky", "mastodon"}:
        return "social"
    return "articles"


def _board_status(source: Source, now: datetime) -> str:
    if not source.enabled:
        return "unavailable"
    error = source.last_error or ""
    if "access restricted" in error or "HTTP 403" in error or "HTTP 429" in error:
        return "restricted"
    last_ok = ensure_utc(source.last_success_at)
    if error or (last_ok and now - last_ok > timedelta(minutes=max(90, source.poll_interval_minutes * 3))):
        return "stale"
    return "ok" if last_ok else "waiting"


def _fresh_sample(metrics: dict, now: datetime) -> bool:
    try:
        stamp = ensure_utc(datetime.fromisoformat(metrics["activity_sampled_at"]))
        return timedelta(0) <= now - stamp <= timedelta(minutes=15)
    except (KeyError, TypeError, ValueError):
        return False


def _hot_score(item: RawItem, now: datetime) -> float:
    metrics = item.raw_metrics_json or {}
    if metrics.get("platform") == "X":
        engagement = x_engagement(metrics)
    else:
        engagement = (int(metrics.get("points") or 0) + 2 * int(metrics.get("num_comments") or 0)
                      + int(metrics.get("post_count") or 0) + 2 * int(metrics.get("participants") or 0))
    momentum = 0.0
    if metrics.get("activity_sampled_at") and _fresh_sample(metrics, now):
        momentum = math.log1p(2 * (metrics.get("recent_comments_15m") or 0)
                              + (metrics.get("recent_comments_1h") or 0))
    hours = max(0.0, (now - ensure_utc(item.published_at)).total_seconds() / 3600)
    return (item.source.priority / 20 + 2.5 * math.log1p(max(0, engagement)) + 4 * momentum) / (1 + hours / 18) ** 0.7


@router.get("")
def list_discourse_posts(
    q: str = Query(default="", max_length=160),
    source_slug: str | None = Query(default=None, max_length=120),
    channel: str = Query(default="all", pattern="^(all|x|forum|social|articles)$"),
    category: str | None = Query(default=None, max_length=64),
    entity: str | None = Query(default=None),
    sort: str = Query(default="hot", pattern="^(hot|recent)$"),
    days: int = Query(default=14, ge=1, le=90),
    limit: int = Query(default=40, ge=1, le=100),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """Return community opinion posts, developer reviews, and HN top comments with linked news events."""
    now = utc_now()
    cutoff = now - timedelta(days=days)
    sources = db.scalars(
        select(Source).where(Source.content_kind == "discourse").order_by(Source.priority.desc(), Source.slug)
    ).all()
    channels = {s.id: _channel(s) for s in sources}
    boards = {
        s.slug: s for s in sources if s.source_type == "x_rankings" and BOARDS.get(s.slug) == s.url
    }
    filters = [RawItem.content_kind == "discourse", RawItem.published_at >= cutoff, RawItem.published_at <= now]
    if category:
        filters.append(RawItem.category == category)
    if q.strip():
        pat = f"%{q.strip()}%"
        filters.append(or_(
            RawItem.title.ilike(pat), RawItem.title_zh.ilike(pat),
            RawItem.excerpt.ilike(pat), RawItem.excerpt_zh.ilike(pat),
        ))
    if entity and entity.strip():
        name = f"%{entity.strip()}%"
        filters.append(or_(RawItem.title.ilike(name), cast(RawItem.entities_json, String).ilike(name)))

    # Count the same publication window the reader can actually open. A cross-listed
    # X post counts once in the channel, but is discoverable from either board.
    counts = dict(db.execute(
        select(RawItem.source_id, func.count()).where(*filters).group_by(RawItem.source_id)
    ).all())
    channel_counts = Counter()
    for source_id, count in counts.items():
        channel_counts[channels.get(source_id, "articles")] += count
    scoped = [s for s in sources if channel == "all" or channels[s.id] == channel]
    filters.append(RawItem.source_id.in_([s.id for s in scoped]))
    board_matches = {}
    if channel in ("all", "x") and boards:
        for slug, src in boards.items():
            board_matches[slug] = or_(
                RawItem.source_id == src.id,
                RawItem.raw_metrics_json["boards"][slug]["observed_at"].as_string().is_not(None),
            )
        board_counts = db.execute(select(*[
            func.count().filter(expr) for expr in board_matches.values()
        ]).where(*filters, RawItem.source_id.in_([s.id for s in boards.values()]))).one()
        for src, n in zip(boards.values(), board_counts):
            counts[src.id] = n
    if source_slug:
        if source_slug in board_matches:
            filters.extend([RawItem.source_id.in_([s.id for s in boards.values()]), board_matches[source_slug]])
        else:
            filters.append(RawItem.source_id.in_([s.id for s in scoped if s.slug == source_slug]))

    order = (RawItem.published_at.desc(), RawItem.id)
    stmt = select(RawItem).where(*filters).options(selectinload(RawItem.event_links)).order_by(*order)
    if sort == "hot":
        # Bound each source separately so a single busy timeline cannot evict
        # a slower board from the candidate set before scoring.
        candidates = select(
            RawItem.id,
            func.row_number().over(partition_by=RawItem.source_id, order_by=order).label("pos"),
        ).where(*filters).subquery()
        stmt = stmt.where(RawItem.id.in_(
            select(candidates.c.id).where(candidates.c.pos <= max(50, limit))
        ))
        ranked = sorted(
            ((_hot_score(it, now), it) for it in db.scalars(stmt)), key=lambda pair: pair[0], reverse=True,
        )
        if not source_slug:
            # First appearances keep full weight. A busy feed may still fill otherwise empty places.
            frequency = Counter()
            for index, (score, item) in enumerate(ranked):
                ranked[index] = (score / (1 + 0.13 * frequency[item.source_id]), item)
                frequency[item.source_id] += 1
            ranked.sort(key=lambda pair: pair[0], reverse=True)
        selected = [item for _, item in ranked[:limit]]
    else:
        selected = db.scalars(stmt.limit(limit)).all()

    # Load recent news events once with lean columns and pre-tokenize ONCE (O(N+M) instead of O(N*M))
    recent_news = (
        db.scalars(
            select(Event)
            .where(Event.content_kind == "news")
            .options(
                load_only(
                    Event.id,
                    Event.title,
                    Event.title_zh,
                    Event.summary,
                    Event.category,
                    Event.credibility_status,
                    Event.entities_json,
                    Event.last_activity_at,
                )
            )
            .order_by(Event.last_activity_at.desc())
            .limit(80)
        )
        .all()
    )
    news_index = []
    for ev in recent_news:
        ev_ents = set(ev.entities_json or [])
        t2 = frozenset(tokenize_text(ev.title))
        b2 = t2 | frozenset(tokenize_text((ev.summary or "")[:240]))
        news_index.append((ev, ev_ents, ev_ents & VENDOR_ENTITIES, t2, b2))

    posts_out = []
    for it in selected:
        metrics = dict(it.raw_metrics_json or {})
        snapshots = metrics.get("boards") or {}
        # Keep the latest combined metrics at the top level for existing readers.
        # Board-specific numbers and their own timestamps are returned separately.
        sampled = bool(metrics.get("activity_sampled_at")) and _fresh_sample(metrics, now)
        it_ents = list(it.entities_json or [])
        it_ent_set = set(it_ents)
        it_vendors = it_ent_set & VENDOR_ENTITIES
        t1 = frozenset(tokenize_text(it.title))
        b1 = t1 | frozenset(tokenize_text((it.excerpt or "")[:240]))

        # Match up to 3 related news events using pre-tokenized sets
        scored_news = []
        for ev, ev_ents, ev_vendors, t2, b2 in news_index:
            if it_vendors and ev_vendors and not (it_vendors & ev_vendors):
                sim = 0.0
            elif not t1 or not t2:
                sim = 0.0
            else:
                inter = len(t1 & t2)
                union = len(t1) + len(t2) - inter
                jacc = inter / union if union else 0.0
                ov = inter / min(len(t1), len(t2))
                b_cos = len(b1 & b2) / math.sqrt(max(len(b1) * len(b2), 1))
                shared_e = it_ent_set & ev_ents
                e_bonus = min(0.18, 0.09 * len(shared_e)) if shared_e else 0.0
                sim = round(min(1.0, 0.45 * jacc + 0.25 * ov + 0.20 * b_cos + e_bonus), 4)
            shared = it_ent_set & ev_ents
            if sim >= 0.18 or (shared and sim >= 0.10) or (len(shared) >= 2) or (shared and ev.category == it.category):
                scored_news.append((sim + 0.12 * len(shared), ev))
        scored_news.sort(key=lambda pair: pair[0], reverse=True)
        related_events = [
            {
                "id": ev.id,
                "title": ev.title_zh or ev.title,
                "credibility_status": ev.credibility_status,
            }
            for _s, ev in scored_news[:3]
        ]
        own_event_id = it.event_links[0].event_id if getattr(it, "event_links", None) else None

        posts_out.append({
            "id": it.id,
            "event_id": own_event_id,
            "source_id": it.source_id,
            "source_name": it.source.name if it.source else "社区",
            "source_slug": it.source.slug if it.source else "",
            "channel": channels.get(it.source_id, "articles"),
            "observed_at": metrics.get("observed_at"),
            "first_seen_at": ensure_utc(it.first_seen_at),
            "activity_sampled_at": metrics.get("activity_sampled_at") if sampled else None,
            "recent_comments_1h": metrics.get("recent_comments_1h") if sampled else None,
            "recent_comments_15m": metrics.get("recent_comments_15m") if sampled else None,
            "last_comment_at": metrics.get("last_comment_at") if sampled else None,
            "board_snapshots": [
                {"slug": slug, **{key: snap.get(key) for key in (
                    "observed_at", "compared_at", "impressions", "impressions_delta", "impressions_per_hour", "points",
                )}}
                for slug, snap in snapshots.items() if slug in boards
            ],
            "title": it.title,
            "title_zh": it.title_zh,
            "excerpt": it.excerpt,
            "excerpt_zh": it.excerpt_zh,
            "canonical_url": it.canonical_url,
            "discussion_url": it.discussion_url or metrics.get("hn_url") or metrics.get("discussion_url") or it.canonical_url,
            "author": it.author,
            "category": it.category,
            "entities": it_ents,
            "tags": list(it.tags_json or []),
            "points": metrics.get("points"),
            "num_comments": metrics.get("num_comments"),
            "impressions": metrics.get("impressions"),
            "impressions_per_hour": metrics.get("impressions_per_hour"),
            "post_count": metrics.get("post_count"),
            "participants": metrics.get("participants"),
            "reading_time_minutes": metrics.get("reading_time_minutes"),
            "top_comments": metrics.get("top_comments") or [],
            "published_at": ensure_utc(it.published_at),
            "related_events": related_events,
        })

    return {
        "total": len(posts_out),
        "as_of": now,
        "channel_counts": {"all": sum(channel_counts.values()), **channel_counts},
        "sources": [
            {"slug": s.slug, "name": s.name, "total_items": counts.get(s.id, 0)}
            for s in scoped if not guest or counts.get(s.id)
        ],
        # Public health for the three built-in URLs only. Never expose raw collector errors.
        "boards": [
            {"slug": s.slug, "url": BOARDS[s.slug], "status": _board_status(s, now),
             "last_success_at": ensure_utc(s.last_success_at), "total_items": counts.get(s.id, 0)}
            for s in boards.values()
        ] if channel in ("all", "x") else [],
        "posts": posts_out,
    }
