"""30-day multi-signal historical context ('前情') retrieval across Events, tracks, discussions, and Express."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.database import ensure_utc, utc_now
from app.models import DailyBriefSnapshot, DailyEdition, Event, ExpressPost, RawItem
from app.pipeline.clustering import tokenize_text
from app.pipeline.deep_reader import clean_summary_text

# Broad mega-vendor names alone are too coarse to link unrelated products/papers without lexical/track overlap.
_BROAD_VENDORS = frozenset({
    "openai", "google", "microsoft", "meta", "alibaba", "nvidia",
    "anthropic", "apple", "amazon", "tencent", "bytedance", "baidu", "ai",
})
_BROAD_VENDOR_RE = re.compile(r"\b(?:" + "|".join(sorted(_BROAD_VENDORS)) + r")\b", re.I)


def _edition_date_index(db: Session, cutoff_date) -> dict[str, str]:
    """Map event_id -> edition/snapshot date within the lookback window using lean column projections."""
    mapping: dict[str, str] = {}
    editions = db.execute(
        select(DailyEdition.edition_date, DailyEdition.event_ids)
        .where(DailyEdition.edition_date >= cutoff_date)
        .order_by(DailyEdition.edition_date.desc())
        .limit(35)
    ).all()
    for ed_date, event_ids in editions:
        d_str = ed_date.isoformat()
        for eid in event_ids or []:
            if eid and str(eid) not in mapping:
                mapping[str(eid)] = d_str

    snapshots = db.execute(
        select(DailyBriefSnapshot.brief_date, DailyBriefSnapshot.event_ids_json)
        .where(DailyBriefSnapshot.brief_date >= cutoff_date.isoformat())
        .order_by(DailyBriefSnapshot.created_at.desc())
        .limit(90)
    ).all()
    for brief_date, event_ids in snapshots:
        for eid in event_ids or []:
            if eid and str(eid) not in mapping:
                mapping[str(eid)] = brief_date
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
    if not text:
        return ""
    return _BROAD_VENDOR_RE.sub(" ", text)


def _precompute_tokens(title: str, body: str) -> tuple[frozenset[str], frozenset[str], frozenset[str], frozenset[str]]:
    """Return (raw_title_toks, raw_body_toks, stripped_title_toks, stripped_body_toks) computed once per item."""
    t_raw = frozenset(tokenize_text(title))
    b_raw = t_raw | frozenset(tokenize_text(body[:240]))
    t_strip = frozenset(tokenize_text(_strip_broad_vendor_words(title)))
    b_strip = t_strip | frozenset(tokenize_text(_strip_broad_vendor_words(body[:240])))
    return t_raw, b_raw, t_strip, b_strip


def _token_similarity(
    t1: frozenset[str],
    b1: frozenset[str],
    t2: frozenset[str],
    b2: frozenset[str],
) -> float:
    """Fast pre-tokenized lexical similarity matching compute_event_similarity without entity inflation."""
    if not t1 or not t2:
        return 0.0
    title_inter = len(t1 & t2)
    title_union = len(t1) + len(t2) - title_inter
    title_jaccard = title_inter / title_union if title_union else 0.0
    title_overlap = title_inter / min(len(t1), len(t2))
    body_cosine = len(b1 & b2) / math.sqrt(max(len(b1) * len(b2), 1))
    score = 0.45 * title_jaccard + 0.25 * title_overlap + 0.20 * body_cosine
    return round(min(1.0, score), 4)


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
        .options(
            load_only(
                Event.id,
                Event.title,
                Event.title_zh,
                Event.summary,
                Event.summary_zh,
                Event.category,
                Event.entities_json,
                Event.importance_score,
                Event.first_seen_at,
                Event.last_activity_at,
            )
        )
        .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
        .limit(400)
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
            .options(
                load_only(
                    RawItem.id,
                    RawItem.title,
                    RawItem.title_zh,
                    RawItem.excerpt,
                    RawItem.excerpt_zh,
                    RawItem.category,
                    RawItem.entities_json,
                    RawItem.raw_metrics_json,
                    RawItem.canonical_url,
                    RawItem.discussion_url,
                    RawItem.published_at,
                )
            )
            .order_by(RawItem.published_at.desc())
            .limit(160)
        ).all()
        discourse_pool = sorted(
            raw_disc,
            key=lambda r: int((r.raw_metrics_json or {}).get("points") or 0)
            + int((r.raw_metrics_json or {}).get("num_comments") or 0) * 2,
            reverse=True,
        )[:80]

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
                .options(
                    load_only(
                        ExpressPost.id,
                        ExpressPost.event_id,
                        ExpressPost.author_handle,
                        ExpressPost.author_org,
                        ExpressPost.canonical_url,
                        ExpressPost.original_text,
                        ExpressPost.translated_text,
                        ExpressPost.express_category,
                        ExpressPost.entities_json,
                        ExpressPost.is_official,
                        ExpressPost.repost_accounts_count,
                        ExpressPost.importance_score,
                        ExpressPost.published_at,
                    )
                )
                .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
                .limit(120)
            ).all()
        )

    edition_dates = _edition_date_index(db, window_start.date())

    # Pre-compute tokens, timestamps, entity sets, tracks & inverted indexes ONCE (O(N+M) instead of O(N*M))
    cand_meta: list[dict[str, Any]] = []
    cand_by_entity: dict[str, list[int]] = defaultdict(list)
    cand_by_track: dict[str, list[int]] = defaultdict(list)
    cand_by_category: dict[str, list[int]] = defaultdict(list)

    for cand in pool:
        cand_ts = ensure_utc(cand.first_seen_at) or ensure_utc(cand.last_activity_at)
        if not cand_ts:
            continue
        ent_lowers = frozenset(str(x).lower() for x in (cand.entities_json or []) if x)
        tracks = _event_track_slugs(cand)
        toks = _precompute_tokens(_bilingual_title(cand), _bilingual_summary(cand))
        idx = len(cand_meta)
        cand_meta.append({
            "cand": cand,
            "ts": cand_ts,
            "ent_lowers": ent_lowers,
            "tracks": tracks,
            "toks": toks,
            "title": cand.title_zh or cand.title,
        })
        for ek in ent_lowers:
            cand_by_entity[ek].append(idx)
        for slug in tracks:
            cand_by_track[slug].append(idx)
        if cand.category:
            cand_by_category[cand.category].append(idx)

    disc_meta: list[dict[str, Any]] = []
    disc_by_entity: dict[str, list[int]] = defaultdict(list)
    for disc in discourse_pool:
        d_ts = ensure_utc(disc.published_at)
        if not d_ts:
            continue
        d_ents = frozenset(str(x).lower() for x in (disc.entities_json or []) if x)
        if not d_ents:
            continue
        d_bi_title = f"{disc.title} {disc.title_zh or ''}"
        d_bi_body = f"{disc.excerpt or ''} {disc.excerpt_zh or ''}"
        t_raw = frozenset(tokenize_text(d_bi_title))
        b_raw = t_raw | frozenset(tokenize_text(d_bi_body[:240]))
        idx = len(disc_meta)
        disc_meta.append({
            "disc": disc,
            "ts": d_ts,
            "ent_lowers": d_ents,
            "t_raw": t_raw,
            "b_raw": b_raw,
        })
        for ek in d_ents:
            disc_by_entity[ek].append(idx)

    from app.pipeline.topic_tracker import CURATED_TOPIC_TRACKS, matches_track_express

    exp_meta: list[dict[str, Any]] = []
    exp_by_entity: dict[str, list[int]] = defaultdict(list)
    for ep in express_pool:
        ep_ts = ensure_utc(ep.published_at)
        if not ep_ts:
            continue
        if not (ep.is_official or ep.repost_accounts_count >= 2 or float(ep.importance_score or 0) >= 72):
            continue
        ep_ents = frozenset(str(x).lower() for x in (ep.entities_json or []) if x)
        if not ep_ents:
            continue
        ep_text = f"{ep.original_text or ''} {ep.translated_text or ''}"
        t_raw = frozenset(tokenize_text(ep_text[:180]))
        b_raw = t_raw | frozenset(tokenize_text(ep_text[:240]))
        ep_track_slugs = {
            spec.slug: spec.title
            for spec in CURATED_TOPIC_TRACKS
            if matches_track_express(spec, ep)
        }
        idx = len(exp_meta)
        exp_meta.append({
            "ep": ep,
            "ts": ep_ts,
            "ent_lowers": ep_ents,
            "t_raw": t_raw,
            "b_raw": b_raw,
            "tracks": ep_track_slugs,
        })
        for ek in ep_ents:
            exp_by_entity[ek].append(idx)

    out: dict[str, list[dict[str, Any]]] = {}

    for ev in events:
        ev_ts = ensure_utc(ev.last_activity_at) or ref_now
        ev_cutoff = ev_ts - timedelta(days=lookback_days)
        ev_ents = [str(x) for x in (ev.entities_json or []) if x]
        ev_ent_map = {e.lower(): e for e in ev_ents}
        ev_tracks = _event_track_slugs(ev)
        ev_t_raw, ev_b_raw, ev_t_strip, ev_b_strip = _precompute_tokens(_bilingual_title(ev), _bilingual_summary(ev))

        scored: list[tuple[float, datetime, dict[str, Any]]] = []

        # 1. Historical news Events via inverted candidate set (only events sharing entity, track, or category)
        cand_indices: set[int] = set()
        for ek in ev_ent_map:
            cand_indices.update(cand_by_entity.get(ek, ()))
        for slug in ev_tracks:
            cand_indices.update(cand_by_track.get(slug, ()))
        if ev.category:
            cand_indices.update(cand_by_category.get(ev.category, ()))

        for idx in cand_indices:
            cm = cand_meta[idx]
            cand: Event = cm["cand"]
            if cand.id == ev.id:
                continue
            cand_ts: datetime = cm["ts"]
            if cand_ts < ev_cutoff or cand_ts >= ev_ts - timedelta(minutes=30):
                continue
            if cand.id in target_ids and (ev_ts - cand_ts) < timedelta(hours=12):
                continue

            cand_ent_lowers: frozenset[str] = cm["ent_lowers"]
            shared_keys = [k for k in ev_ent_map if k in cand_ent_lowers]
            shared_names = [ev_ent_map[k] for k in shared_keys]
            specific_shared = [k for k in shared_keys if k not in _BROAD_VENDORS]

            cand_tracks: dict[str, str] = cm["tracks"]
            shared_track_slugs = [slug for slug in ev_tracks if slug in cand_tracks]
            shared_track_title = ev_tracks[shared_track_slugs[0]] if shared_track_slugs else None

            c_t_raw, c_b_raw, c_t_strip, c_b_strip = cm["toks"]
            if specific_shared:
                lex_sim = _token_similarity(c_t_raw, c_b_raw, ev_t_raw, ev_b_raw)
                if lex_sim < 0.04 and not shared_track_slugs and cand.category != ev.category:
                    continue
            else:
                lex_sim = _token_similarity(c_t_strip, c_b_strip, ev_t_strip, ev_b_strip)
                if shared_names:
                    if lex_sim < 0.14:
                        continue
                elif lex_sim < 0.26:
                    continue

            recency_bonus = max(0.0, 1.0 - ((ev_ts - cand_ts).total_seconds() / (lookback_days * 86400.0))) * 0.10
            edition_bonus = 0.08 if cand.id in edition_dates else 0.0
            track_bonus = 0.08 if shared_track_slugs else 0.0
            entity_pts = 0.18 * len(specific_shared) + 0.07 * (len(shared_names) - len(specific_shared))
            score = lex_sim + entity_pts + track_bonus + recency_bonus + edition_bonus

            c_title = cm["title"]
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

        # 2. Historical community discussions via entity inverted index
        disc_indices: set[int] = set()
        for ek in ev_ent_map:
            disc_indices.update(disc_by_entity.get(ek, ()))

        for idx in disc_indices:
            dm = disc_meta[idx]
            d_ts: datetime = dm["ts"]
            if d_ts < ev_cutoff or d_ts >= ev_ts - timedelta(hours=2):
                continue
            shared_keys = [k for k in ev_ent_map if k in dm["ent_lowers"]]
            shared_names = [ev_ent_map[k] for k in shared_keys]
            if not shared_names:
                continue
            lex_sim = _token_similarity(dm["t_raw"], dm["b_raw"], ev_t_raw, ev_b_raw)
            specific_shared = [k for k in shared_keys if k not in _BROAD_VENDORS]
            if lex_sim < (0.10 if specific_shared else 0.18):
                continue
            disc: RawItem = dm["disc"]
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

        # 3. Historical high-signal Express posts via entity inverted index
        exp_indices: set[int] = set()
        for ek in ev_ent_map:
            exp_indices.update(exp_by_entity.get(ek, ()))

        for idx in exp_indices:
            em = exp_meta[idx]
            ep: ExpressPost = em["ep"]
            if ep.event_id and ep.event_id == ev.id:
                continue
            ep_ts: datetime = em["ts"]
            if ep_ts < ev_cutoff or ep_ts >= ev_ts - timedelta(hours=2):
                continue
            shared_keys = [k for k in ev_ent_map if k in em["ent_lowers"]]
            shared_names = [ev_ent_map[k] for k in shared_keys]
            if not shared_names:
                continue
            lex_sim = _token_similarity(em["t_raw"], em["b_raw"], ev_t_raw, ev_b_raw)
            specific_shared = [k for k in shared_keys if k not in _BROAD_VENDORS]
            matched_track_slug = next((slug for slug in ev_tracks if slug in em["tracks"]), None)
            matched_track_title = ev_tracks[matched_track_slug] if matched_track_slug else None
            if lex_sim < (0.10 if (specific_shared or matched_track_slug) else 0.18):
                continue
            snippet = (ep.translated_text or ep.original_text or "").splitlines()[0][:100]
            scored.append((
                lex_sim + 0.13 * len(specific_shared) + (0.06 if matched_track_slug else 0.0),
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
                    "track_slug": matched_track_slug,
                    "track_title": matched_track_title,
                    "relation_label": _relation_label(
                        shared_names, lex_sim, matched_track_title, "express"
                    ),
                    "edition_date": None,
                },
            ))

        scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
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
