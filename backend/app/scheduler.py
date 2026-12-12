from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.ai.analyzer import analyze_pending_events
from app.ai.provider import load_ai_config
from app.crawler.manager import fetch_sources_batch, select_due_sources
from app.database import SessionLocal

logger = logging.getLogger("aihot.scheduler")
scheduler = AsyncIOScheduler(timezone="UTC")


async def _scheduled_poll_job(source_type: str | None = None) -> None:
    db = SessionLocal()
    try:
        due = select_due_sources(db, source_type=source_type)
        if not due:
            return
        logger.info("Polling %d due sources...", len(due))
        result = await fetch_sources_batch(db, due, max_concurrency=4)
        logger.info(
            "Poll finished: sources=%d fetched=%d new=%d events=%d errors=%d",
            result["sources_processed"],
            result["fetched_items"],
            result["new_items"],
            result["events_created_or_updated"],
            len(result["errors"]),
        )
        ai_cfg = load_ai_config(db)
        if ai_cfg.is_ready and ai_cfg.auto_analyze_on_fetch and result["new_items"] > 0:
            await analyze_pending_events(db, limit=ai_cfg.max_events_per_cycle)
    except Exception:
        logger.exception("Scheduled source poll failed")
    finally:
        db.close()


def start_scheduler(*, source_type: str | None = None) -> None:
    if scheduler.running:
        return
    scheduler.add_job(
        _scheduled_poll_job,
        kwargs={"source_type": source_type},
        trigger="interval",
        minutes=2,
        id="poll_due_sources",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info("APScheduler started (checking due sources every 2 minutes)")


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
