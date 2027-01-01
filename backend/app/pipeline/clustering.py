from __future__ import annotations

import math
import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, defer, selectinload

from app.database import ensure_utc, utc_now
from app.models import Event, EventItem, RawItem, Source
from app.pipeline.classifier import MAJOR_ENTITIES, VENDOR_ENTITIES
from app.pipeline.deep_reader import is_low_quality_summary

STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "of", "to", "in", "on", "with", "at", "by", "from",
    "is", "are", "was", "were", "be", "been", "as", "it", "its", "that", "this", "new", "now",
    "how", "why", "what", "when", "who", "will", "can", "into", "over", "about", "more", "than",
    "your", "our", "their", "has", "have", "had", "not", "but", "all", "out", "up", "via", "after",
    "using", "use", "used", "make", "making", "ai", "news", "blog", "post", "update", "release",
}

_EN_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-_][a-z0-9]+)*", re.I)
_CJK_SEQ_RE = re.compile(r"[\u4e00-\u9fff]+")
_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")

CREDIBILITY_WEIGHT = {
    "official_confirmed": 34.0,
    "code_verified": 26.0,
    "multi_source": 24.0,
    "community_buzz": 18.0,
    "unverified": 10.0,
}

CATEGORY_WEIGHT = {
    "model_release": 18.0,
    "ai_coding": 15.0,
    "agent": 14.0,
    "product": 12.0,
    "opensource": 11.0,
    "funding": 10.0,
    "research": 9.0,
    "policy": 9.0,
    "industry": 7.0,
}

ROLE_RANK = {
    "official": 5,
    "code": 4,
    "paper": 3,
    "media": 2,
    "community": 1,
}


def tokenize_text(text: str) -> set[str]:
    if not text:
        return set()
    lower = text.lower()
    tokens: set[str] = set()

    for tok in _EN_TOKEN_RE.findall(lower):
        if len(tok) < 2 or tok in STOPWORDS:
            continue
        # Light suffix normalization
        if len(tok) > 5 and tok.endswith("ing"):
            tok = tok[:-3]
        elif len(tok) > 4 and tok.endswith("ed"):
            tok = tok[:-2]
        elif len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        tokens.add(tok)

    # Chinese bigrams for zero-dependency CJK clustering
    for seq in _CJK_SEQ_RE.findall(text):
        if len(seq) == 1:
            tokens.add(seq)
        else:
            for i in range(len(seq) - 1):
                tokens.add(seq[i : i + 2])

    return tokens


def compute_event_similarity(
    item_title: str,
    item_excerpt: str,
    item_entities: list[str],
    event_title: str,
    event_summary: str,
    event_entities: list[str],
) -> float:
    item_vendors = set(item_entities) & VENDOR_ENTITIES
    event_vendors = set(event_entities) & VENDOR_ENTITIES
    # Prevent merging announcements belonging to completely different primary vendors
    if item_vendors and event_vendors and not (item_vendors & event_vendors):
        return 0.0

    t1 = tokenize_text(item_title)
    t2 = tokenize_text(event_title)
    if not t1 or not t2:
        return 0.0

    title_inter = len(t1 & t2)
    title_union = len(t1 | t2)
    title_jaccard = title_inter / title_union if title_union else 0.0
    title_overlap = title_inter / min(len(t1), len(t2))

    # Full text token overlap (title + short excerpt)
    b1 = t1 | tokenize_text(item_excerpt[:240])
    b2 = t2 | tokenize_text(event_summary[:240])
    body_cosine = len(b1 & b2) / math.sqrt(max(len(b1) * len(b2), 1))

    # Entity bonus when sharing specific model/product entities
    e1 = set(item_entities)
    e2 = set(event_entities)
    shared_entities = e1 & e2
    entity_bonus = min(0.18, 0.09 * len(shared_entities)) if shared_entities else 0.0

    # Weighted blend emphasizing title match + shared entity confirmation
    score = 0.45 * title_jaccard + 0.25 * title_overlap + 0.20 * body_cosine + entity_bonus
    return round(min(1.0, score), 4)


def make_event_slug(title: str) -> str:
    ascii_part = _SLUG_CLEAN_RE.sub("-", (title or "event").lower()).strip("-")[:64]
    if not ascii_part:
        ascii_part = "ai-event"
    return f"{ascii_part}-{uuid.uuid4().hex[:8]}"


def resolve_credibility(roles: set[str], distinct_sources: int) -> str:
    if "official" in roles:
        return "official_confirmed"
    if "code" in roles:
        return "code_verified"
    if distinct_sources >= 2:
        return "multi_source"
    if "community" in roles:
        return "community_buzz"
    return "unverified"


def compute_scores(
    credibility_status: str,
    category: str,
    entities: list[str],
    distinct_sources: int,
    item_count: int,
    max_priority: int,
    engagement_points: int,
    last_activity_at,
    *,
    now: datetime | None = None,
) -> tuple[float, float]:
    cred_pts = CREDIBILITY_WEIGHT.get(credibility_status, 10.0)
    cat_pts = CATEGORY_WEIGHT.get(category, 7.0)
    major_hits = len(set(entities) & MAJOR_ENTITIES)
    entity_pts = min(18.0, major_hits * 7.0)
    cross_source_pts = min(20.0, max(0, distinct_sources - 1) * 8.5 + max(0, item_count - 1) * 1.5)
    priority_pts = (max_priority / 100.0) * 10.0
    community_pts = min(12.0, math.log1p(max(0, engagement_points)) * 2.1)

    importance = min(100.0, round(cred_pts + cat_pts + entity_pts + cross_source_pts + priority_pts + community_pts, 1))

    ref_now = ensure_utc(now) or utc_now()
    ref_time = ensure_utc(last_activity_at) or ref_now
    age_hours = max(0.0, (ref_now - ref_time).total_seconds() / 3600.0)
    # Time decay: fresh bursts stay hot; fades smoothly over 72h
    freshness = math.exp(-age_hours / 30.0)
    velocity_boost = min(28.0, (distinct_sources - 1) * 11.0 + community_pts * 1.5)
    heat = min(100.0, round((importance * 0.72 + velocity_boost) * freshness, 1))

    return importance, heat


def effective_heat_score(ev: Event, now: datetime | None = None) -> float:
    """Compute live time-decayed heat_score at `now` without double-decaying persisted scores."""
    ref_now = ensure_utc(now) or utc_now()
    ref_time = ensure_utc(ev.last_activity_at) or ref_now
    age_hours = max(0.0, (ref_now - ref_time).total_seconds() / 3600.0)
    freshness = math.exp(-age_hours / 30.0)

    links = [lk for lk in (ev.item_links or []) if lk.raw_item is not None]
    if links:
        distinct_sources = max(1, len({lk.raw_item.source_id for lk in links}))
        engagement = sum(_extract_engagement(lk.raw_item.raw_metrics_json) for lk in links)
        community_pts = min(12.0, math.log1p(max(0, engagement)) * 2.1)
        velocity_boost = min(28.0, (distinct_sources - 1) * 11.0 + community_pts * 1.5)
        importance = float(ev.importance_score or 0.0)
        return min(100.0, round((importance * 0.72 + velocity_boost) * freshness, 1))

    base = float(ev.heat_score or 0.0)
    if base <= 0.0:
        return 0.0
    return min(100.0, round(base * freshness, 1))


def refresh_recent_event_heat_scores(
    db: Session,
    *,
    lookback_hours: int = 168,
    now: datetime | None = None,
) -> int:
    """Periodically decay persisted `events.heat_score` for recent source-backed events (idempotent)."""
    ref_now = ensure_utc(now) or utc_now()
    cutoff = ref_now - timedelta(hours=max(1, lookback_hours))
    rows = (
        db.scalars(
            select(Event)
            .where(Event.last_activity_at >= cutoff, Event.last_activity_at <= ref_now)
            .options(
                defer(Event.deep_article_json),
                defer(Event.deep_brief_json),
                defer(Event.ai_analysis_json),
                selectinload(Event.item_links).selectinload(EventItem.raw_item),
            )
            .order_by(Event.last_activity_at.desc())
            .limit(600)
        )
        .all()
    )
    updated = 0
    for ev in rows:
        if not any(lk.raw_item is not None for lk in (ev.item_links or [])):
            continue
        new_heat = effective_heat_score(ev, now=ref_now)
        if abs(float(ev.heat_score or 0.0) - new_heat) >= 0.2:
            ev.heat_score = new_heat
            updated += 1
    if updated:
        db.commit()
    return updated


def x_engagement(metrics: dict) -> int:
    # X impressions are reach, not votes. Compress their scale for mixed community feeds.
    return min(350, round(
        math.sqrt(metrics.get("points") or 0)
        + math.sqrt((metrics.get("impressions") or 0) / 100)
        + math.sqrt((metrics.get("impressions_per_hour") or 0) / 10)
        + 2 * math.sqrt(metrics.get("post_count") or 0)
    ))


def _extract_engagement(raw_metrics: dict | None) -> int:
    if not raw_metrics:
        return 0
    if raw_metrics.get("platform") == "X":
        return x_engagement(raw_metrics)
    total = 0
    for key in ("points", "num_comments", "upvotes", "likes"):
        val = raw_metrics.get(key)
        if isinstance(val, (int, float)):
            total += int(val)
    stars_today = raw_metrics.get("stars_today")
    if isinstance(stars_today, (int, float)) and stars_today > 0:
        # Dampen daily star spikes so GitHub Trending repos do not crowd out breaking lab launches
        total += int(math.sqrt(stars_today) * 1.1)
    downloads = raw_metrics.get("downloads")
    if isinstance(downloads, (int, float)) and downloads > 0:
        total += int(math.log10(downloads + 1) * 15)
    return total


def cluster_item_into_event(
    db: Session,
    item: RawItem,
    source: Source,
    similarity_threshold: float = 0.42,
    window_hours: int = 72,
) -> Event:
    """Attach a newly ingested RawItem into an existing active Event or create a new one."""
    cutoff = utc_now() - timedelta(hours=window_hours)
    candidates = (
        db.scalars(
            select(Event)
            .where(Event.last_activity_at >= cutoff)
            .options(selectinload(Event.item_links).selectinload(EventItem.raw_item))
            .order_by(Event.last_activity_at.desc())
            .limit(120)
        )
        .all()
    )

    best_event: Event | None = None
    best_sim = 0.0
    item_entities = list(item.entities_json or [])
    item_repo = (item.raw_metrics_json or {}).get("repo") if source.source_type in ("github_release", "github_trending") else None
    item_tag = (item.raw_metrics_json or {}).get("tag") if source.source_type == "github_release" else None

    for ev in candidates:
        if (source.config_json or {}).get("preserve_fragment") and any(
            link.raw_item.source_id == item.source_id for link in ev.item_links
        ):
            continue
        # Prevent merging distinct GitHub repositories or distinct release versions into a single event
        if source.source_type in ("github_release", "github_trending"):
            existing_repos = [
                (l.raw_item.raw_metrics_json or {})
                for l in ev.item_links
                if (l.raw_item.raw_metrics_json or {}).get("repo")
            ]
            if existing_repos and any(
                rel.get("repo") != item_repo or (item_tag and rel.get("tag") and rel.get("tag") != item_tag)
                for rel in existing_repos
            ):
                continue

        sim = compute_event_similarity(
            item_title=item.title,
            item_excerpt=item.excerpt or "",
            item_entities=item_entities,
            event_title=ev.title,
            event_summary=ev.summary or "",
            event_entities=list(ev.entities_json or []),
        )
        if sim > best_sim:
            best_sim = sim
            best_event = ev

    now = utc_now()
    item_pub = ensure_utc(item.published_at) or now

    if best_event is not None and best_sim >= similarity_threshold:
        event = best_event
        link = EventItem(
            event_id=event.id,
            raw_item_id=item.id,
            role=source.credibility_tier or "media",
            similarity_score=best_sim,
            added_at=now,
        )
        db.add(link)
        db.flush()
        recompute_event_aggregates(db, event)
    else:
        event = Event(
            slug=make_event_slug(item.title),
            title=item.title,
            title_zh=item.title if item.language == "zh" else None,
            summary="" if is_low_quality_summary(item.title, item.excerpt or "") else (item.excerpt or ""),
            summary_zh=(
                ("" if is_low_quality_summary(item.title, item.excerpt or "") else (item.excerpt or ""))
                if item.language == "zh"
                else None
            ),
            category=item.category,
            content_kind=item.content_kind or source.content_kind or "news",
            credibility_status=resolve_credibility({source.credibility_tier or "media"}, 1),
            source_count=1,
            item_count=1,
            entities_json=item_entities,
            tags_json=list(item.tags_json or []),
            primary_url=item.canonical_url,
            first_seen_at=min(now, item_pub),
            last_activity_at=item_pub,
        )
        db.add(event)
        db.flush()

        link = EventItem(
            event_id=event.id,
            raw_item_id=item.id,
            role=source.credibility_tier or "media",
            similarity_score=1.0,
            added_at=now,
        )
        db.add(link)
        db.flush()
        recompute_event_aggregates(db, event)

    item.processed_at = utc_now()
    return event


def recompute_event_aggregates(db: Session, event: Event) -> Event:
    links = (
        db.scalars(
            select(EventItem)
            .where(EventItem.event_id == event.id)
            .options(selectinload(EventItem.raw_item).selectinload(RawItem.source))
        )
        .all()
    )
    if not links:
        return event

    roles: set[str] = set()
    source_ids: set[str] = set()
    merged_entities: list[str] = []
    seen_entities: set[str] = set()
    max_priority = 50
    engagement = 0
    latest_ts = ensure_utc(event.last_activity_at) or utc_now()
    earliest_ts = ensure_utc(event.first_seen_at) or latest_ts

    # Select canonical anchor item: highest credibility role, then source priority, then earliest
    best_anchor: tuple[int, int, RawItem] | None = None

    for link in links:
        ri = link.raw_item
        src = ri.source
        role = link.role or (src.credibility_tier if src else "media")
        roles.add(role)
        source_ids.add(ri.source_id)
        if src:
            max_priority = max(max_priority, src.priority)
        engagement += _extract_engagement(ri.raw_metrics_json)

        pub = ensure_utc(ri.published_at) or utc_now()
        if pub > latest_ts:
            latest_ts = pub
        if pub < earliest_ts:
            earliest_ts = pub

        for ent in ri.entities_json or []:
            if ent not in seen_entities:
                seen_entities.add(ent)
                merged_entities.append(ent)

        rank_key = (ROLE_RANK.get(role, 1), src.priority if src else 50)
        if best_anchor is None or rank_key > (best_anchor[0], best_anchor[1]):
            best_anchor = (rank_key[0], rank_key[1], ri)

    if best_anchor is not None:
        anchor = best_anchor[2]
        event.title = anchor.title
        event.primary_url = anchor.canonical_url
        if anchor.language == "zh" and not event.title_zh:
            event.title_zh = anchor.title

    # Choose the richest non-junk summary across ALL linked sources (so metadata_only official
    # items automatically inherit substantive summaries from sibling DeepMind/media coverage)
    best_summary_item: RawItem | None = None
    best_summary_score = -1
    for link in links:
        ri = link.raw_item
        if not ri:
            continue
        ex = (ri.excerpt or "").strip()
        if is_low_quality_summary(event.title, ex):
            continue
        is_meta = bool((ri.raw_metrics_json or {}).get("metadata_only"))
        sc = len(ex) + (0 if is_meta else 200) + (80 if (ri.content_kind or "news") == "news" else 0)
        if sc > best_summary_score:
            best_summary_score = sc
            best_summary_item = ri

    if best_summary_item is not None:
        if is_low_quality_summary(event.title, event.summary or "") or len(best_summary_item.excerpt or "") > len(event.summary or "") + 20:
            event.summary = best_summary_item.excerpt
            if best_summary_item.excerpt_zh and not is_low_quality_summary(event.title_zh or event.title, best_summary_item.excerpt_zh):
                event.summary_zh = best_summary_item.excerpt_zh
            elif best_summary_item.language == "zh":
                event.summary_zh = best_summary_item.excerpt
            elif is_low_quality_summary(event.title_zh or event.title, event.summary_zh or ""):
                event.summary_zh = None
    elif is_low_quality_summary(event.title, event.summary or ""):
        event.summary = ""
        if is_low_quality_summary(event.title_zh or event.title, event.summary_zh or ""):
            event.summary_zh = None

    distinct_sources = len(source_ids)
    event.source_count = distinct_sources
    event.item_count = len(links)
    event.entities_json = merged_entities[:10]
    event.credibility_status = resolve_credibility(roles, distinct_sources)
    has_news_item = any((l.raw_item.content_kind or "news") == "news" for l in links if l.raw_item)
    event.content_kind = "news" if has_news_item else "discourse"
    event.first_seen_at = earliest_ts
    event.last_activity_at = latest_ts

    importance, heat = compute_scores(
        credibility_status=event.credibility_status,
        category=event.category,
        entities=event.entities_json,
        distinct_sources=distinct_sources,
        item_count=len(links),
        max_priority=max_priority,
        engagement_points=engagement,
        last_activity_at=latest_ts,
    )
    event.importance_score = importance
    event.heat_score = heat
    return event


def merge_events(db: Session, target_event_id: str, source_event_id: str) -> Event:
    """Manually merge source_event into target_event while preserving all raw source links."""
    if target_event_id == source_event_id:
        raise ValueError("不能将事件合并到自身")
    target = db.get(Event, target_event_id)
    source = db.get(Event, source_event_id)
    if target is None or source is None:
        raise ValueError("目标事件或源事件不存在")

    existing_raw_ids = set(
        db.scalars(select(EventItem.raw_item_id).where(EventItem.event_id == target.id)).all()
    )
    source_links = db.scalars(select(EventItem).where(EventItem.event_id == source.id)).all()

    for link in source_links:
        if link.raw_item_id in existing_raw_ids:
            db.delete(link)
        else:
            link.event_id = target.id
            existing_raw_ids.add(link.raw_item_id)

    db.flush()
    db.delete(source)
    db.flush()
    recompute_event_aggregates(db, target)
    db.commit()
    db.refresh(target)
    return target


def split_item_from_event(db: Session, event_id: str, raw_item_id: str) -> tuple[Event, Event]:
    """Manually split a wrongly clustered RawItem out into its own standalone Event."""
    event = db.get(Event, event_id)
    if event is None:
        raise ValueError("事件不存在")

    links = db.scalars(
        select(EventItem)
        .where(EventItem.event_id == event.id)
        .options(selectinload(EventItem.raw_item).selectinload(RawItem.source))
    ).all()
    if len(links) <= 1:
        raise ValueError("该事件仅包含 1 条来源记录，无法继续拆分")

    target_link = next((l for l in links if l.raw_item_id == raw_item_id), None)
    if target_link is None:
        raise ValueError("该原始条目不属于当前事件")

    ri = target_link.raw_item
    pub = ensure_utc(ri.published_at) or utc_now()
    new_event = Event(
        slug=make_event_slug(ri.title),
        title=ri.title,
        title_zh=ri.title if ri.language == "zh" else None,
        summary=ri.excerpt or ri.title,
        summary_zh=(ri.excerpt or ri.title) if ri.language == "zh" else None,
        category=ri.category,
        credibility_status=resolve_credibility({target_link.role}, 1),
        source_count=1,
        item_count=1,
        entities_json=list(ri.entities_json or []),
        tags_json=list(ri.tags_json or []),
        primary_url=ri.canonical_url,
        first_seen_at=pub,
        last_activity_at=pub,
    )
    db.add(new_event)
    db.flush()

    target_link.event_id = new_event.id
    target_link.similarity_score = 1.0
    db.flush()

    recompute_event_aggregates(db, event)
    recompute_event_aggregates(db, new_event)
    db.commit()
    db.refresh(event)
    db.refresh(new_event)
    return event, new_event


def find_related_discussions(db: Session, event: Event, limit: int = 6) -> list[RawItem]:
    """Recall relevant community opinion posts & developer discussions for a given news Event."""
    cutoff = utc_now() - timedelta(days=14)
    linked_ids = {l.raw_item_id for l in (event.item_links or [])}
    candidates = (
        db.scalars(
            select(RawItem)
            .where(RawItem.content_kind == "discourse", RawItem.published_at >= cutoff)
            .options(selectinload(RawItem.source))
            .order_by(RawItem.published_at.desc())
            .limit(120)
        )
        .all()
    )
    if not candidates:
        return []

    ev_entities = list(event.entities_json or [])
    ev_tokens = tokenize_text(f"{event.title} {event.summary[:240]}")
    scored: list[tuple[float, RawItem]] = []

    for cand in candidates:
        if cand.id in linked_ids:
            continue
        cand_entities = list(cand.entities_json or [])
        shared_ents = set(ev_entities) & set(cand_entities)
        sim = compute_event_similarity(
            item_title=cand.title,
            item_excerpt=cand.excerpt or "",
            item_entities=cand_entities,
            event_title=event.title,
            event_summary=event.summary or "",
            event_entities=ev_entities,
        )
        tok_overlap = len(ev_tokens & tokenize_text(f"{cand.title} {cand.excerpt[:200]}"))
        # Require either meaningful lexical similarity OR shared entity + topical overlap
        if sim >= 0.16 or (shared_ents and tok_overlap >= 2) or (shared_ents and cand.category == event.category):
            eng_boost = min(0.15, math.log1p(_extract_engagement(cand.raw_metrics_json)) * 0.025)
            scored.append((sim + (0.12 * len(shared_ents)) + eng_boost, cand))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _score, item in scored[:limit]]
