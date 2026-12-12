from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import utc_now
from app.database import get_db
from app.models import Event, EventItem, RawItem, Source
from app.pipeline.clustering import compute_event_similarity, x_engagement
from app.routers.admin_auth import guest_access

router = APIRouter(prefix="/api/discourse", tags=["discourse"])


@router.get("")
def list_discourse_posts(
    q: str = Query(default="", max_length=160),
    source_slug: str | None = Query(default=None),
    entity: str | None = Query(default=None),
    sort: str = Query(default="hot", pattern="^(hot|recent)$"),
    days: int = Query(default=14, ge=1, le=90),
    limit: int = Query(default=40, ge=1, le=100),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """Return community opinion posts, developer reviews, and HN top comments with linked news events."""
    cutoff = utc_now() - timedelta(days=days)
    stmt = (
        select(RawItem)
        .where(RawItem.content_kind == "discourse", RawItem.published_at >= cutoff)
        .options(selectinload(RawItem.source), selectinload(RawItem.event_links))
    )
    if source_slug:
        stmt = stmt.join(Source).where(Source.slug == source_slug)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                RawItem.title.ilike(pat),
                RawItem.title_zh.ilike(pat),
                RawItem.excerpt.ilike(pat),
                RawItem.excerpt_zh.ilike(pat),
            )
        )

    items = db.scalars(stmt.order_by(RawItem.published_at.desc()).limit(160)).all()
    if not items and not q.strip() and not source_slug:
        items = (
            db.scalars(
                select(RawItem)
                .where(RawItem.content_kind == "discourse")
                .options(selectinload(RawItem.source))
                .order_by(RawItem.published_at.desc())
                .limit(80)
            )
            .all()
        )

    if entity and entity.strip():
        ent_l = entity.strip().lower()
        items = [
            it
            for it in items
            if any(ent_l in str(e).lower() for e in (it.entities_json or [])) or ent_l in it.title.lower()
        ]

    if sort == "hot":
        def hot_score(it: RawItem) -> float:
            metrics = it.raw_metrics_json or {}
            if metrics.get("platform") == "X":
                engagement = x_engagement(metrics)
            else:
                engagement = int(metrics.get("points") or 0) + int(metrics.get("num_comments") or 0) * 2
            return engagement + (it.source.priority if it.source else 50) * 0.5

        items.sort(key=hot_score, reverse=True)

    selected = items[:limit]

    # Load recent news events once to attach top related news cards to each discussion post
    recent_news = (
        db.scalars(
            select(Event)
            .where(Event.content_kind == "news")
            .order_by(Event.last_activity_at.desc())
            .limit(80)
        )
        .all()
    )

    # Guest filters describe published posts, not the operator's configured sources.
    if guest:
        sources = db.execute(
            select(Source.slug, Source.name, func.count(RawItem.id).label("total_items"))
            .join(RawItem, RawItem.source_id == Source.id)
            .where(RawItem.content_kind == "discourse")
            .group_by(Source.slug, Source.name)
            .order_by(Source.name)
        ).all()
    else:
        sources = db.scalars(
            select(Source).where(Source.content_kind == "discourse").order_by(Source.priority.desc())
        ).all()

    posts_out = []
    for it in selected:
        metrics = dict(it.raw_metrics_json or {})
        it_ents = list(it.entities_json or [])

        # Match up to 3 related news events
        scored_news = []
        for ev in recent_news:
            shared = set(it_ents) & set(ev.entities_json or [])
            sim = compute_event_similarity(
                item_title=it.title,
                item_excerpt=it.excerpt or "",
                item_entities=it_ents,
                event_title=ev.title,
                event_summary=ev.summary or "",
                event_entities=list(ev.entities_json or []),
            )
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
            "published_at": it.published_at,
            "related_events": related_events,
        })

    return {
        "total": len(posts_out),
        "sources": [{"slug": s.slug, "name": s.name, "total_items": s.total_items} for s in sources],
        "posts": posts_out,
    }
