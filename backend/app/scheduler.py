from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.ai.analyzer import analyze_pending_events
from app.ai.provider import load_ai_config
from app.config import settings
from app.crawler.express_collector import run_express_collection_cycle
from app.crawler.manager import fetch_sources_batch, run_post_ingest_enrichment, select_due_sources
from app.crawler.muse import run_muse
from app.database import SessionLocal, utc_now
from app.pipeline.editions import ensure_daily_edition
from app.pipeline.intraday_brief import ensure_intraday_snapshots
from app.pipeline.weekly_brief import ensure_weekly_snapshot

logger = logging.getLogger("aihot.scheduler")
scheduler = AsyncIOScheduler(timezone="UTC")


async def _scheduled_poll_job(
    source_type: str | None = None,
    *,
    min_priority: int | None = None,
    max_priority: int | None = None,
    max_concurrency: int | None = None,
    lane: str = "fast",
) -> None:
    db = SessionLocal()
    try:
        due = select_due_sources(
            db,
            source_type=source_type,
            min_priority=min_priority,
            max_priority=max_priority,
        )
        if not due:
            return
        concurrency = max(1, int(max_concurrency or settings.crawler_fast_concurrency))
        logger.info("[%s lane] Polling %d due sources...", lane, len(due))
        result = await fetch_sources_batch(
            db,
            due,
            max_concurrency=concurrency,
            run_post_ingest=False,
        )
        logger.info(
            "[%s lane] Poll finished: sources=%d fetched=%d new=%d events=%d errors=%d",
            lane,
            result["sources_processed"],
            result["fetched_items"],
            result["new_items"],
            result["events_created_or_updated"],
            len(result["errors"]),
        )
    except Exception:
        logger.exception("[%s lane] Scheduled source poll failed", lane)
    finally:
        db.close()


async def _scheduled_enrich_job() -> None:
    db = SessionLocal()
    try:
        stats = await run_post_ingest_enrichment(db)
        if stats.get("events_translated") or stats.get("items_translated") or stats.get("enriched"):
            logger.info("Post-ingest enrichment finished: %s", stats)
        ai_cfg = load_ai_config(db)
        if ai_cfg.is_ready and ai_cfg.auto_analyze_on_fetch:
            await analyze_pending_events(db, limit=ai_cfg.max_events_per_cycle)
    except Exception:
        logger.exception("Scheduled post-ingest enrichment failed")
    finally:
        db.close()


def publish_daily_edition() -> None:
    with SessionLocal() as db:
        now = utc_now()
        ensure_daily_edition(db, now)
        ensure_intraday_snapshots(db, now=now)
        ensure_weekly_snapshot(db, now=now)


async def _scheduled_express_job() -> None:
    db = SessionLocal()
    try:
        stats = await run_express_collection_cycle(db, poll_remote=True, translate=True)
        if any(stats.values()):
            logger.info("AI Express cycle finished: %s", stats)
    except Exception:
        logger.exception("Scheduled AI Express collection failed")
    finally:
        db.close()


def start_scheduler(*, source_type: str | None = None) -> None:
    if scheduler.running:
        return
    # Fast lane: high-priority official & breaking sources (priority >= 90), every 1 minute
    scheduler.add_job(
        _scheduled_poll_job,
        kwargs={
            "source_type": source_type,
            "min_priority": 90,
            "max_concurrency": settings.crawler_fast_concurrency,
            "lane": "fast",
        },
        trigger="interval",
        minutes=1,
        id="poll_due_sources",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    # Normal lane: remaining sources (priority <= 89), every 4 minutes
    scheduler.add_job(
        _scheduled_poll_job,
        kwargs={
            "source_type": source_type,
            "max_priority": 89,
            "max_concurrency": settings.crawler_normal_concurrency,
            "lane": "normal",
        },
        trigger="interval",
        minutes=4,
        id="poll_normal_sources",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    # Asynchronous translation + deep full-text enrichment + optional auto AI analysis
    scheduler.add_job(
        _scheduled_enrich_job,
        trigger="interval",
        minutes=1,
        id="enrich_and_translate_job",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    # 00:00 UTC is 08:00 UTC+8. Retry missing issues after restarts and late collection.
    scheduler.add_job(
        publish_daily_edition,
        trigger="cron",
        minute="0,30",
        next_run_time=utc_now(),
        id="publish_daily_edition",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=1800,
    )
    if source_type in (None, "muse"):
        scheduler.add_job(
            run_muse, trigger="interval", hours=2, next_run_time=utc_now(),
            id="muse_discovery", replace_existing=True, max_instances=1, coalesce=True,
        )
    if source_type in (None, "express"):
        scheduler.add_job(
            _scheduled_express_job, trigger="interval", minutes=5,
            id="express_accounts_poll", replace_existing=True, max_instances=1, coalesce=True,
        )
    scheduler.start()
    logger.info(
        "APScheduler started (fast lane every 1m, normal lane every 4m, enrichment every 1m)"
    )


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
