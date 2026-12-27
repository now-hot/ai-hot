"""30-day multi-signal historical context ('前情') retrieval across Events, tracks, discussions, and Express."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import ensure_utc, utc_now
from app.models import DailyBriefSnapshot, DailyEdition, Event, ExpressPost, RawItem
from app.pipeline.clustering import compute_event_similarity
from app.pipeline.deep_reader import clean_summary_text

# Broad mega-vendor names alone are too coarse to link unrelated products/papers without lexical/track overlap.
_BROAD_VENDORS = frozenset({
    "openai", "google", "microsoft", "meta", "alibaba", "nvidia",
    "anthropic", "apple", "amazon", "tencent", "bytedance", "baidu", "ai",
})


def _edition_date_index(db: Session, cutoff_date) -> dict[str, str]:
    """Map event_id -> edition/snapshot date within the lookback window."""
    mapping: dict[str, str] = {}
    editions = db.scalars(
        select(DailyEdition)
        .where(DailyEdition.edition_date >= cutoff_date)
        .order_by(DailyEdition.edition_date.desc())
        .limit(35)
    ).all()
    for ed in editions:
        d_str = ed.edition_date.isoformat()
        for eid in ed.event_ids or []:
            if eid and str(eid) not in mapping:
                mapping[str(eid)] = d_str

    snapshots = db.scalars(
        select(DailyBriefSnapshot)
        .where(DailyBriefSnapshot.brief_date >= cutoff_date.isoformat())
        .order_by(DailyBriefSnapshot.created_at.desc())
        .limit(90)
    ).all()
    for sn in snapshots:
        for eid in sn.event_ids_json or []:
            if eid and str(eid) not in mapping:
                mapping[str(eid)] = sn.brief_date
    return mapping


def _event_track_slugs(ev: Event) -> dict[str, str]:
    from app.pipeline.topic_tracker import CURATED_TOPIC_TRACKS, matches_track_event

    matched: dict[str, str] = {}
    for spec in CURATED_TOPIC_TRACKS:
        if matches_track_event(spec, ev):
            matched[spec.slug] = spec.title
    return matched


def _bilingual_title(ev: Event) -> str:
    if ev.title_zh and ev.title_zh != ev.title:
        return f"{ev.title} {ev.title_zh}"
    return ev.title or ev.title_zh or ""


def _bilingual_summary(ev: Event) -> str:
    parts = [p for p in (ev.summary, ev.summary_zh) if p]
    return " ".join(parts)[:720]


def _strip_broad_vendor_words(text: str) -> str:
    import re
    if not text:
        return ""
    pattern = r"\b(?:" + "|".join(sorted(_BROAD_VENDORS)) + r")\b"
    return re.sub(pattern, " ", text, flags=re.I)


def _lexical_similarity(a_title: str, a_body: str, b_title: str, b_body: str, *, strip_vendors: bool = False) -> float:
    """Compute pure lexical/bilingual similarity without entity-bonus inflation."""
    if strip_vendors:
        a_title = _strip_broad_vendor_words(a_title)
        a_body = _strip_broad_vendor_words(a_body)
        b_title = _strip_broad_vendor_words(b_title)
        b_body = _strip_broad_vendor_words(b_body)
    return compute_event_similarity(
        item_title=a_title,
        item_excerpt=a_body,
        item_entities=[],
        event_title=b_title,
        event_summary=b_body,
        event_entities=[],
    )


def _relation_label(
    shared_entities: list[str],
    lex_sim: float,
    shared_track_title: str | None,
    kind: str,
) -> str:
    if kind == "discourse":
        return f"社区前序讨论（{' / '.join(shared_entities[:2])}）" if shared_entities else "同主题社区讨论"
    if kind == "express":
        return f"一手速递前情（{' / '.join(shared_entities[:2])}）" if shared_entities else "同主题一手动态"
    if lex_sim >= 0.36:
        return "同一事件脉络延续"
    if shared_track_title and shared_entities:
        return f"{shared_track_title} · {' / '.join(shared_entities[:2])}"
    if shared_entities:
        return f"关联主体（{' / '.join(shared_entities[:2])}）近期进展"
    if shared_track_title:
        return f"同赛道（{shared_track_title}）近期背景"
    return "同主题近期背景"


def build_prior_context_map(
    db: Session,
    events: Sequence[Event],
    *,
    lookback_days: int = 30,
    limit_per_event: int = 2,
    as_of: datetime | None = None,
    include_discourse: bool = True,
    include_express: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Batch-retrieve 30-day historical context across Events, topic tracks, discussions, and Express."""
    if not events or limit_per_event <= 0:
        return {}

    ref_now = ensure_utc(as_of) or utc_now()
    timestamps = [ensure_utc(ev.last_activity_at) or ref_now for ev in events]
    earliest_target = min(timestamps)
    latest_target = max(timestamps)
    window_start = earliest_target - timedelta(days=lookback_days)

    target_ids = {ev.id for ev in events}
    pool = db.scalars(
        select(Event)
        .where(
            Event.content_kind == "news",
            Event.first_seen_at >= window_start,
            Event.first_seen_at <= latest_target,
        )
        .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
        .limit(500)
    ).all()

    discourse_pool: list[RawItem] = []
    if include_discourse:
        raw_disc = db.scalars(
            select(RawItem)
            .where(
                RawItem.content_kind == "discourse",
                RawItem.published_at >= window_start,
                RawItem.published_at <= latest_target,
            )
            .options(selectinload(RawItem.source))
            .order_by(RawItem.published_at.desc())
            .limit(180)
        ).all()
        discourse_pool = sorted(
            raw_disc,
            key=lambda r: int((r.raw_metrics_json or {}).get("points") or 0)
            + int((r.raw_metrics_json or {}).get("num_comments") or 0) * 2,
            reverse=True,
        )[:90]

    express_pool: list[ExpressPost] = []
    if include_express:
        express_pool = list(
            db.scalars(
                select(ExpressPost)
                .where(
                    ExpressPost.is_ai_relevant.is_(True),
                    ExpressPost.published_at >= window_start,
                    ExpressPost.published_at <= latest_target,
                )
                .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
                .limit(120)
            ).all()
        )

    edition_dates = _edition_date_index(db, window_start.date())
    pool_tracks = {cand.id: _event_track_slugs(cand) for cand in pool}
    out: dict[str, list[dict[str, Any]]] = {}

    for ev in events:
        ev_ts = ensure_utc(ev.last_activity_at) or ref_now
        ev_cutoff = ev_ts - timedelta(days=lookback_days)
        ev_ents = [str(x) for x in (ev.entities_json or []) if x]
        ev_ent_map = {e.lower(): e for e in ev_ents}
        ev_tracks = _event_track_slugs(ev)
        ev_bi_title = _bilingual_title(ev)
        ev_bi_body = _bilingual_summary(ev)

        scored: list[tuple[float, datetime, dict[str, Any]]] = []

        # 1. Historical news Events (bilingual + track-aware + broad-vendor guard)
        for cand in pool:
            if cand.id == ev.id:
                continue
            cand_ts = ensure_utc(cand.first_seen_at) or ensure_utc(cand.last_activity_at)
            if not cand_ts or cand_ts < ev_cutoff or cand_ts >= ev_ts - timedelta(minutes=30):
                continue
            if cand.id in target_ids and (ev_ts - cand_ts) < timedelta(hours=12):
                continue

            cand_ents = [str(x) for x in (cand.entities_json or []) if x]
            shared_keys = [k for k in ev_ent_map if any(k == ce.lower() for ce in cand_ents)]
            shared_names = [ev_ent_map[k] for k in shared_keys]
            specific_shared = [k for k in shared_keys if k not in _BROAD_VENDORS]

            cand_tracks = pool_tracks.get(cand.id, {})
            shared_track_slugs = [slug for slug in ev_tracks if slug in cand_tracks]
            shared_track_title = ev_tracks[shared_track_slugs[0]] if shared_track_slugs else None

            if not shared_names and not shared_track_slugs and cand.category != ev.category:
                continue

            lex_sim = _lexical_similarity(
                _bilingual_title(cand),
                _bilingual_summary(cand),
                ev_bi_title,
                ev_bi_body,
                strip_vendors=not bool(specific_shared),
            )

            # Precision gates: prevent unrelated mega-vendor announcements from false-matching
            if specific_shared:
                if lex_sim < 0.04 and not shared_track_slugs and cand.category != ev.category:
                    continue
            elif shared_names:
                # Only broad vendor entities matched -> require genuine non-vendor lexical overlap
                if lex_sim < 0.14:
                    continue
            else:
                if lex_sim < 0.26:
                    continue

            recency_bonus = max(0.0, 1.0 - ((ev_ts - cand_ts).total_seconds() / (lookback_days * 86400.0))) * 0.10
            edition_bonus = 0.08 if cand.id in edition_dates else 0.0
            track_bonus = 0.08 if shared_track_slugs else 0.0
            entity_pts = 0.18 * len(specific_shared) + 0.07 * (len(shared_names) - len(specific_shared))
            score = lex_sim + entity_pts + track_bonus + recency_bonus + edition_bonus

            c_title = cand.title_zh or cand.title
            c_summary = clean_summary_text(c_title, cand.summary_zh or cand.summary or "")[:180]
            scored.append((
                score,
                cand_ts,
                {
                    "kind": "event",
                    "event_id": cand.id,
                    "url": f"/events/{cand.id}",
                    "date": cand_ts.strftime("%Y-%m-%d"),
                    "title": c_title,
                    "summary": c_summary,
                    "category": cand.category,
                    "shared_entities": shared_names[:4],
                    "track_slug": shared_track_slugs[0] if shared_track_slugs else None,
                    "track_title": shared_track_title,
                    "relation_label": _relation_label(shared_names, lex_sim, shared_track_title, "event"),
                    "edition_date": edition_dates.get(cand.id),
                },
            ))

        # 2. Historical community discussions (HN / Lobsters / Reddit / V2EX)
        for disc in discourse_pool:
            d_ts = ensure_utc(disc.published_at)
            if not d_ts or d_ts < ev_cutoff or d_ts >= ev_ts - timedelta(hours=2):
                continue
            d_ents = [str(x) for x in (disc.entities_json or []) if x]
            shared_keys = [k for k in ev_ent_map if any(k == de.lower() for de in d_ents)]
            shared_names = [ev_ent_map[k] for k in shared_keys]
            if not shared_names:
                continue
            d_bi_title = f"{disc.title} {disc.title_zh or ''}"
            d_bi_body = f"{disc.excerpt or ''} {disc.excerpt_zh or ''}"
            lex_sim = _lexical_similarity(d_bi_title, d_bi_body, ev_bi_title, ev_bi_body)
            specific_shared = [k for k in shared_keys if k not in _BROAD_VENDORS]
            if lex_sim < (0.10 if specific_shared else 0.18):
                continue
            d_title = disc.title_zh or disc.title
            scored.append((
                lex_sim + 0.14 * len(specific_shared) + 0.05,
                d_ts,
                {
                    "kind": "discourse",
                    "event_id": f"discourse:{disc.id}",
                    "url": disc.discussion_url or disc.canonical_url,
                    "date": d_ts.strftime("%Y-%m-%d"),
                    "title": d_title[:120],
                    "summary": clean_summary_text(d_title, disc.excerpt_zh or disc.excerpt or "")[:160],
                    "category": disc.category,
                    "shared_entities": shared_names[:4],
                    "track_slug": None,
                    "track_title": None,
                    "relation_label": _relation_label(shared_names, lex_sim, None, "discourse"),
                    "edition_date": None,
                },
            ))

        # 3. Historical high-signal Express posts (first-hand X / Bluesky context)
        from app.pipeline.topic_tracker import CURATED_TOPIC_TRACKS, matches_track_express

        for ep in express_pool:
            if ep.event_id and ep.event_id == ev.id:
                continue
            ep_ts = ensure_utc(ep.published_at)
            if not ep_ts or ep_ts < ev_cutoff or ep_ts >= ev_ts - timedelta(hours=2):
                continue
            if not (ep.is_official or ep.repost_accounts_count >= 2 or float(ep.importance_score or 0) >= 72):
                continue
            ep_ents = [str(x) for x in (ep.entities_json or []) if x]
            shared_keys = [k for k in ev_ent_map if any(k == ee.lower() for ee in ep_ents)]
            shared_names = [ev_ent_map[k] for k in shared_keys]
            if not shared_names:
                continue
            ep_text = f"{ep.original_text or ''} {ep.translated_text or ''}"
            lex_sim = _lexical_similarity(ep_text[:180], ep_text[:500], ev_bi_title, ev_bi_body)
            specific_shared = [k for k in shared_keys if k not in _BROAD_VENDORS]
            matched_ep_track = next(
                (spec for spec in CURATED_TOPIC_TRACKS if spec.slug in ev_tracks and matches_track_express(spec, ep)),
                None,
            )
            if lex_sim < (0.10 if (specific_shared or matched_ep_track) else 0.18):
                continue
            snippet = (ep.translated_text or ep.original_text or "").splitlines()[0][:100]
            scored.append((
                lex_sim + 0.13 * len(specific_shared) + (0.06 if matched_ep_track else 0.0),
                ep_ts,
                {
                    "kind": "express",
                    "event_id": ep.event_id or f"express:{ep.id}",
                    "url": f"/events/{ep.event_id}" if ep.event_id else ep.canonical_url,
                    "date": ep_ts.strftime("%Y-%m-%d"),
                    "title": f"@{ep.author_handle}: {snippet}",
                    "summary": (ep.translated_text or ep.original_text or "")[:160],
                    "category": ep.express_category,
                    "shared_entities": shared_names[:4],
                    "track_slug": matched_ep_track.slug if matched_ep_track else None,
                    "track_title": matched_ep_track.title if matched_ep_track else None,
                    "relation_label": _relation_label(
                        shared_names, lex_sim, matched_ep_track.title if matched_ep_track else None, "express"
                    ),
                    "edition_date": None,
                },
            ))

        scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
        # Keep top matches, ensuring at most 1 non-event item if multiple strong events exist
        chosen: list[tuple[float, datetime, dict[str, Any]]] = []
        seen_ids: set[str] = set()
        for row in scored:
            eid = row[2]["event_id"]
            if eid in seen_ids:
                continue
            seen_ids.add(eid)
            chosen.append(row)
            if len(chosen) >= limit_per_event:
                break

        # Present chronologically (oldest first)
        chosen.sort(key=lambda row: row[1])
        if chosen:
            out[ev.id] = [row[2] for row in chosen]

    return out


def find_prior_context(
    db: Session,
    event: Event,
    *,
    lookback_days: int = 30,
    limit: int = 3,
    as_of: datetime | None = None,
) -> list[dict[str, Any]]:
    """Retrieve up to `limit` 30-day historical context records for a single event."""
    return build_prior_context_map(
        db,
        [event],
        lookback_days=lookback_days,
        limit_per_event=limit,
        as_of=as_of,
    ).get(event.id, [])
