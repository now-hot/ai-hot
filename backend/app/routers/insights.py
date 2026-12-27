from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import ensure_utc, get_db, utc_now
from app.models import Event, EventItem, ExpressPost, RawItem
from app.pipeline.deep_article import build_zero_key_deep_article, generate_ai_deep_article
from app.pipeline.digest import CATEGORY_LABELS, CREDIBILITY_LABELS
from app.pipeline.intraday_brief import (
    CST,
    _LOW_SIGNAL_NOISE_RE,
    _VERIFIED_CREDIBILITY,
    _event_repo_key,
    build_round_brief_payload,
    collapse_same_repo_releases,
    ensure_intraday_snapshots,
    event_has_substantive_summary,
    get_brief_selected_event_ids,
)
from app.pipeline.history_context import build_prior_context_map
from app.pipeline.profiles import build_event_profile_view, get_profile, list_profiles
from app.pipeline.weekly_brief import ensure_weekly_snapshot, list_available_weeks
from app.routers.admin_auth import guest_access

router = APIRouter(prefix="/api", tags=["insights-and-brief"])


def _enrich_brief_snapshot_profile(db: Session, payload: dict[str, Any], profile: str) -> dict[str, Any]:
    spec = get_profile(profile)
    out = dict(payload or {})
    out["profile"] = spec.to_public_dict()
    out["available_profiles"] = list_profiles()
    event_ids = [str(x) for x in (out.get("event_ids") or []) if x]
    if not event_ids:
        return out
    rows = db.scalars(
        select(Event)
        .where(Event.id.in_(event_ids))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    ).all()
    by_id = {ev.id: ev for ev in rows}
    prior_map = build_prior_context_map(db, rows, lookback_days=30, limit_per_event=2)

    def _patch_item(item: dict[str, Any]) -> dict[str, Any]:
        ev = by_id.get(str(item.get("event_id") or ""))
        if not ev:
            return item
        patched = dict(item)
        prior = prior_map.get(ev.id) or patched.get("prior_context") or []
        patched["prior_context"] = prior
        patched["profile_view"] = build_event_profile_view(ev, spec.id, prior_context=prior)
        return patched

    out["headlines"] = [_patch_item(it) for it in (out.get("headlines") or [])]
    out["storylines"] = [
        {**sl, "items": [_patch_item(it) for it in (sl.get("items") or [])]}
        for sl in (out.get("storylines") or [])
    ]
    out["quick_scan"] = [
        {**grp, "items": [_patch_item(it) for it in (grp.get("items") or [])]}
        for grp in (out.get("quick_scan") or [])
    ]
    return out


@router.get("/editions/intraday")
def get_intraday_brief(
    date_str: str = Query(default="", alias="date", max_length=16),
    round_slot: str = Query(default="live", pattern="^(live|latest|morning|afternoon|evening)$"),
    profile: str = Query(default="news", pattern="^(news|creator|research)$"),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """Return 3-layer (Headlines / Storylines / Quick Scan) multi-round AI Daily Brief with round diffing."""
    now = utc_now()
    now_cst = now.astimezone(CST)
    target_day = now_cst.date()
    if date_str.strip():
        try:
            target_day = date.fromisoformat(date_str.strip())
        except ValueError:
            raise HTTPException(status_code=422, detail="日期格式应为 YYYY-MM-DD") from None

    snapshots = ensure_intraday_snapshots(db, target_day=target_day, now=now)
    rounds_meta = [
        {
            "slot": s.round_slot,
            "label": s.round_label,
            "total_count": s.total_count,
            "added_count": s.added_count,
            "updated_at": ensure_utc(s.updated_at),
        }
        for s in snapshots
    ]

    prev_ids: set[str] = set()
    for s in snapshots:
        prev_ids.update(str(x) for x in (s.event_ids_json or []))

    if round_slot in ("morning", "afternoon", "evening"):
        chosen = next((s for s in snapshots if s.round_slot == round_slot), None)
        if chosen is not None:
            brief_payload = (
                _enrich_brief_snapshot_profile(db, chosen.payload_json, profile)
                if profile != "news" or "profile" not in (chosen.payload_json or {})
                else chosen.payload_json
            )
            return {
                "brief_date": target_day.isoformat(),
                "active_slot": chosen.round_slot,
                "rounds": rounds_meta,
                "brief": brief_payload,
            }

    if round_slot == "latest" and snapshots:
        latest_snap = snapshots[-1]
        brief_payload = (
            _enrich_brief_snapshot_profile(db, latest_snap.payload_json, profile)
            if profile != "news" or "profile" not in (latest_snap.payload_json or {})
            else latest_snap.payload_json
        )
        return {
            "brief_date": target_day.isoformat(),
            "active_slot": latest_snap.round_slot,
            "rounds": rounds_meta,
            "brief": brief_payload,
        }

    # Live rolling brief compared against the latest completed snapshot of the day
    baseline_ids: set[str] = set()
    if snapshots:
        baseline_ids = {str(x) for x in (snapshots[-1].event_ids_json or [])}

    live_payload = build_round_brief_payload(
        db,
        target_day=target_day,
        end_hour_cst=24,
        round_slot="live",
        round_label="实时更新版" if target_day == now_cst.date() else "全天汇总版",
        prev_event_ids=baseline_ids,
        now=now,
        profile=profile,
    )
    return {
        "brief_date": target_day.isoformat(),
        "active_slot": "live",
        "rounds": rounds_meta,
        "brief": live_payload,
    }


@router.get("/editions/weekly")
def get_weekly_brief(
    week: str = Query(default="current", max_length=16),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """Return thematic AI Weekly Brief reorganized by industry tracks, with historical week switching."""
    now = utc_now()
    weekly_payload = ensure_weekly_snapshot(db, week_key=week, now=now)
    available_weeks = list_available_weeks(db, limit=6, now=now)
    return {
        "active_week": weekly_payload["week_key"],
        "available_weeks": available_weeks,
        "weekly": weekly_payload,
    }


def _serialize_insight_card(
    db: Session,
    ev: Event,
    *,
    express_counts: dict[str, int],
    brief_event_ids: set[str],
) -> dict[str, Any]:
    article = ev.deep_article_json if isinstance(ev.deep_article_json, dict) else None
    if article is None:
        article = build_zero_key_deep_article(db, ev, linked_express=[], skip_discussions=True)

    return {
        "event_id": ev.id,
        "slug": ev.slug,
        "title": article.get("title") or ev.title_zh or ev.title,
        "subtitle": article.get("subtitle") or ev.summary_zh or ev.summary,
        "category": ev.category,
        "category_label": CATEGORY_LABELS.get(ev.category, "行业观察"),
        "credibility_status": ev.credibility_status,
        "credibility_label": CREDIBILITY_LABELS.get(ev.credibility_status, "待核实"),
        "importance_score": round(float(ev.importance_score or 0.0), 1),
        "heat_score": round(float(ev.heat_score or 0.0), 1),
        "source_count": int(ev.source_count or 1),
        "entities": list(ev.entities_json or [])[:6],
        "reading_minutes": int(article.get("reading_minutes") or 3),
        "word_count": int(article.get("word_count") or 0),
        "mode": article.get("mode") or "zero_key_article",
        "key_numbers": list(article.get("key_numbers") or [])[:5],
        "toc": list(article.get("toc") or [])[:5],
        "express_count": express_counts.get(ev.id, len(article.get("express_refs") or [])),
        "in_daily_brief": ev.id in brief_event_ids,
        "primary_url": ev.primary_url,
        "last_activity_at": ensure_utc(ev.last_activity_at),
    }


@router.get("/insights")
def list_deep_insights(
    category: str = Query(default="", max_length=64),
    q: str = Query(default="", max_length=160),
    days: int = Query(default=14, ge=1, le=90),
    limit: int = Query(default=24, ge=1, le=60),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """List high-signal events presented as structured long-form Deep Read articles (深度解读)."""
    now = utc_now()
    cutoff = now - timedelta(days=days)
    stmt = (
        select(Event)
        .where(Event.content_kind == "news", Event.last_activity_at >= cutoff, Event.last_activity_at <= now)
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
        .order_by(
            Event.deep_article_json.is_not(None).desc(),
            Event.importance_score.desc(),
            Event.heat_score.desc(),
            Event.last_activity_at.desc(),
        )
    )
    if category.strip():
        stmt = stmt.where(Event.category == category.strip())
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

    raw_events = db.scalars(stmt.limit(limit * 4)).all()
    # Strict quality gate: only events with real substantive body content (or AI-authored deep article) qualify
    filtered_events = [
        e
        for e in raw_events
        if not _LOW_SIGNAL_NOISE_RE.search(f"{e.title} {e.title_zh or ''}")
        and (e.deep_article_json is not None or event_has_substantive_summary(e))
    ]
    filtered_events.sort(
        key=lambda e: (
            e.deep_article_json is not None,
            bool((e.deep_brief_json or {}).get("full_text_fetched")),
            e.credibility_status in _VERIFIED_CREDIBILITY,
            not bool(_event_repo_key(e)),
            float(e.importance_score or 0.0),
            float(e.heat_score or 0.0),
        ),
        reverse=True,
    )
    events = collapse_same_repo_releases(filtered_events)[:limit]
    eids = [e.id for e in events]
    express_counts: dict[str, int] = {}
    if eids:
        rows = db.execute(
            select(ExpressPost.event_id, func.count(ExpressPost.id))
            .where(ExpressPost.event_id.in_(eids))
            .group_by(ExpressPost.event_id)
        ).all()
        express_counts = {str(eid): int(cnt) for eid, cnt in rows if eid}

    brief_event_ids = get_brief_selected_event_ids(db)

    return {
        "as_of": now,
        "total": len(events),
        "items": [
            _serialize_insight_card(db, ev, express_counts=express_counts, brief_event_ids=brief_event_ids)
            for ev in events
        ],
    }


@router.get("/insights/{event_id}")
def get_deep_insight_article(
    event_id: str,
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """Get a complete 5-section Deep Read long-form article with TOC, Express citations, sources & Markdown export."""
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="未找到对应的深度解读事件")

    linked_express = db.scalars(
        select(ExpressPost)
        .where(ExpressPost.event_id == ev.id)
        .order_by(ExpressPost.is_official.desc(), ExpressPost.importance_score.desc())
        .limit(8)
    ).all()

    article = ev.deep_article_json if isinstance(ev.deep_article_json, dict) else None
    if article is None:
        article = build_zero_key_deep_article(db, ev, linked_express=linked_express)
    else:
        # Keep express_refs fresh if new dispatches arrived after initial generation
        if linked_express and not article.get("express_refs"):
            fresh = build_zero_key_deep_article(db, ev, linked_express=linked_express)
            article = {**article, "express_refs": fresh["express_refs"]}

    brief_event_ids = get_brief_selected_event_ids(db)

    # Related deep insights sharing entities or category
    ev_ents = set(ev.entities_json or [])
    rel_candidates = db.scalars(
        select(Event)
        .where(Event.id != ev.id, Event.content_kind == "news")
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
        .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
        .limit(40)
    ).all()
    related: list[dict[str, Any]] = []
    for cand in rel_candidates:
        if (ev_ents & set(cand.entities_json or [])) or cand.category == ev.category:
            related.append(
                {
                    "event_id": cand.id,
                    "title": cand.title_zh or cand.title,
                    "category_label": CATEGORY_LABELS.get(cand.category, "行业观察"),
                    "credibility_label": CREDIBILITY_LABELS.get(cand.credibility_status, "待核实"),
                    "last_activity_at": ensure_utc(cand.last_activity_at),
                }
            )
            if len(related) >= 4:
                break

    return {
        "event_id": ev.id,
        "slug": ev.slug,
        "category": ev.category,
        "category_label": CATEGORY_LABELS.get(ev.category, "行业观察"),
        "credibility_status": ev.credibility_status,
        "credibility_label": CREDIBILITY_LABELS.get(ev.credibility_status, "待核实"),
        "importance_score": round(float(ev.importance_score or 0.0), 1),
        "heat_score": round(float(ev.heat_score or 0.0), 1),
        "source_count": int(ev.source_count or 1),
        "entities": list(ev.entities_json or []),
        "primary_url": ev.primary_url,
        "in_daily_brief": ev.id in brief_event_ids,
        "last_activity_at": ensure_utc(ev.last_activity_at),
        "article": article,
        "related_insights": related,
    }


@router.post("/insights/{event_id}/generate")
async def trigger_generate_deep_insight(event_id: str, db: Session = Depends(get_db)):
    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_id, Event.slug == event_id))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        raise HTTPException(status_code=404, detail="未找到对应的事件")
    try:
        await generate_ai_deep_article(db, ev)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_deep_insight_article(ev.id, db, guest=False)
