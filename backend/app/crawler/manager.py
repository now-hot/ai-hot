from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.crawler.arxiv import fetch_arxiv_papers
from app.crawler.base import CrawlResult
from app.crawler.devto import fetch_devto_ai
from app.crawler.github import fetch_github_releases
from app.crawler.github_trending import fetch_github_trending_ai
from app.crawler.hackernews import fetch_hackernews_ai
from app.crawler.huggingface import fetch_huggingface_models, fetch_huggingface_papers
from app.crawler.cn_community import fetch_juejin, fetch_v2ex
from app.crawler.lobsters import fetch_lobsters_ai
from app.crawler.media import fetch_podcast, fetch_youtube_channel
from app.crawler.official import fetch_official_source
from app.crawler.openrouter import fetch_openrouter_models
from app.crawler.reddit import fetch_reddit
from app.crawler.rss import fetch_rss_source
from app.crawler.rsshub_bridge import _resolve_bridge_base_url, fetch_rsshub_bridge
from app.crawler.social import fetch_bluesky, fetch_mastodon
from app.crawler.webpage import fetch_webpage_newsroom
from app.crawler.x_rankings import BOARDS, fetch_x_rankings, x_subject
from app.database import ensure_utc, utc_now
from app.models import FetchRun, RawItem, Source
from app.pipeline.classifier import classify_category, extract_entities
from app.pipeline.clustering import cluster_item_into_event, recompute_event_aggregates
from app.pipeline.extractor import canonicalize_url, compute_content_hash, detect_language
from app.pipeline.insight_engine import enrich_top_recent_events
from app.pipeline.translator import translate_untranslated_records
from app.crawler.express_collector import get_express_write_lock, sync_raw_items_into_express
from app.pipeline.express_classifier import backlink_orphan_express_posts, translate_pending_express_posts

logger = logging.getLogger("aihot.crawler")


async def _dispatch_crawler(source: Source, known_urls: set[str]) -> CrawlResult:
    stype = source.source_type
    if stype == "rss":
        return await fetch_rss_source(source)
    if stype == "official":
        return await fetch_official_source(source)
    if stype == "github_release":
        return await fetch_github_releases(source)
    if stype == "huggingface_models":
        return await fetch_huggingface_models(source)
    if stype == "huggingface_papers":
        return await fetch_huggingface_papers(source)
    if stype == "arxiv":
        return await fetch_arxiv_papers(source)
    if stype == "hackernews":
        return await fetch_hackernews_ai(source)
    if stype == "lobsters":
        return await fetch_lobsters_ai(source)
    if stype == "devto":
        return await fetch_devto_ai(source)
    if stype == "github_trending":
        return await fetch_github_trending_ai(source)
    if stype == "webpage":
        return await fetch_webpage_newsroom(source, known_urls=known_urls)
    if stype == "reddit":
        return await fetch_reddit(source)
    if stype == "x_rankings":
        return await fetch_x_rankings(source)
    if stype == "bluesky":
        return await fetch_bluesky(source)
    if stype == "mastodon":
        return await fetch_mastodon(source)
    if stype == "v2ex":
        return await fetch_v2ex(source)
    if stype == "juejin":
        return await fetch_juejin(source)
    if stype == "youtube":
        return await fetch_youtube_channel(source)
    if stype == "podcast":
        return await fetch_podcast(source)
    if stype == "openrouter_models":
        return await fetch_openrouter_models(source)
    if stype == "rsshub_bridge":
        return await fetch_rsshub_bridge(source)
    return CrawlResult(status="error", error=f"Unsupported source_type: {stype}")


_COUNTERS = ("points", "num_comments", "post_count", "participants", "impressions", "impressions_per_hour")


def _community_metrics(
    source: Source, incoming: dict, previous: dict, observed_at: datetime,
) -> dict:
    """Keep one observation per board. Counters on different boards need not agree."""
    values = {k: v for k, v in incoming.items() if v is not None or k == "last_comment_at"}
    if previous.get("top_comments"):
        # A failed optional thread fetch must not erase the last usable discussion or its translations.
        translated = {(c.get("author"), c.get("text")): c["text_zh"] for c in previous["top_comments"]
                      if c.get("text_zh")}
        if values.get("top_comments"):
            values["top_comments"] = [
                {**comment, "text_zh": text} if (text := translated.get((comment.get("author"), comment.get("text"))))
                else comment for comment in values["top_comments"]
            ]
        else:
            values.pop("top_comments", None)

    stamp = observed_at.isoformat()
    if source.source_type == "x_rankings" and BOARDS.get(source.slug) == source.url:
        boards = dict(previous.get("boards") or {})
        prior = boards.get(source.slug) or {}
        board = {key: values[key] for key in _COUNTERS if key in values}
        # Both upward and downward revisions are possible. Never infer a gain on first sight.
        if "impressions" in board and prior.get("impressions") is not None:
            board["impressions_delta"] = board["impressions"] - prior["impressions"]
            board["compared_at"] = prior["observed_at"]
        boards[source.slug] = {**board, "observed_at": stamp}
        values["boards"] = boards

    return {**previous, **values, "observed_at": stamp}


def _ingest_crawl_result(db: Session, source: Source, result: CrawlResult, duration_ms: int) -> dict:
    now = utc_now()
    source.last_fetched_at = now

    run = FetchRun(
        source_id=source.id,
        started_at=now - timedelta(milliseconds=duration_ms),
        finished_at=now,
        status=result.status,
        fetched_count=len(result.entries),
        new_items_count=0,
        duration_ms=duration_ms,
        error_message=result.error,
    )

    if result.status == "error":
        source.last_error = result.error or "Unknown crawler error"
        source.consecutive_failures = (source.consecutive_failures or 0) + 1
        db.add(run)
        db.commit()
        return {
            "source_slug": source.slug,
            "status": "error",
            "fetched": 0,
            "new_items": 0,
            "events_touched": 0,
            "error": source.last_error,
        }

    source.last_success_at = now
    source.last_error = None
    source.consecutive_failures = 0
    if result.etag:
        source.etag = result.etag
    if result.last_modified:
        source.last_modified = result.last_modified

    if result.status == "not_modified":
        db.add(run)
        db.commit()
        return {
            "source_slug": source.slug,
            "status": "not_modified",
            "fetched": 0,
            "new_items": 0,
            "events_touched": 0,
            "error": None,
        }

    cfg = source.config_json or {}
    default_entities = cfg.get("default_entities") or []
    default_max_age = (
        settings.max_item_age_days_official
        if source.group_name == "official"
        else settings.max_item_age_days_default
    )
    max_age_days = int(cfg.get("max_age_days", default_max_age))
    freshness_cutoff = now - timedelta(days=max_age_days)

    new_items = 0
    touched_event_ids: set[str] = set()
    anchored = bool(cfg.get("preserve_fragment"))
    metadata_only = bool(cfg.get("metadata_only"))
    refresh_metrics = source.content_kind == "discourse" and (
        source.source_type in {"x_rankings", "hackernews", "bluesky", "mastodon"}
        or cfg.get("discourse_forum") is True
    )

    for entry in result.entries:
        canon_url = canonicalize_url(entry.url, preserve_fragment=anchored)
        if not canon_url or len(canon_url) > 1024:
            continue

        pub_ts = ensure_utc(entry.published_at) or now
        metrics = dict(entry.raw_metrics or {})
        # Day-only official changelogs/newsrooms report 00:00:00 UTC without clock time.
        # When first discovered on the same UTC date, anchor to first_seen_at (`now`) so same-day
        # releases are not born 15+ hours old and penalized in freshness ranking.
        if metrics.get("published_precision") in ("day", "inferred_day") and pub_ts.date() == now.date():
            metrics["published_date"] = pub_ts.date().isoformat()
            metrics["published_precision"] = "day_first_seen"
            pub_ts = now
        # Strict freshness cutoff (inspired by ai-daily-digest) so months/years-old archives never pollute live feed
        if pub_ts < freshness_cutoff:
            continue
        if refresh_metrics:
            # A renamed Discourse topic keeps its numeric id. Other URLs can refer
            # to multiple independent stories, so never merge on a URL alone.
            existing = db.scalar(select(RawItem).where(RawItem.canonical_url == canon_url))
            if existing is None and cfg.get("discourse_forum") and entry.external_id:
                existing = db.scalar(select(RawItem).where(
                    RawItem.source_id == source.id, RawItem.external_id == entry.external_id,
                ))
            if existing is not None:
                old = existing.raw_metrics_json or {}
                shared_x = (source.source_type == "x_rankings" and old.get("platform") == "X"
                            and existing.source.source_type == "x_rankings")
                if (existing.content_kind != "discourse" or not entry.external_id
                        or existing.external_id != entry.external_id
                        or (existing.source_id != source.id and not shared_x)):
                    continue
                snapshot = _community_metrics(source, metrics, old, now)
                existing.raw_metrics_json = snapshot
                if any(old.get(key) != snapshot.get(key) for key in _COUNTERS):
                    for link in existing.event_links:
                        recompute_event_aggregates(db, link.event)
                        touched_event_ids.add(link.event_id)
                continue
            metrics = _community_metrics(source, metrics, {}, now)
        elif db.scalar(select(RawItem.id).where(RawItem.canonical_url == canon_url)) is not None:
            continue

        if anchored and entry.external_id and db.scalar(select(RawItem.id).where(
            RawItem.source_id == source.id, RawItem.external_id == entry.external_id,
        )) is not None:
            continue

        chash = compute_content_hash(entry.title, canon_url)
        if not anchored:
            existing_hash = db.scalar(
                select(RawItem.id).where(RawItem.source_id == source.id, RawItem.content_hash == chash)
            )
            if existing_hash is not None:
                continue

        lang = entry.language or detect_language(f"{entry.title} {entry.excerpt}")
        subject = x_subject(entry.title) if source.source_type == "x_rankings" else entry.title
        entities = extract_entities(subject, entry.excerpt, default_entities=default_entities)
        category = classify_category(subject, entry.excerpt, default_category=source.default_category)

        clean_title = entry.title.strip()[:512]
        clean_excerpt = (entry.excerpt or "")[:600]
        raw_item = RawItem(
            source_id=source.id,
            external_id=entry.external_id,
            canonical_url=canon_url,
            title=clean_title,
            title_zh=clean_title if lang == "zh" else None,
            excerpt=clean_excerpt,
            excerpt_zh=clean_excerpt if lang == "zh" else None,
            author=entry.author[:160] if entry.author else None,
            language=lang,
            content_kind=source.content_kind or "news",
            discussion_url=entry.discussion_url[:1024] if entry.discussion_url else None,
            category=category,
            entities_json=entities,
            tags_json=entry.tags[:10],
            raw_metrics_json={
                **metrics,
                **({"metadata_only": True} if metadata_only else {}),
            },
            content_hash=chash,
            published_at=pub_ts,
            first_seen_at=now,
        )
        db.add(raw_item)
        db.flush()

        ev = cluster_item_into_event(db, raw_item, source)
        touched_event_ids.add(ev.id)
        new_items += 1

    source.total_items = (source.total_items or 0) + new_items
    run.new_items_count = new_items
    db.add(run)
    db.commit()

    return {
        "source_slug": source.slug,
        "status": "ok",
        "fetched": len(result.entries),
        "new_items": new_items,
        "events_touched": len(touched_event_ids),
        "event_ids": list(touched_event_ids),
        "error": None,
    }


async def fetch_single_source(db: Session, source: Source) -> dict:
    known_urls: set[str] = set()
    if source.source_type == "webpage":
        known_urls = set(
            db.scalars(select(RawItem.canonical_url).where(RawItem.source_id == source.id).limit(200)).all()
        )
    t0 = time.monotonic()
    result = await _dispatch_crawler(source, known_urls)
    duration_ms = int((time.monotonic() - t0) * 1000)
    return _ingest_crawl_result(db, source, result, duration_ms)


def _host_lock_key(src: Source) -> str:
    if src.source_type == "rsshub_bridge":
        bridge_kind = str((src.config_json or {}).get("bridge_kind") or "rsshub").strip().lower()
        base = settings.wewe_rss_base_url if bridge_kind == "wewe_rss" else settings.rsshub_base_url
        if base:
            return urlsplit(base).hostname or f"bridge:{bridge_kind}"
        return f"bridge:{bridge_kind}"
    return urlsplit(src.url).hostname or ""


async def run_post_ingest_enrichment(
    db: Session,
    *,
    event_limit: int = 120,
    discourse_limit: int = 80,
    enrich_limit: int = 16,
    include_express: bool = True,
) -> dict:
    """Run free translation and deep event enrichment independently of live source ingestion."""
    translation_stats = {"events_translated": 0, "items_translated": 0}
    if settings.enable_free_translation:
        translation_stats = await translate_untranslated_records(
            db,
            event_limit=event_limit,
            discourse_limit=discourse_limit,
        )
    enrich_stats = await enrich_top_recent_events(
        db,
        limit=enrich_limit,
        fetch_remote=True,
    )
    express_proj = {"new_posts": 0}
    express_linked = 0
    express_translated = 0
    if include_express:
        async with get_express_write_lock():
            express_proj = sync_raw_items_into_express(db, lookback_days=7, limit=250)
            express_linked = backlink_orphan_express_posts(db, lookback_hours=72, limit=120)
            if settings.enable_free_translation:
                express_translated = await translate_pending_express_posts(db, limit=60)
    return {
        **translation_stats,
        **enrich_stats,
        "express_projected": express_proj["new_posts"],
        "express_backlinked": express_linked,
        "express_translated": express_translated,
    }


async def fetch_sources_batch(
    db: Session,
    sources: list[Source],
    max_concurrency: int = 5,
    *,
    run_post_ingest: bool = True,
) -> dict:
    """Fetch from distinct hosts concurrently and persist each result as soon as it is ready."""
    if not sources:
        return {
            "sources_processed": 0,
            "fetched_items": 0,
            "new_items": 0,
            "events_created_or_updated": 0,
            "errors": [],
            "touched_event_ids": [],
        }

    if max_concurrency < 1:
        raise ValueError("max_concurrency must be at least 1")

    known_by_source: dict[str, set[str]] = {}
    # Network tasks use private snapshots so a commit or rollback cannot expire their inputs.
    snapshots: list[Source] = []
    by_id = {src.id: src for src in sources}
    for src in sources:
        snapshots.append(Source(**{key: deepcopy(getattr(src, key)) for key in Source.__table__.columns.keys()}))
        if src.source_type == "webpage":
            known_by_source[src.id] = set(
                db.scalars(select(RawItem.canonical_url).where(RawItem.source_id == src.id).limit(200)).all()
            )

    sem = asyncio.Semaphore(max_concurrency)
    host_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    batch_t0 = time.monotonic()

    async def _run_one(src: Source) -> tuple[Source, CrawlResult, int]:
        t0 = time.monotonic()
        try:
            async with host_locks[_host_lock_key(src)], sem:
                t0 = time.monotonic()
                res = await _dispatch_crawler(src, known_by_source.get(src.id, set()))
        except Exception as exc:
            res = CrawlResult(status="error", error=f"{type(exc).__name__}: {str(exc)[:220]}".strip(": "))
        return src, res, int((time.monotonic() - t0) * 1000)

    total_fetched = 0
    total_new = 0
    all_touched: set[str] = set()
    errors: list[dict[str, str]] = []

    tasks = [asyncio.create_task(_run_one(src)) for src in snapshots]
    try:
        for completed in asyncio.as_completed(tasks):
            snapshot, res, dur_ms = await completed
            try:
                outcome = _ingest_crawl_result(db, by_id[snapshot.id], res, dur_ms)
            except Exception as exc:
                db.rollback()
                err_msg = f"PersistError({type(exc).__name__}): {str(exc)[:180]}".strip(": ")
                logger.warning("source_persist_error source=%s duration_ms=%d error=%s", snapshot.slug, dur_ms, err_msg)
                errors.append({
                    "source": snapshot.name,
                    "slug": snapshot.slug,
                    "error": err_msg,
                })
                continue
            total_fetched += outcome["fetched"]
            total_new += outcome["new_items"]
            all_touched.update(outcome.get("event_ids", []))
            if outcome["error"]:
                logger.warning(
                    "source_crawl_error source=%s duration_ms=%d error=%s",
                    snapshot.slug,
                    dur_ms,
                    outcome["error"][:240],
                )
                errors.append({"source": snapshot.name, "slug": snapshot.slug, "error": outcome["error"]})
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    if run_post_ingest and total_new > 0 and settings.enable_free_translation:
        await run_post_ingest_enrichment(db, event_limit=150, discourse_limit=100, enrich_limit=18)

    batch_ms = int((time.monotonic() - batch_t0) * 1000)
    logger.info(
        "crawler_batch_done sources=%d fetched=%d new=%d events=%d failed=%d duration_ms=%d",
        len(sources),
        total_fetched,
        total_new,
        len(all_touched),
        len(errors),
        batch_ms,
    )
    return {
        "sources_processed": len(sources),
        "fetched_items": total_fetched,
        "new_items": total_new,
        "events_created_or_updated": len(all_touched),
        "errors": errors,
        "touched_event_ids": list(all_touched),
        "duration_ms": batch_ms,
    }


def select_due_sources(
    db: Session,
    *,
    source_type: str | None = None,
    force_all: bool = False,
    min_priority: int | None = None,
    max_priority: int | None = None,
) -> list[Source]:
    now = utc_now()
    stmt = select(Source).where(Source.enabled.is_(True))
    if source_type:
        stmt = stmt.where(Source.source_type == source_type)
    if min_priority is not None:
        stmt = stmt.where(Source.priority >= min_priority)
    if max_priority is not None:
        stmt = stmt.where(Source.priority <= max_priority)
    enabled_sources = db.scalars(stmt.order_by(Source.priority.desc())).all()
    due: list[Source] = []
    for src in enabled_sources:
        if src.source_type == "rsshub_bridge" and not force_all:
            bridge_kind = str((src.config_json or {}).get("bridge_kind") or "rsshub").strip().lower()
            if not _resolve_bridge_base_url(bridge_kind):
                continue
        last = ensure_utc(src.last_fetched_at)
        if force_all or last is None:
            due.append(src)
            continue
        if now - last >= timedelta(minutes=effective_poll_interval_minutes(src)):
            due.append(src)
    return due


def effective_poll_interval_minutes(src: Source) -> int:
    """Base interval, doubled per consecutive failure (capped) so broken sources don't hammer upstreams."""
    base = max(2, src.poll_interval_minutes or 20)
    failures = min(src.consecutive_failures or 0, 8)
    if src.source_type == "x_rankings" and failures >= 3 and any(
        reason in (src.last_error or "") for reason in ("access restricted", "HTTP 403", "HTTP 429")
    ):
        return max(base, 24 * 60)
    if failures <= 0:
        return base
    return max(base, min(base * (2**failures), settings.crawler_failure_backoff_max_minutes))
