from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session, defer, selectinload

from app.ai.analyzer import analyze_event_with_ai
from app.database import ensure_utc, get_db, utc_now
from app.integrations.glean_archiver import archive_markdown_to_glean
from app.models import Event, EventItem, EventNote, GeneratedPost, GleanArchive, RawItem, Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.clustering import (
    compute_event_similarity,
    effective_heat_score,
    find_related_discussions,
    merge_events,
    split_item_from_event,
)
from app.pipeline.deep_reader import clean_summary_text
from app.pipeline.digest import build_event_markdown
from app.pipeline.editorial import (
    _PROMO,
    classify_progress,
    collapse_same_repo_releases,
    is_prerelease_repo_event,
    select_highlights,
    selection_reason,
)
from app.pipeline.history_context import find_prior_context
from app.pipeline.insight_engine import enrich_event_deep_brief
from app.pipeline.intraday_brief import event_has_substantive_summary
from app.pipeline.profiles import build_event_profile_view
from app.pipeline.quota import balance_events, load_editorial_quota
from app.routers.admin_auth import guest_access
from app.schemas import (
    EventCardOut,
    EventDetailOut,
    EventMergeRequest,
    EventNoteIn,
    EventNoteOut,
    EventRelatedOut,
    EventStateUpdate,
    EventTimelineItemOut,
    LinkedPostSummary,
    RawItemOut,
)

router = APIRouter(prefix="/api/events", tags=["events"])

# Batch / ranking / long-cycle source types that have dedicated pages (/repos, /discourse)
# and should be excluded when the homepage requests `realtime_only=true`.
NON_REALTIME_SOURCE_TYPES: tuple[str, ...] = (
    "github_trending",
    "huggingface_models",
    "podcast",
    "devto",
    "juejin",
)


def _is_non_realtime_only_event(ev: Event) -> bool:
    """Return True if an event is backed exclusively by non-realtime ranking/batch sources."""
    source_types = [
        lk.raw_item.source.source_type
        for lk in (ev.item_links or [])
        if lk.raw_item is not None and lk.raw_item.source is not None
    ]
    return bool(source_types) and all(st in NON_REALTIME_SOURCE_TYPES for st in source_types)


def _is_offtopic_title_filtered_event(ev: Event) -> bool:
    """Return True when a single-source event from a strict-headline feed fails AI title relevance."""
    links = [lk for lk in (ev.item_links or []) if lk.raw_item is not None and lk.raw_item.source is not None]
    if not links:
        return False
    if not all((lk.raw_item.source.config_json or {}).get("title_ai_filter_only") for lk in links):
        return False
    return not is_ai_relevant(ev.title or "", title_only=True)


def _best_clean_event_summaries(ev: Event) -> tuple[str, str | None]:
    """Return sanitized (summary, summary_zh) free of title duplication, GitHub badges, and HN boilerplate."""
    brief = ev.deep_brief_json if isinstance(ev.deep_brief_json, dict) else {}
    ai = ev.ai_analysis_json if isinstance(ev.ai_analysis_json, dict) else {}

    title_ref_zh = ev.title_zh or ev.title
    summary_zh = clean_summary_text(title_ref_zh, ev.summary_zh)
    if not summary_zh:
        one_liner = clean_summary_text(title_ref_zh, str(ai.get("one_liner_zh") or ""))
        if one_liner:
            summary_zh = one_liner
    if not summary_zh:
        for para in brief.get("detailed_paragraphs_zh") or []:
            cand = clean_summary_text(title_ref_zh, str(para or ""))
            if cand:
                summary_zh = cand[:320]
                break

    summary_en = clean_summary_text(ev.title, ev.summary)
    if not summary_en:
        for para in brief.get("detailed_paragraphs") or []:
            cand = clean_summary_text(ev.title, str(para or ""))
            if cand:
                summary_en = cand[:320]
                break

    return summary_en, (summary_zh or None)


def _compact_brief(brief: dict | None) -> dict | None:
    if not isinstance(brief, dict):
        return None
    out: dict = {}
    if brief.get("one_liner_zh"):
        out["one_liner_zh"] = brief["one_liner_zh"]
    if brief.get("hard_signals"):
        out["hard_signals"] = list(brief["hard_signals"])[:4]
    repo = brief.get("repo_intel")
    if isinstance(repo, dict) and repo.get("repo"):
        out["repo_intel"] = {"repo": repo["repo"]}
    return out or None


def _compact_ai_analysis(ai: dict | None) -> dict | None:
    if not isinstance(ai, dict):
        return None
    out = {k: ai[k] for k in ("one_liner_zh", "core_change") if ai.get(k)}
    return out or None


def _format_raw_item_source_label(ri: RawItem) -> str:
    src = ri.source
    if src is None:
        return ""
    if src.source_type == "x_express":
        metrics = ri.raw_metrics_json if isinstance(ri.raw_metrics_json, dict) else {}
        plat = "Bluesky" if str(metrics.get("platform") or "").lower() == "bluesky" else "X"
        handle = str(metrics.get("author_handle") or (ri.author or "").lstrip("@")).strip()
        name = str(metrics.get("author_name") or "").split("(", 1)[0].strip()
        if name and handle and name.lower() != handle.lower():
            return f"{plat} · {name} (@{handle})"
        if handle:
            return f"{plat} · @{handle}"
    return src.name


def _serialize_event_card(
    ev: Event,
    *,
    guest: bool = False,
    compact: bool = False,
    include_deep_article: bool = False,
    heat_override: float | None = None,
) -> EventCardOut:
    source_names: list[str] = []
    seen: set[str] = set()
    brief = ev.deep_brief_json if isinstance(ev.deep_brief_json, dict) else None
    has_repo = bool(brief.get("repo_intel")) if brief else False
    comment_count = len(brief.get("opinion_synthesis") or []) if brief else 0
    for link in ev.item_links:
        ri = link.raw_item
        if ri and ri.source:
            label = _format_raw_item_source_label(ri)
            if label and label not in seen:
                seen.add(label)
                source_names.append(label)
        if ri and isinstance(ri.raw_metrics_json, dict):
            if ri.raw_metrics_json.get("repo"):
                has_repo = True
            if comment_count == 0 and isinstance(ri.raw_metrics_json.get("top_comments"), list):
                comment_count = len(ri.raw_metrics_json["top_comments"])
    clean_en, clean_zh = _best_clean_event_summaries(ev)
    has_art = bool(
        (include_deep_article and ev.deep_article_json)
        or event_has_substantive_summary(ev)
    )
    return EventCardOut(
        id=ev.id,
        slug=ev.slug,
        title=ev.title,
        title_zh=ev.title_zh,
        summary=clean_en,
        summary_zh=clean_zh,
        category=ev.category,
        content_kind=ev.content_kind or "news",
        credibility_status=ev.credibility_status,
        bookmarked=not guest and bool(ev.bookmarked),
        is_read=not guest and bool(ev.is_read),
        importance_score=ev.importance_score,
        heat_score=ev.heat_score if heat_override is None else heat_override,
        source_count=ev.source_count,
        item_count=ev.item_count,
        entities_json=list(ev.entities_json or []),
        tags_json=list(ev.tags_json or []),
        primary_url=ev.primary_url,
        ai_analysis_json=_compact_ai_analysis(ev.ai_analysis_json) if compact else ev.ai_analysis_json,
        ai_processed_at=ev.ai_processed_at,
        deep_brief_json=_compact_brief(brief) if compact else ev.deep_brief_json,
        deep_article_json=ev.deep_article_json if include_deep_article else None,
        first_seen_at=ev.first_seen_at,
        last_activity_at=ev.last_activity_at,
        source_names=source_names,
        discussion_count=comment_count,
        has_repo_intel=has_repo,
        has_deep_article=has_art,
    )


def _serialize_raw_item(ri: RawItem) -> RawItemOut:
    src = ri.source
    clean_excerpt = clean_summary_text(ri.title, ri.excerpt)
    clean_excerpt_zh = clean_summary_text(ri.title_zh or ri.title, ri.excerpt_zh) or None
    return RawItemOut(
        id=ri.id,
        source_id=ri.source_id,
        source_name=src.name if src else "未知来源",
        source_slug=src.slug if src else "",
        credibility_tier=src.credibility_tier if src else "media",
        canonical_url=ri.canonical_url,
        title=ri.title,
        title_zh=ri.title_zh,
        excerpt=clean_excerpt,
        excerpt_zh=clean_excerpt_zh,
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


def _apply_source_diversity(
    events: list[Event],
    *,
    max_per_source: int = 2,
    head_window: int = 12,
    max_per_category: int | None = None,
    max_platform_share: float | None = None,
) -> list[Event]:
    """Balance repeated single-source/category cards inside the top window while preserving remaining items."""
    if not events:
        return []
    head = balance_events(
        events,
        limit=min(head_window, len(events)),
        max_per_source=max_per_source,
        max_per_category=max_per_category,
        max_platform_share=max_platform_share,
        strict=False,
    )
    head_ids = {ev.id for ev in head}
    tail = [ev for ev in events if ev.id not in head_ids]
    return head + tail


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


GUEST_MAX_HOURS = 720
GUEST_MAX_OFFSET = 450


@router.get("", response_model=list[EventCardOut])
def list_events(
    featured: bool = Query(default=False),
    q: str = Query(default="", max_length=160),
    category: str | None = Query(default=None),
    credibility: str | None = Query(default=None),
    first_party_only: bool = Query(default=False),
    content_kind: str | None = Query(default=None, pattern="^(news|discourse)$"),
    realtime_only: bool = Query(default=False),
    unread_only: bool = Query(default=False),
    bookmarked_only: bool = Query(default=False),
    entity: str | None = Query(default=None),
    sort: str = Query(default="heat", pattern="^(importance|heat|recent)$"),
    hours: int | None = Query(default=None, ge=1, le=2160),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    compact: bool = Query(default=False),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    if guest:
        unread_only = bookmarked_only = False
        # Bound anonymous history scans. Deeper history stays in the admin workspace.
        hours = min(hours or GUEST_MAX_HOURS, GUEST_MAX_HOURS)
        if offset >= GUEST_MAX_OFFSET:
            return []
    now = utc_now()
    cred_values = [c.strip() for c in (credibility or "").split(",") if c.strip()]
    if featured:
        if content_kind == "discourse" or offset >= 30:
            return []
        rows = select_highlights(
            db, now - timedelta(hours=min(hours or 720, 720)), now,
            limit=30, category=category, q=q.strip(), entity=entity,
        )
        cards = []
        for ev in rows:
            if first_party_only and ev.credibility_status != "official_confirmed":
                continue
            if cred_values and ev.credibility_status not in cred_values:
                continue
            if realtime_only and _is_non_realtime_only_event(ev):
                continue
            if (unread_only and ev.is_read) or (bookmarked_only and not ev.bookmarked):
                continue
            card = _serialize_event_card(
                ev,
                guest=guest,
                compact=compact,
                heat_override=effective_heat_score(ev, now=now),
            )
            card.selection_reason = selection_reason(ev)
            cards.append(card)
        return cards[offset:offset + limit]
    stmt = select(Event).options(
        defer(Event.deep_article_json),
        selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source),
    )
    stmt = stmt.where(Event.last_activity_at <= now)
    if hours is not None:
        stmt = stmt.where(Event.last_activity_at >= now - timedelta(hours=hours))
    if category:
        stmt = stmt.where(Event.category == category)
    if first_party_only:
        stmt = stmt.where(Event.credibility_status == "official_confirmed")
    if cred_values:
        stmt = stmt.where(Event.credibility_status.in_(cred_values))
    effective_kind = content_kind or ("news" if realtime_only else None)
    if effective_kind:
        stmt = stmt.where(Event.content_kind == effective_kind)
    if realtime_only:
        has_realtime_source = exists(
            select(1)
            .select_from(EventItem)
            .join(RawItem, RawItem.id == EventItem.raw_item_id)
            .join(Source, Source.id == RawItem.source_id)
            .where(
                EventItem.event_id == Event.id,
                Source.source_type.notin_(NON_REALTIME_SOURCE_TYPES),
            )
        )
        has_any_source = exists(select(1).where(EventItem.event_id == Event.id))
        stmt = stmt.where(or_(has_realtime_source, ~has_any_source))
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
        # For active windows, pre-fetch by recency first so fresh breaking events are never
        # truncated by stale persisted heat_score before live decay re-ranking.
        if hours is not None and hours <= 168:
            stmt = stmt.order_by(Event.last_activity_at.desc(), Event.heat_score.desc())
        else:
            stmt = stmt.order_by(Event.heat_score.desc(), Event.last_activity_at.desc())
    elif sort == "recent":
        stmt = stmt.order_by(Event.last_activity_at.desc(), Event.importance_score.desc())
    else:
        stmt = stmt.order_by(Event.importance_score.desc(), Event.last_activity_at.desc())

    def _clean_pool(ev_list: list[Event]) -> list[Event]:
        out: list[Event] = []
        for ev in ev_list:
            if _PROMO.search(ev.title or "") or _PROMO.search(ev.title_zh or ""):
                continue
            if realtime_only and (is_prerelease_repo_event(ev) or _is_offtopic_title_filtered_event(ev)):
                continue
            out.append(ev)
        return out

    # When browsing the unfiltered first page by heat/importance, apply a light per-source diversity cap
    use_diversity = (
        offset == 0
        and sort in ("heat", "importance")
        and not q.strip()
        and not category
        and not cred_values
        and not first_party_only
        and not bookmarked_only
        and not (entity and entity.strip())
    )

    if entity and entity.strip():
        ent_lower = entity.strip().lower()
        pool = _clean_pool(list(db.scalars(stmt.limit(240)).all()))
        filtered = [
            ev
            for ev in pool
            if any(ent_lower == str(e).lower() or ent_lower in str(e).lower() for e in (ev.entities_json or []))
        ]
        if sort == "heat":
            heat_map = {ev.id: effective_heat_score(ev, now=now) for ev in filtered}
            filtered.sort(
                key=lambda ev: (heat_map[ev.id], ensure_utc(ev.last_activity_at) or now),
                reverse=True,
            )
            if realtime_only:
                filtered = collapse_same_repo_releases(filtered)
            page_rows = filtered[offset : offset + limit]
            return [
                _serialize_event_card(ev, guest=guest, compact=compact, heat_override=heat_map[ev.id])
                for ev in page_rows
            ]
        if realtime_only:
            filtered = collapse_same_repo_releases(filtered)
        page_rows = filtered[offset : offset + limit]
        return [
            _serialize_event_card(
                ev, guest=guest, compact=compact, heat_override=effective_heat_score(ev, now=now)
            )
            for ev in page_rows
        ]

    if sort == "heat":
        pool_limit = max((offset + limit) * 4, 240)
        pool = _clean_pool(list(db.scalars(stmt.limit(pool_limit)).all()))
        heat_map = {ev.id: effective_heat_score(ev, now=now) for ev in pool}
        pool.sort(
            key=lambda ev: (heat_map[ev.id], ensure_utc(ev.last_activity_at) or now),
            reverse=True,
        )
        if realtime_only or use_diversity:
            pool = collapse_same_repo_releases(pool)
        if use_diversity:
            quota = load_editorial_quota(db)
            rows = _apply_source_diversity(
                pool,
                max_per_source=min(2, quota["max_per_source"]),
                head_window=min(12, limit),
                max_per_category=max(2, quota["max_per_category"]),
                max_platform_share=quota["max_x_share"],
            )[:limit]
        else:
            rows = pool[offset : offset + limit]
        return [
            _serialize_event_card(ev, guest=guest, compact=compact, heat_override=heat_map[ev.id])
            for ev in rows
        ]

    if use_diversity:
        quota = load_editorial_quota(db)
        pool = collapse_same_repo_releases(_clean_pool(list(db.scalars(stmt.limit(max(limit * 3, 60))).all())))
        rows = _apply_source_diversity(
            pool,
            max_per_source=min(2, quota["max_per_source"]),
            head_window=min(12, limit),
            max_per_category=max(2, quota["max_per_category"]),
            max_platform_share=quota["max_x_share"],
        )[:limit]
    elif realtime_only:
        pool_limit = max((offset + limit) * 3, 120)
        pool = collapse_same_repo_releases(_clean_pool(list(db.scalars(stmt.limit(pool_limit)).all())))
        rows = pool[offset : offset + limit]
    else:
        rows = _clean_pool(list(db.scalars(stmt.offset(offset).limit(limit)).all()))
    return [
        _serialize_event_card(
            ev, guest=guest, compact=compact, heat_override=effective_heat_score(ev, now=now)
        )
        for ev in rows
    ]


@router.get("/entities/{entity_name}")
def get_entity_profile(
    entity_name: str,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=40, ge=1, le=100),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    now = utc_now()
    cutoff = now - timedelta(days=days)
    candidates = (
        db.scalars(
            select(Event)
            .where(Event.last_activity_at >= cutoff)
            .options(
                defer(Event.deep_article_json),
                selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source),
            )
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
        "events": [
            _serialize_event_card(
                ev,
                guest=guest,
                compact=True,
                heat_override=effective_heat_score(ev, now=now),
            ).model_dump()
            for ev in matched
        ],
    }


@router.post("/merge", response_model=EventDetailOut)
def merge_two_events(payload: EventMergeRequest, db: Session = Depends(get_db)):
    try:
        merged = merge_events(db, payload.target_event_id, payload.source_event_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_event_detail(merged.id, profile="news", db=db, guest=False)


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


def _find_related_events_and_repos(db: Session, ev: Event, *, guest: bool, limit_events: int = 5, limit_repos: int = 4):
    cutoff = utc_now() - timedelta(days=14)
    candidates = (
        db.scalars(
            select(Event)
            .where(Event.id != ev.id, Event.last_activity_at >= cutoff)
            .options(
                defer(Event.deep_article_json),
                selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source),
            )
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
        [_serialize_event_card(c, guest=guest, compact=True) for _s, c in scored_events[:limit_events]],
        related_repos[:limit_repos],
    )


@router.get("/{event_id}/related", response_model=EventRelatedOut)
def get_event_related(
    event_id: str,
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """On-demand related events & open-source repos for lazy loading in the homepage reader tab."""
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(
            defer(Event.deep_article_json),
            defer(Event.deep_brief_json),
            defer(Event.ai_analysis_json),
        )
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")
    related_events, related_repos = _find_related_events_and_repos(db, ev, guest=guest)
    return EventRelatedOut(
        event_id=ev.id,
        related_events=related_events,
        related_repos=related_repos,
    )


@router.get("/{event_id}", response_model=EventDetailOut)
def get_event_detail(
    event_id: str,
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
    profile: str = Query(default="news", pattern="^(news|creator|research)$"),
    lite: bool = Query(default=False),
):
    stmt = select(Event).where(or_(Event.id == event_id, Event.slug == event_id))
    if lite:
        stmt = stmt.options(
            defer(Event.deep_article_json),
            selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source),
        )
    else:
        stmt = stmt.options(
            selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source),
        )
    ev = db.scalar(stmt)
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")

    card = _serialize_event_card(
        ev,
        guest=guest,
        compact=False,
        include_deep_article=not lite,
        heat_override=effective_heat_score(ev),
    )
    timeline: list[EventTimelineItemOut] = []
    sorted_links = sorted(
        ev.item_links,
        key=lambda l: ensure_utc(l.raw_item.published_at) or utc_now(),
    )
    progress = classify_progress(link.raw_item for link in sorted_links)
    for link in sorted_links:
        ri = link.raw_item
        timeline.append(
            EventTimelineItemOut(
                progress=progress[ri.id].kind if ri.id in progress else None,
                role=link.role,
                similarity_score=link.similarity_score,
                added_at=link.added_at,
                item=_serialize_raw_item(ri),
            )
        )

    related_discourse = [_serialize_raw_item(d) for d in find_related_discussions(db, ev, limit=6)]
    if lite:
        related_events, related_repos = [], []
        prior_context: list[dict] = []
        profile_view = None
    else:
        related_events, related_repos = _find_related_events_and_repos(db, ev, guest=guest)
        prior_context = find_prior_context(db, ev, lookback_days=30, limit=3)
        profile_view = build_event_profile_view(ev, profile, prior_context=prior_context)

    arc = None
    user_note: EventNoteOut | None = None
    linked_posts: list[LinkedPostSummary] = []
    if not guest:
        arc = db.scalar(
            select(GleanArchive).where(GleanArchive.target_type == "event", GleanArchive.target_key == ev.id)
        )
        note = db.get(EventNote, ev.id)
        if note is not None:
            user_note = EventNoteOut.model_validate(note)
        recent_posts = db.scalars(
            select(GeneratedPost)
            .order_by(GeneratedPost.updated_at.desc(), GeneratedPost.created_at.desc())
            .limit(40)
        ).all()
        matched_posts = [p for p in recent_posts if ev.id in (p.source_event_ids_json or [])][:12]
        linked_posts = [LinkedPostSummary.model_validate(p) for p in matched_posts]

    return EventDetailOut(
        **card.model_dump(),
        timeline=timeline,
        related_discussions=related_discourse,
        related_events=related_events,
        related_repos=related_repos,
        prior_context=prior_context,
        profile_view=profile_view,
        glean_archive=_serialize_archive(arc),
        user_note=user_note,
        linked_posts=linked_posts,
    )


@router.put("/{event_id}/note", response_model=EventNoteOut)
def upsert_event_note(event_id: str, payload: EventNoteIn, db: Session = Depends(get_db)):
    ev = db.scalar(select(Event).where(or_(Event.id == event_id, Event.slug == event_id)))
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")

    fact_indices = list(dict.fromkeys(i for i in payload.selected_fact_indices if i >= 0))[:20]
    quote_keys = list(dict.fromkeys(k.strip() for k in payload.selected_quote_keys if k.strip()))[:20]
    reflection = payload.my_reflection.strip()
    now = utc_now()

    note = db.get(EventNote, ev.id)
    if note is None:
        note = EventNote(
            event_id=ev.id,
            my_reflection=reflection,
            selected_fact_indices=fact_indices,
            selected_quote_keys=quote_keys,
            updated_at=now,
        )
        db.add(note)
    else:
        note.my_reflection = reflection
        note.selected_fact_indices = fact_indices
        note.selected_quote_keys = quote_keys
        note.updated_at = now
    db.commit()
    db.refresh(note)
    return EventNoteOut.model_validate(note)


@router.delete("/{event_id}/note")
def delete_event_note(event_id: str, db: Session = Depends(get_db)):
    ev = db.scalar(select(Event).where(or_(Event.id == event_id, Event.slug == event_id)))
    target_id = ev.id if ev is not None else event_id
    note = db.get(EventNote, target_id)
    if note is not None:
        db.delete(note)
        db.commit()
    return {"ok": True}


@router.post("/{event_id}/enrich-deep", response_model=EventDetailOut)
async def trigger_event_deep_enrichment(
    event_id: str,
    profile: str = Query(default="news", pattern="^(news|creator|research)$"),
    db: Session = Depends(get_db),
):
    """On-demand zero-key full-article, GitHub README & multi-stance community opinion deep enrichment."""
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="Event not found")
    await enrich_event_deep_brief(db, ev, fetch_remote=True)
    return get_event_detail(ev.id, db, guest=False, profile=profile)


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
async def trigger_event_ai_analysis(
    event_id: str,
    profile: str = Query(default="news", pattern="^(news|creator|research)$"),
    db: Session = Depends(get_db),
):
    try:
        await analyze_event_with_ai(db, event_id, profile=profile)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_event_detail(event_id, db, guest=False, profile=profile)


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
