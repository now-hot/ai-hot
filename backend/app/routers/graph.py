from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, defer, load_only, selectinload

from app.database import ensure_utc, get_db, utc_now
from app.models import Event, EventItem, ExpressPost, RawItem
from app.pipeline.classifier import VENDOR_ENTITIES
from app.pipeline.topic_tracker import (
    _fast_article_event_ids,
    _fast_repo_event_ids,
    build_topic_dossier,
    list_curated_tracks_summary,
)
from app.routers.admin_auth import guest_access

router = APIRouter(prefix="/api", tags=["graph-repos-search"])

_MODEL_ENTITIES = {"GPT", "Claude", "Gemini", "Grok", "Qwen", "DeepSeek", "Mistral", "Llama"}
_CODING_ENTITIES = {"Claude Code", "Codex", "Cursor", "OpenHands", "OpenCode", "LangChain", "Dify", "MCP", "Meta Muse"}
_INFRA_ENTITIES = {"NVIDIA", "Ollama", "vLLM", "llama.cpp", "SGLang", "LiteLLM", "Unsloth", "Hugging Face"}

_TOPIC_GROUP_META: list[tuple[str, str]] = [
    ("lab", "大厂与实验室"),
    ("model", "模型与权重"),
    ("coding", "AI 编程与 Agent"),
    ("infra", "开源生态与基建"),
    ("topic", "前沿方向与议题"),
]


def _entity_group(name: str) -> str:
    if name in VENDOR_ENTITIES or name in {"DeepMind", "Microsoft", "Apple", "Tencent", "Baidu", "Perplexity"}:
        return "lab"
    if name in _MODEL_ENTITIES:
        return "model"
    if name in _CODING_ENTITIES:
        return "coding"
    if name in _INFRA_ENTITIES:
        return "infra"
    return "topic"


@router.get("/graph")
def get_knowledge_graph(
    hours: int = Query(default=168, ge=12, le=2160),
    limit_nodes: int = Query(default=26, ge=6, le=60),
    db: Session = Depends(get_db),
):
    """Build real-time Entity ↔ Entity co-occurrence knowledge graph with connected events, discourse, and repos."""
    cutoff = utc_now() - timedelta(hours=hours)
    events = (
        db.scalars(
            select(Event)
            .where(Event.last_activity_at >= cutoff)
            .options(
                load_only(
                    Event.id,
                    Event.title,
                    Event.title_zh,
                    Event.credibility_status,
                    Event.content_kind,
                    Event.heat_score,
                    Event.importance_score,
                    Event.entities_json,
                    Event.primary_url,
                    Event.last_activity_at,
                )
            )
            .order_by(Event.heat_score.desc(), Event.last_activity_at.desc())
            .limit(240)
        )
        .all()
    )
    if not events:
        events = (
            db.scalars(
                select(Event)
                .options(
                    load_only(
                        Event.id,
                        Event.title,
                        Event.title_zh,
                        Event.credibility_status,
                        Event.content_kind,
                        Event.heat_score,
                        Event.importance_score,
                        Event.entities_json,
                        Event.primary_url,
                        Event.last_activity_at,
                    )
                )
                .order_by(Event.last_activity_at.desc())
                .limit(120)
            )
            .all()
        )

    repo_ids = _fast_repo_event_ids(db, [ev.id for ev in events])
    entity_events: dict[str, list[Event]] = defaultdict(list)
    entity_discourse: Counter[str] = Counter()
    entity_repos: Counter[str] = Counter()
    edge_events: dict[tuple[str, str], list[Event]] = defaultdict(list)

    for ev in events:
        ents = [str(e) for e in (ev.entities_json or []) if e]
        has_repo = ev.id in repo_ids or "github.com/" in (ev.primary_url or "").lower()
        for ent in ents:
            entity_events[ent].append(ev)
            if ev.content_kind == "discourse":
                entity_discourse[ent] += 1
            if has_repo:
                entity_repos[ent] += 1
        # Co-occurrence edges between distinct entities appearing in the same event
        uniq = sorted(set(ents))
        for i in range(len(uniq)):
            for j in range(i + 1, len(uniq)):
                edge_events[(uniq[i], uniq[j])].append(ev)

    ranked_entities = sorted(
        entity_events.keys(),
        key=lambda e: (len(entity_events[e]), max((ev.heat_score for ev in entity_events[e]), default=0.0)),
        reverse=True,
    )[:limit_nodes]
    kept = set(ranked_entities)

    nodes = []
    for ent in ranked_entities:
        evs = entity_events[ent]
        top_ev = max(evs, key=lambda x: (x.heat_score, x.importance_score))
        nodes.append(
            {
                "id": ent,
                "name": ent,
                "group": _entity_group(ent),
                "event_count": len(evs),
                "discourse_count": entity_discourse.get(ent, 0),
                "repo_count": entity_repos.get(ent, 0),
                "max_heat": round(top_ev.heat_score, 1),
                "sample_events": [
                    {
                        "id": ev.id,
                        "title_zh": ev.title_zh or ev.title,
                        "credibility_status": ev.credibility_status,
                        "content_kind": ev.content_kind or "news",
                        "heat_score": ev.heat_score,
                        "last_activity_at": ev.last_activity_at.isoformat(),
                    }
                    for ev in sorted(evs, key=lambda x: x.heat_score, reverse=True)[:6]
                ],
            }
        )

    edges = []
    for (a, b), evs in edge_events.items():
        if a in kept and b in kept:
            edges.append(
                {
                    "source": a,
                    "target": b,
                    "weight": len(evs),
                    "shared_events": [
                        {"id": ev.id, "title_zh": ev.title_zh or ev.title}
                        for ev in sorted(evs, key=lambda x: x.heat_score, reverse=True)[:3]
                    ],
                }
            )
    edges.sort(key=lambda e: e["weight"], reverse=True)

    return {
        "summary": {
            "window_hours": hours,
            "total_nodes": len(nodes),
            "total_edges": len(edges),
            "events_scanned": len(events),
        },
        "nodes": nodes,
        "edges": edges[:70],
    }


@router.get("/topics")
def get_topics_directory(
    days: int = Query(default=30, ge=1, le=90),
    limit_per_group: int = Query(default=18, ge=4, le=40),
    db: Session = Depends(get_db),
):
    """Auto-computed Topic/Entity directory grouped by AI industry role within the last N days."""
    now = utc_now()
    cutoff = now - timedelta(days=days)
    events = list(
        db.scalars(
            select(Event)
            .where(Event.last_activity_at.between(cutoff, now))
            .options(
                load_only(
                    Event.id,
                    Event.title,
                    Event.title_zh,
                    Event.summary,
                    Event.summary_zh,
                    Event.category,
                    Event.content_kind,
                    Event.credibility_status,
                    Event.importance_score,
                    Event.heat_score,
                    Event.entities_json,
                    Event.primary_url,
                    Event.last_activity_at,
                )
            )
            .order_by(Event.last_activity_at.desc())
            .limit(900)
        )
        .all()
    )

    event_ids = [ev.id for ev in events]
    repo_event_ids = _fast_repo_event_ids(db, event_ids)
    article_event_ids = _fast_article_event_ids(db, event_ids)

    entity_events: dict[str, list[Event]] = defaultdict(list)
    entity_news: Counter[str] = Counter()
    entity_discourse: Counter[str] = Counter()
    entity_repos: Counter[str] = Counter()

    for ev in events:
        ev_ts = ensure_utc(ev.last_activity_at)
        if ev_ts is not None and (ev_ts < cutoff or ev_ts > now):
            continue
        ents = list(
            dict.fromkeys(
                str(e).strip()
                for e in (ev.entities_json or [])
                if e is not None and str(e).strip()
            )
        )
        if not ents:
            continue
        has_repo = ev.id in repo_event_ids or "github.com/" in (ev.primary_url or "").lower()
        is_discourse = (ev.content_kind or "news") == "discourse"
        for ent in ents:
            entity_events[ent].append(ev)
            if is_discourse:
                entity_discourse[ent] += 1
            else:
                entity_news[ent] += 1
            if has_repo:
                entity_repos[ent] += 1

    tracks, entity_express_counts, entity_insight_counts = list_curated_tracks_summary(
        db,
        days=days,
        now=now,
        preloaded_events=events,
        repo_event_ids=repo_event_ids,
        article_event_ids=article_event_ids,
    )

    grouped_items: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ent, evs in entity_events.items():
        grp = _entity_group(ent)
        max_heat = round(max((float(ev.heat_score or 0.0) for ev in evs), default=0.0), 1)
        latest_ev = max(
            evs,
            key=lambda x: (ensure_utc(x.last_activity_at) or cutoff, float(x.heat_score or 0.0)),
        )
        latest_dt = ensure_utc(latest_ev.last_activity_at) or latest_ev.last_activity_at
        grouped_items[grp].append(
            {
                "name": ent,
                "group": grp,
                "event_count": len(evs),
                "news_count": entity_news.get(ent, 0),
                "discourse_count": entity_discourse.get(ent, 0),
                "repo_count": entity_repos.get(ent, 0),
                "express_count": entity_express_counts.get(ent, 0),
                "insight_count": entity_insight_counts.get(ent, 0),
                "max_heat": max_heat,
                "latest_title": latest_ev.title_zh or latest_ev.title,
                "latest_event_id": latest_ev.id,
                "latest_at": latest_dt.isoformat(),
            }
        )

    groups: list[dict[str, Any]] = []
    for grp_key, grp_label in _TOPIC_GROUP_META:
        items = grouped_items.get(grp_key)
        if not items:
            continue
        items.sort(key=lambda item: (item["event_count"], item["max_heat"]), reverse=True)
        trimmed = items[:limit_per_group]
        groups.append(
            {
                "key": grp_key,
                "label": grp_label,
                "count": len(trimmed),
                "items": trimmed,
            }
        )

    return {
        "window_days": days,
        "total_topics": sum(len(g["items"]) for g in groups),
        "tracks": tracks,
        "groups": groups,
    }


@router.get("/topics/{topic_key}")
def get_topic_dossier(
    topic_key: str,
    days: int = Query(default=60, ge=7, le=365),
    limit: int = Query(default=60, ge=1, le=120),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """Longitudinal tracking dossier for a curated industry track slug or any AI entity name."""
    return build_topic_dossier(
        db,
        topic_key,
        days=days,
        limit=limit,
        guest=guest,
    )


@router.get("/repos")
def list_deep_github_repos(
    kind: str = Query(default="all", pattern="^(all|trending|release)$"),
    q: str = Query(default="", max_length=120),
    language: str = Query(default="", max_length=40),
    limit: int = Query(default=40, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Deep-mined GitHub AI repositories (Trending + Tracked Releases) with README breakdowns & linked discussions."""
    links = (
        db.scalars(
            select(EventItem)
            .options(
                selectinload(EventItem.raw_item).selectinload(RawItem.source),
                selectinload(EventItem.event).defer(Event.deep_article_json).defer(Event.ai_analysis_json),
            )
            .order_by(EventItem.added_at.desc())
            .limit(450)
        )
        .all()
    )

    # Also grab recent discourse items for repo <-> discussion cross-linking
    discourse_items = (
        db.scalars(
            select(RawItem)
            .where(RawItem.content_kind == "discourse")
            .options(
                load_only(
                    RawItem.id,
                    RawItem.source_id,
                    RawItem.title,
                    RawItem.title_zh,
                    RawItem.excerpt,
                    RawItem.canonical_url,
                    RawItem.discussion_url,
                    RawItem.raw_metrics_json,
                    RawItem.published_at,
                ),
                selectinload(RawItem.source),
            )
            .order_by(RawItem.published_at.desc())
            .limit(100)
        )
        .all()
    )

    repos_map: dict[str, dict[str, Any]] = {}
    for link in links:
        ri = link.raw_item
        ev = link.event
        if not ri or not ev:
            continue
        metrics = ri.raw_metrics_json or {}
        repo = str(metrics.get("repo") or "").strip()
        if not repo:
            continue
        is_trending = (ri.source and ri.source.source_type == "github_trending") or metrics.get("platform") == "GitHub Trending"
        repo_kind = "trending" if is_trending else "release"
        if kind != "all" and repo_kind != kind:
            continue

        deep_repo = ((ev.deep_brief_json or {}).get("repo_intel") or {}) if isinstance(ev.deep_brief_json, dict) else {}
        raw_intel = metrics.get("repo_intel") if isinstance(metrics.get("repo_intel"), dict) else {}
        intel = {**raw_intel, **deep_repo}

        existing = repos_map.get(repo)
        if existing is None:
            repo_short = repo.split("/")[-1].lower()
            matched_disc = []
            for d in discourse_items:
                hay = f"{d.title} {d.excerpt or ''}".lower()
                if repo.lower() in hay or (len(repo_short) >= 4 and repo_short in hay):
                    dm = d.raw_metrics_json or {}
                    matched_disc.append(
                        {
                            "id": d.id,
                            "title_zh": d.title_zh or d.title,
                            "source_name": d.source.name if d.source else "",
                            "url": d.discussion_url or d.canonical_url,
                            "points": dm.get("points"),
                            "num_comments": dm.get("num_comments"),
                        }
                    )
                    if len(matched_disc) >= 3:
                        break

            repos_map[repo] = {
                "repo": repo,
                "repo_url": intel.get("repo_url") or f"https://github.com/{repo}",
                "kind": repo_kind,
                "event_id": ev.id,
                "title_zh": ev.title_zh or ev.title,
                "latest_tag": metrics.get("tag") or "",
                "stars": int(intel.get("stars") or metrics.get("stars") or 0),
                "forks": int(intel.get("forks") or metrics.get("forks") or 0),
                "stars_today": int(intel.get("stars_today") or metrics.get("stars_today") or 0),
                "language": str(intel.get("language") or metrics.get("language") or ""),
                "topics": list(intel.get("topics") or []),
                "about_zh": str(intel.get("about_zh") or ev.summary_zh or ri.excerpt_zh or ri.excerpt or "")[:360],
                "readme_overview_zh": str(intel.get("readme_overview_zh") or ""),
                "feature_highlights_zh": list(intel.get("feature_highlights_zh") or []),
                "release_highlights_zh": list(intel.get("release_highlights_zh") or metrics.get("release_highlights") or []),
                "install_hint": str(intel.get("install_hint") or ""),
                "entities": list(ev.entities_json or []),
                "heat_score": ev.heat_score,
                "importance_score": ev.importance_score,
                "last_activity_at": ev.last_activity_at.isoformat(),
                "related_discussions": matched_disc,
            }
        else:
            # Merge richer stats/highlights from multiple releases/events of the same repo
            existing["stars"] = max(existing["stars"], int(intel.get("stars") or metrics.get("stars") or 0))
            existing["forks"] = max(existing["forks"], int(intel.get("forks") or metrics.get("forks") or 0))
            existing["stars_today"] = max(existing["stars_today"], int(intel.get("stars_today") or metrics.get("stars_today") or 0))
            if not existing["readme_overview_zh"] and intel.get("readme_overview_zh"):
                existing["readme_overview_zh"] = str(intel["readme_overview_zh"])
            if not existing["feature_highlights_zh"] and intel.get("feature_highlights_zh"):
                existing["feature_highlights_zh"] = list(intel["feature_highlights_zh"])
            if not existing["install_hint"] and intel.get("install_hint"):
                existing["install_hint"] = str(intel["install_hint"])

    results = list(repos_map.values())
    if q.strip():
        needle = q.strip().lower()
        results = [
            r
            for r in results
            if needle in r["repo"].lower()
            or needle in r["about_zh"].lower()
            or needle in r["readme_overview_zh"].lower()
            or any(needle in t.lower() for t in r["topics"])
        ]
    if language.strip():
        lang_l = language.strip().lower()
        results = [r for r in results if r["language"].lower() == lang_l]

    results.sort(key=lambda r: (r["stars_today"] > 0, r["stars_today"], r["stars"], r["heat_score"]), reverse=True)
    languages = sorted({r["language"] for r in repos_map.values() if r["language"]})

    return {
        "total": len(results),
        "languages": languages,
        "repos": results[:limit],
    }


@router.get("/search/command")
def command_palette_search(
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=10, ge=1, le=20),
    db: Session = Depends(get_db),
):
    """Unified instant search powering Cmd/Ctrl+K Command Palette across Events, Discourse, Repos & Entities."""
    needle = q.strip()
    if not needle:
        # Return top hot events & entities as default suggestions
        top_evs = db.scalars(
            select(Event)
            .options(load_only(Event.id, Event.title, Event.title_zh, Event.category, Event.credibility_status, Event.heat_score, Event.entities_json))
            .order_by(Event.heat_score.desc())
            .limit(6)
        ).all()
        ent_counts: Counter[str] = Counter()
        for ev in top_evs:
            for e in ev.entities_json or []:
                ent_counts[e] += 1
        return {
            "events": [
                {
                    "id": ev.id,
                    "title_zh": ev.title_zh or ev.title,
                    "category": ev.category,
                    "credibility_status": ev.credibility_status,
                    "heat_score": ev.heat_score,
                }
                for ev in top_evs
            ],
            "discourse": [],
            "express": [],
            "entities": [{"name": k, "count": v} for k, v in ent_counts.most_common(6)],
        }

    pat = f"%{needle}%"
    matched_events = (
        db.scalars(
            select(Event)
            .options(load_only(Event.id, Event.title, Event.title_zh, Event.category, Event.credibility_status, Event.heat_score))
            .where(
                or_(
                    Event.title.ilike(pat),
                    Event.title_zh.ilike(pat),
                    Event.summary.ilike(pat),
                    Event.summary_zh.ilike(pat),
                )
            )
            .order_by(Event.heat_score.desc(), Event.last_activity_at.desc())
            .limit(limit)
        )
        .all()
    )

    matched_discourse = (
        db.scalars(
            select(RawItem)
            .options(
                load_only(RawItem.id, RawItem.source_id, RawItem.title, RawItem.title_zh, RawItem.discussion_url, RawItem.canonical_url),
                selectinload(RawItem.source),
            )
            .where(
                RawItem.content_kind == "discourse",
                or_(
                    RawItem.title.ilike(pat),
                    RawItem.title_zh.ilike(pat),
                    RawItem.excerpt.ilike(pat),
                    RawItem.excerpt_zh.ilike(pat),
                ),
            )
            .order_by(RawItem.published_at.desc())
            .limit(6)
        )
        .all()
    )

    matched_express = (
        db.scalars(
            select(ExpressPost)
            .options(load_only(ExpressPost.id, ExpressPost.author_name, ExpressPost.author_handle, ExpressPost.original_text, ExpressPost.translated_text, ExpressPost.canonical_url))
            .where(
                ExpressPost.is_ai_relevant.is_(True),
                or_(
                    ExpressPost.author_handle.ilike(pat),
                    ExpressPost.author_name.ilike(pat),
                    ExpressPost.original_text.ilike(pat),
                    ExpressPost.translated_text.ilike(pat),
                ),
            )
            .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
            .limit(6)
        )
        .all()
    )

    ent_counts: Counter[str] = Counter()
    all_recent = db.scalars(
        select(Event.entities_json).order_by(Event.last_activity_at.desc()).limit(150)
    ).all()
    nl = needle.lower()
    for ent_list in all_recent:
        for e in ent_list or []:
            if nl in str(e).lower():
                ent_counts[str(e)] += 1

    return {
        "events": [
            {
                "id": ev.id,
                "title_zh": ev.title_zh or ev.title,
                "category": ev.category,
                "credibility_status": ev.credibility_status,
                "heat_score": ev.heat_score,
            }
            for ev in matched_events
        ],
        "discourse": [
            {
                "id": d.id,
                "title_zh": d.title_zh or d.title,
                "source_name": d.source.name if d.source else "",
                "url": d.discussion_url or d.canonical_url,
            }
            for d in matched_discourse
        ],
        "express": [
            {
                "id": ep.id,
                "author_name": ep.author_name,
                "author_handle": ep.author_handle,
                "text_zh": (ep.translated_text or ep.original_text or "")[:120],
                "url": ep.canonical_url,
            }
            for ep in matched_express
        ],
        "entities": [{"name": k, "count": v} for k, v in ent_counts.most_common(6)],
    }
