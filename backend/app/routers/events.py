from __future__ import annotations

from collections import Counter
from datetime import timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.ai.analyzer import analyze_event_with_ai
from app.ai.provider import load_ai_config
from app.database import ensure_utc, get_db, utc_now
from app.integrations.glean_archiver import archive_markdown_to_glean
from app.models import Event, EventItem, GleanArchive, RawItem, Source
from app.pipeline.clustering import compute_event_similarity, find_related_discussions, merge_events, split_item_from_event
from app.pipeline.digest import build_event_markdown
from app.pipeline.insight_engine import enrich_event_deep_brief
from app.schemas import (
    EventCardOut,
    EventDetailOut,
    EventMergeRequest,
    EventStateUpdate,
    EventTimelineItemOut,
    RadarOverviewOut,
    RawItemOut,
)

router = APIRouter(prefix="/api/events", tags=["events"])


def _serialize_event_card(ev: Event) -> EventCardOut:
    source_names: list[str] = []
    seen: set[str] = set()
    has_repo = bool((ev.deep_brief_json or {}).get("repo_intel")) if isinstance(ev.deep_brief_json, dict) else False
    comment_count = len((ev.deep_brief_json or {}).get("opinion_synthesis") or []) if isinstance(ev.deep_brief_json, dict) else 0
    for link in ev.item_links:
        ri = link.raw_item
        if ri and ri.source and ri.source.name not in seen:
            seen.add(ri.source.name)
            source_names.append(ri.source.name)
        if ri and isinstance(ri.raw_metrics_json, dict):
            if ri.raw_metrics_json.get("repo"):
                has_repo = True
            if comment_count == 0 and isinstance(ri.raw_metrics_json.get("top_comments"), list):
                comment_count = len(ri.raw_metrics_json["top_comments"])
    return EventCardOut(
        id=ev.id,
        slug=ev.slug,
        title=ev.title,
        title_zh=ev.title_zh,
        summary=ev.summary,
        summary_zh=ev.summary_zh,
        category=ev.category,
        content_kind=ev.content_kind or "news",
        credibility_status=ev.credibility_status,
        bookmarked=bool(ev.bookmarked),
        is_read=bool(ev.is_read),
        importance_score=ev.importance_score,
        heat_score=ev.heat_score,
        source_count=ev.source_count,
        item_count=ev.item_count,
        entities_json=list(ev.entities_json or []),
        tags_json=list(ev.tags_json or []),
        primary_url=ev.primary_url,
        ai_analysis_json=ev.ai_analysis_json,
        ai_processed_at=ev.ai_processed_at,
        deep_brief_json=ev.deep_brief_json,
        first_seen_at=ev.first_seen_at,
        last_activity_at=ev.last_activity_at,
        source_names=source_names,
        discussion_count=comment_count,
        has_repo_intel=has_repo,
    )


def _serialize_raw_item(ri: RawItem) -> RawItemOut:
    src = ri.source
    return RawItemOut(
        id=ri.id,
        source_id=ri.source_id,
        source_name=src.name if src else "未知来源",
        source_slug=src.slug if src else "",
        credibility_tier=src.credibility_tier if src else "media",
        canonical_url=ri.canonical_url,
        title=ri.title,
        title_zh=ri.title_zh,
        excerpt=ri.excerpt,
        excerpt_zh=ri.excerpt_zh,
        author=ri.author,
        language=ri.language,
        content_kind=ri.content_kind or "news",
        discussion_url=ri.discussion_url,
        category=ri.category,
        entities_json=list(ri.entities_json or []),
        tags_json=list(ri.tags_json or []),
        raw_metrics_json=dict(ri.raw_metrics_json or {}),
        published_at=ri.published_at,
        first_seen_at=ri.first_seen_at,
        processed_at=ri.processed_at,
    )


def _primary_source_slug(ev: Event) -> str:
    for link in ev.item_links:
        if link.raw_item and link.raw_item.source:
            return link.raw_item.source.slug
    return "unknown"


def _apply_source_diversity(events: list[Event], *, max_per_source: int = 2, head_window: int = 12) -> list[Event]:
    """Soft-cap repeated single-source cards inside the top window while preserving all items."""
    selected: list[Event] = []
    deferred: list[Event] = []
    counts: Counter[str] = Counter()

    for ev in events:
        if len(selected) >= head_window:
            deferred.append(ev)
            continue
        slug = _primary_source_slug(ev)
        if counts[slug] < max_per_source:
            selected.append(ev)
            counts[slug] += 1
        else:
            deferred.append(ev)

    return selected + deferred


def _serialize_archive(arc: GleanArchive | None) -> dict | None:
    if arc is None:
        return None
    return {
        "document_id": arc.document_id,
        "document_updated_at": arc.document_updated_at,
        "action": arc.action,
        "status": arc.status,
        "error_message": arc.error_message,
        "updated_at": arc.updated_at.isoformat() if arc.updated_at else None,
    }


@router.get("/overview", response_model=RadarOverviewOut)
def get_radar_overview(
    hours: int = Query(default=48, ge=6, le=336),
    db: Session = Depends(get_db),
):
    now = utc_now()
    cutoff_24h = now - timedelta(hours=24)
    cutoff_window = now - timedelta(hours=hours)

    total_sources = db.scalar(select(func.count(Source.id)).where(Source.enabled.is_(True))) or 0
    items_24h = db.scalar(select(func.count(RawItem.id)).where(RawItem.first_seen_at >= cutoff_24h)) or 0
    total_items = db.scalar(select(func.count(RawItem.id))) or 0
    total_events = db.scalar(select(func.count(Event.id))) or 0
    official_events = (
        db.scalar(
            select(func.count(Event.id)).where(
                Event.credibility_status.in_(["official_confirmed", "code_verified"])
            )
        )
        or 0
    )
    ai_analyzed_events = db.scalar(select(func.count(Event.id)).where(Event.ai_processed_at.is_not(None))) or 0
    discourse_count = db.scalar(select(func.count(RawItem.id)).where(RawItem.content_kind == "discourse")) or 0
    bookmarked_count = db.scalar(select(func.count(Event.id)).where(Event.bookmarked.is_(True))) or 0

    window_events = (
        db.scalars(
            select(Event)
            .where(Event.last_activity_at >= cutoff_window)
            .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
            .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
            .limit(40)
        )
        .all()
    )

    if not window_events:
        window_events = (
            db.scalars(
                select(Event)
                .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
                .order_by(Event.last_activity_at.desc(), Event.importance_score.desc())
                .limit(20)
            )
            .all()
        )

    diverse_top = _apply_source_diversity(list(window_events), max_per_source=2, head_window=5)
    top_events = [_serialize_event_card(ev) for ev in diverse_top[:5]]
    top_ids = {ev.id for ev in top_events}

    rising_sorted = sorted(window_events, key=lambda e: (e.heat_score, e.source_count, e.last_activity_at), reverse=True)
    rising_diverse = _apply_source_diversity(rising_sorted, max_per_source=1, head_window=8)
    rising_candidates = [ev for ev in rising_diverse if ev.id not in top_ids][:3]
    if len(rising_candidates) < 3:
        rising_candidates = rising_diverse[:3]
    rising_events = [_serialize_event_card(ev) for ev in rising_candidates]

    discourse_rows = (
        db.scalars(
            select(RawItem)
            .where(RawItem.content_kind == "discourse", RawItem.published_at >= cutoff_window)
            .options(selectinload(RawItem.source))
            .order_by(RawItem.published_at.desc())
            .limit(35)
        )
        .all()
    )
    if not discourse_rows:
        discourse_rows = (
            db.scalars(
                select(RawItem)
                .where(RawItem.content_kind == "discourse")
                .options(selectinload(RawItem.source))
                .order_by(RawItem.published_at.desc())
                .limit(20)
            )
            .all()
        )
    discourse_rows.sort(
        key=lambda d: int((d.raw_metrics_json or {}).get("points") or 0) + int((d.raw_metrics_json or {}).get("num_comments") or 0) * 2,
        reverse=True,
    )
    hot_discussions = [_serialize_raw_item(d) for d in discourse_rows[:5]]

    entity_counts: Counter[str] = Counter()
    for ev in window_events:
        for ent in ev.entities_json or []:
            entity_counts[ent] += 1
    hot_entities = [{"name": name, "count": count} for name, count in entity_counts.most_common(12)]

    ai_cfg = load_ai_config(db)

    return RadarOverviewOut(
        stats={
            "enabled_sources": total_sources,
            "items_24h": items_24h,
            "total_items": total_items,
            "total_events": total_events,
            "verified_events": official_events,
            "ai_analyzed_events": ai_analyzed_events,
            "discourse_posts": discourse_count,
            "bookmarked_events": bookmarked_count,
        },
        top_events=top_events,
        rising_events=rising_events,
        hot_discussions=hot_discussions,
        hot_entities=hot_entities,
        ai_enabled=ai_cfg.is_ready,
    )


@router.get("", response_model=list[EventCardOut])
def list_events(
    q: str = Query(default="", max_length=160),
    category: str | None = Query(default=None),
    credibility: str | None = Query(default=None),
    content_kind: str | None = Query(default=None, pattern="^(news|discourse)$"),
    unread_only: bool = Query(default=False),
    bookmarked_only: bool = Query(default=False),
    entity: str | None = Query(default=None),
    sort: str = Query(default="heat", pattern="^(importance|heat|recent)$"),
    hours: int | None = Query(default=None, ge=1, le=2160),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Event).options(
        selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source)
    )
    if hours is not None:
        stmt = stmt.where(Event.last_activity_at >= utc_now() - timedelta(hours=hours))
    if category:
        stmt = stmt.where(Event.category == category)
    if credibility:
        stmt = stmt.where(Event.credibility_status == credibility)
    if content_kind:
        stmt = stmt.where(Event.content_kind == content_kind)
    if unread_only:
        stmt = stmt.where(Event.is_read.is_(False))
    if bookmarked_only:
        stmt = stmt.where(Event.bookmarked.is_(True))
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Event.title.ilike(pat),
                Event.title_zh.ilike(pat),
                Event.summary.ilike(pat),
                Event.summary_zh.ilike(pat),
            )
        )

    if sort == "heat":
        stmt = stmt.order_by(Event.heat_score.desc(), Event.last_activity_at.desc())
    elif sort == "recent":
        stmt = stmt.order_by(Event.last_activity_at.desc(), Event.importance_score.desc())
    else:
        stmt = stmt.order_by(Event.importance_score.desc(), Event.last_activity_at.desc())

    # If filtering by entity inside JSON array, fetch a slightly broader batch in Python for SQLite+PG compatibility
    if entity and entity.strip():
        ent_lower = entity.strip().lower()
        rows = db.scalars(stmt.limit(200)).all()
        filtered = [
            ev
            for ev in rows
            if any(ent_lower == str(e).lower() or ent_lower in str(e).lower() for e in (ev.entities_json or []))
        ]
        return [_serialize_event_card(ev) for ev in filtered[offset : offset + limit]]

    # When browsing the unfiltered first page by heat/importance, apply a light per-source diversity cap
    use_diversity = (
        offset == 0
        and sort in ("heat", "importance")
        and not q.strip()
        and not category
        and not credibility
        and not bookmarked_only
    )
    if use_diversity:
        pool = db.scalars(stmt.limit(max(limit * 3, 60))).all()
        rows = _apply_source_diversity(list(pool), max_per_source=2, head_window=min(12, limit))[:limit]
    else:
        rows = db.scalars(stmt.offset(offset).limit(limit)).all()
    return [_serialize_event_card(ev) for ev in rows]


@router.get("/entities/{entity_name}")
def get_entity_profile(
    entity_name: str,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=40, ge=1, le=100),
    db: Session = Depends(get_db),
):
    cutoff = utc_now() - timedelta(days=days)
    candidates = (
        db.scalars(
            select(Event)
            .where(Event.last_activity_at >= cutoff)
            .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
            .order_by(Event.last_activity_at.desc())
            .limit(250)
        )
        .all()
    )
    needle = entity_name.strip().lower()
    matched = [
        ev
        for ev in candidates
        if any(needle == str(e).lower() or needle in str(e).lower() for e in (ev.entities_json or []))
    ][:limit]

    verified_count = sum(1 for e in matched if e.credibility_status in ("official_confirmed", "code_verified"))
    source_set: set[str] = set()
    for ev in matched:
        for link in ev.item_links:
            if link.raw_item and link.raw_item.source:
                source_set.add(link.raw_item.source.name)

    return {
        "entity": entity_name,
        "days": days,
        "total_events": len(matched),
        "verified_events": verified_count,
        "distinct_sources": len(source_set),
        "events": [_serialize_event_card(ev).model_dump() for ev in matched],
    }


@router.post("/merge", response_model=EventDetailOut)
def merge_two_events(payload: EventMergeRequest, db: Session = Depends(get_db)):
    try:
        merged = merge_events(db, payload.target_event_id, payload.source_event_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_event_detail(merged.id, db)


@router.post("/{event_id}/split/{raw_item_id}")
def split_event_item(event_id: str, raw_item_id: str, db: Session = Depends(get_db)):
    try:
        updated_event, new_event = split_item_from_event(db, event_id, raw_item_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "original_event_id": updated_event.id,
        "new_event_id": new_event.id,
        "new_event_title": new_event.title,
    }


def _find_related_events_and_repos(db: Session, ev: Event, limit_events: int = 5, limit_repos: int = 4):
    cutoff = utc_now() - timedelta(days=14)
    candidates = (
        db.scalars(
            select(Event)
            .where(Event.id != ev.id, Event.last_activity_at >= cutoff)
            .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
            .order_by(Event.heat_score.desc(), Event.last_activity_at.desc())
            .limit(120)
        )
        .all()
    )
    ev_ents = set(ev.entities_json or [])
    scored_events: list[tuple[float, Event]] = []
    related_repos: list[dict] = []
    seen_repos: set[str] = set()

    for cand in candidates:
        cand_ents = set(cand.entities_json or [])
        shared = ev_ents & cand_ents
        sim = compute_event_similarity(
            item_title=cand.title,
            item_excerpt=cand.summary or "",
            item_entities=list(cand_ents),
            event_title=ev.title,
            event_summary=ev.summary or "",
            event_entities=list(ev_ents),
        )
        score = sim + 0.14 * len(shared) + (0.06 if cand.category == ev.category else 0.0)
        if shared or sim >= 0.18:
            scored_events.append((score, cand))

        # Collect related GitHub repos matching the same entities
        if shared:
            repo_intel = ((cand.deep_brief_json or {}).get("repo_intel") or {}) if isinstance(cand.deep_brief_json, dict) else {}
            repo_slug = str(repo_intel.get("repo") or "")
            if not repo_slug:
                for l in cand.item_links or []:
                    if l.raw_item and isinstance(l.raw_item.raw_metrics_json, dict) and l.raw_item.raw_metrics_json.get("repo"):
                        repo_slug = str(l.raw_item.raw_metrics_json["repo"])
                        break
            if repo_slug and repo_slug not in seen_repos:
                seen_repos.add(repo_slug)
                related_repos.append(
                    {
                        "repo": repo_slug,
                        "repo_url": f"https://github.com/{repo_slug}",
                        "event_id": cand.id,
                        "stars": int(repo_intel.get("stars") or 0),
                        "stars_today": int(repo_intel.get("stars_today") or 0),
                        "language": str(repo_intel.get("language") or ""),
                        "about_zh": str(repo_intel.get("about_zh") or cand.summary_zh or cand.summary or "")[:180],
                    }
                )

    scored_events.sort(key=lambda pair: pair[0], reverse=True)
    return (
        [_serialize_event_card(c) for _s, c in scored_events[:limit_events]],
        related_repos[:limit_repos],
    )


@router.get("/{event_id}", response_model=EventDetailOut)
def get_event_detail(event_id: str, db: Session = Depends(get_db)):
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")

    return _event_detail(db, ev, include_archive=True)


def _event_detail(db: Session, ev: Event, *, include_archive: bool) -> EventDetailOut:
    card = _serialize_event_card(ev)
    timeline: list[EventTimelineItemOut] = []
    sorted_links = sorted(
        ev.item_links,
        key=lambda l: ensure_utc(l.raw_item.published_at) or utc_now(),
    )
    for link in sorted_links:
        ri = link.raw_item
        timeline.append(
            EventTimelineItemOut(
                role=link.role,
                similarity_score=link.similarity_score,
                added_at=link.added_at,
                item=_serialize_raw_item(ri),
            )
        )

    related_discourse = [_serialize_raw_item(d) for d in find_related_discussions(db, ev, limit=6)]
    related_events, related_repos = _find_related_events_and_repos(db, ev, limit_events=5, limit_repos=4)

    arc = None
    if include_archive:
        arc = db.scalar(
            select(GleanArchive).where(GleanArchive.target_type == "event", GleanArchive.target_key == ev.id)
        )
    return EventDetailOut(
        **card.model_dump(),
        timeline=timeline,
        related_discussions=related_discourse,
        related_events=related_events,
        related_repos=related_repos,
        glean_archive=_serialize_archive(arc),
    )


def _public_event(event_id: str, db: Session = Depends(get_db)) -> Event:
    ev = db.get(Event, event_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return ev


@router.post("/{event_id}/public-analysis", response_model=EventDetailOut, response_model_exclude={"glean_archive"})
async def public_event_analysis(ev: Event = Depends(_public_event), db: Session = Depends(get_db)):
    if not ev.ai_analysis_json:
        try:
            cfg = load_ai_config(db)
            if (
                cfg.is_ready and cfg.provider_preset == "ollama" and not cfg.api_key
                and urlsplit(cfg.base_url).hostname in {"localhost", "127.0.0.1", "::1"}
                and "cloud" not in cfg.model.lower()
            ):
                await analyze_event_with_ai(db, ev.id, cfg=cfg)
        except Exception:
            db.rollback()
        if not ev.ai_analysis_json and not ev.deep_brief_json:
            brief = await enrich_event_deep_brief(db, ev, fetch_remote=False)
            # A local rule brief must not suppress the first explicit remote enrichment.
            ev.deep_brief_json = {**brief, "local_only": True}
            db.commit()
    return _event_detail(db, ev, include_archive=False)


@router.post("/{event_id}/public-enrich", response_model=EventDetailOut, response_model_exclude={"glean_archive"})
async def public_event_enrich(ev: Event = Depends(_public_event), db: Session = Depends(get_db)):
    if not ev.deep_brief_json or ev.deep_brief_json.get("local_only"):
        try:
            await enrich_event_deep_brief(db, ev, fetch_remote=True)
        except Exception as exc:
            db.rollback()
            raise HTTPException(status_code=503, detail="Event enrichment unavailable") from exc
    return _event_detail(db, ev, include_archive=False)


@router.post("/{event_id}/enrich-deep", response_model=EventDetailOut)
async def trigger_event_deep_enrichment(event_id: str, db: Session = Depends(get_db)):
    """On-demand zero-key full-article, GitHub README & multi-stance community opinion deep enrichment."""
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")
    await enrich_event_deep_brief(db, ev, fetch_remote=True)
    return get_event_detail(ev.id, db)


@router.patch("/{event_id}/state", response_model=EventCardOut)
def update_event_triage_state(event_id: str, payload: EventStateUpdate, db: Session = Depends(get_db)):
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if payload.bookmarked is not None:
        ev.bookmarked = payload.bookmarked
    if payload.is_read is not None:
        ev.is_read = payload.is_read
    db.commit()
    db.refresh(ev)
    return _serialize_event_card(ev)


@router.post("/{event_id}/analyze", response_model=EventDetailOut)
async def trigger_event_ai_analysis(event_id: str, db: Session = Depends(get_db)):
    try:
        await analyze_event_with_ai(db, event_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_event_detail(event_id, db)


@router.post("/{event_id}/archive-glean")
async def archive_event_to_glean(event_id: str, db: Session = Depends(get_db)):
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")

    md = build_event_markdown(ev)
    title = f"[AI HOT 事件] {ev.title_zh or ev.title}"
    try:
        arc = await archive_markdown_to_glean(
            db,
            target_type="event",
            target_key=ev.id,
            title=title,
            markdown_content=md,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"ok": True, "archive": _serialize_archive(arc)}
