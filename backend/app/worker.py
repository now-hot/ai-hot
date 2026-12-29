from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys

from app.ai.analyzer import analyze_pending_events
from app.ai.provider import load_ai_config
from app.crawler.express_collector import run_express_collection_cycle
from app.crawler.manager import fetch_sources_batch, select_due_sources
from app.crawler.muse import run_muse
from app.database import SessionLocal, init_db
from app.scheduler import publish_daily_edition, start_scheduler, stop_scheduler
from app.seed_express_accounts import seed_monitored_accounts
from app.seed_sources import seed_initial_sources

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("aihot.worker")


async def run_once(force_all: bool = False, source_type: str | None = None) -> dict:
    db = SessionLocal()
    try:
        targets = select_due_sources(db, source_type=source_type, force_all=force_all)

        if not targets:
            logger.info("No due sources to fetch right now.")
            return {"sources_processed": 0, "fetched_items": 0, "new_items": 0, "events_created_or_updated": 0, "errors": []}

        logger.info("Worker fetching %d sources...", len(targets))
        res = await fetch_sources_batch(db, targets, max_concurrency=5)
        logger.info(
            "Worker cycle complete: sources=%d fetched=%d new=%d events=%d errors=%d",
            res["sources_processed"],
            res["fetched_items"],
            res["new_items"],
            res["events_created_or_updated"],
            len(res["errors"]),
        )
        ai_cfg = load_ai_config(db)
        if ai_cfg.is_ready and ai_cfg.auto_analyze_on_fetch and res["new_items"] > 0:
            ai_res = await analyze_pending_events(db, limit=ai_cfg.max_events_per_cycle, is_background=True)
            logger.info("Worker AI post-enrichment: %s", ai_res)
        return res
    finally:
        db.close()


async def run_daemon(run_immediately: bool = True, source_type: str | None = None) -> None:
    init_db()
    db = SessionLocal()
    try:
        added = seed_initial_sources(db)
        seed_monitored_accounts(db)
        if added:
            logger.info("Seeded %d initial free sources.", added)
    finally:
        db.close()

    if run_immediately:
        await run_once(source_type=source_type)

    start_scheduler(source_type=source_type)
    stop_event = asyncio.Event()

    def _signal_handler(*_args):
        logger.info("Shutdown signal received, stopping worker...")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _signal_handler)
        except (ValueError, OSError):
            pass

    logger.info("AI HOT standalone collector worker is running (single scheduler owner).")
    try:
        await stop_event.wait()
    finally:
        stop_scheduler()
        logger.info("AI HOT collector worker stopped cleanly.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI HOT standalone collector worker")
    parser.add_argument("--once", action="store_true", help="Run a single collection cycle and exit")
    parser.add_argument("--all", action="store_true", help="With --once, fetch all enabled sources regardless of interval")
    parser.add_argument("--skip-initial", action="store_true", help="In daemon mode, wait for first scheduler tick")
    parser.add_argument("--source-type", help="Only poll enabled sources of this type (e.g. x_rankings)")
    args = parser.parse_args(argv)

    init_db()
    if args.once and args.source_type == "muse":
        result = asyncio.run(run_muse())
        return int(bool(result["errors"]))
    db = SessionLocal()
    try:
        seed_initial_sources(db)
        seed_monitored_accounts(db)
    finally:
        db.close()

    if args.once:
        asyncio.run(run_once(force_all=args.all, source_type=args.source_type))
        if not args.source_type:
            asyncio.run(run_muse())
            with SessionLocal() as db:
                asyncio.run(run_express_collection_cycle(db, poll_remote=True, translate=True))
        publish_daily_edition()
    else:
        asyncio.run(run_daemon(run_immediately=not args.skip_initial, source_type=args.source_type))
    return 0


if __name__ == "__main__":
    sys.exit(main())
