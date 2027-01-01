from __future__ import annotations

import asyncio
import logging
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.orm import Session

from app.ai.analyzer import analyze_pending_events
from app.ai.provider import load_ai_config
from app.config import settings
from app.crawler.express_collector import get_fxtwitter_health, run_express_collection_cycle
from app.crawler.manager import fetch_sources_batch, run_post_ingest_enrichment, select_due_sources
from app.crawler.muse import run_muse
from app.database import SessionLocal, utc_now
from app.integrations.notifier import (
    notify_breaking_express_posts,
    notify_connector_alert,
    notify_connector_recovery,
    notify_daily_edition_payload,
)
from app.models import SystemSetting
from app.pipeline.clustering import refresh_recent_event_heat_scores
from app.pipeline.editions import ensure_daily_edition
from app.pipeline.intraday_brief import ensure_intraday_snapshots
from app.pipeline.weekly_brief import ensure_weekly_snapshot

logger = logging.getLogger("aihot.scheduler")
# APScheduler's default misfire_grace_time is 1s. Jobs that share a tick (fast lane, enrich,
# express) are routinely a couple of seconds late, and every late run was silently skipped.
scheduler = AsyncIOScheduler(
    timezone="UTC",
    job_defaults={"misfire_grace_time": 90, "coalesce": True, "max_instances": 1},
)

_CORE_SOURCES_HEALTH_KEY = "connector_health:core_sources"
_WEBHOOK_DAILY_STATE_KEY = "webhook_daily_state"


def get_core_sources_health(db: Session | None = None) -> dict[str, Any]:
    """Return persisted fast-lane core source outage streak & health summary."""
    base: dict[str, Any] = {
        "status": "idle",
        "consecutive_outage_cycles": 0,
        "last_cycle_at": None,
        "last_processed": 0,
        "last_failed": 0,
        "last_duration_ms": 0,
    }
    if db is None:
        return base
    try:
        row = db.get(SystemSetting, _CORE_SOURCES_HEALTH_KEY)
        if row and isinstance(row.value_json, dict):
            data = dict(row.value_json)
            streak = int(data.get("consecutive_outage_cycles") or 0)
            base.update(data)
            base["status"] = "degraded" if streak >= 3 else ("healthy" if data.get("last_cycle_at") else "idle")
    except Exception:
        pass
    return base


def _update_core_sources_streak(
    db: Session,
    *,
    degraded: bool,
    processed: int,
    failed: int,
    duration_ms: int,
    sample_errors: list[str],
) -> tuple[int, int]:
    row = db.get(SystemSetting, _CORE_SOURCES_HEALTH_KEY)
    prev = dict(row.value_json) if (row and isinstance(row.value_json, dict)) else {}
    prev_streak = int(prev.get("consecutive_outage_cycles") or 0)
    next_streak = prev_streak + 1 if degraded else 0
    payload = {
        "consecutive_outage_cycles": next_streak,
        "last_cycle_at": utc_now().isoformat(),
        "last_processed": processed,
        "last_failed": failed,
        "last_duration_ms": duration_ms,
        "sample_errors": sample_errors[:5],
    }
    if row is None:
        db.add(SystemSetting(key=_CORE_SOURCES_HEALTH_KEY, value_json=payload))
    else:
        row.value_json = payload
    db.commit()
    return prev_streak, next_streak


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
        result = await asyncio.wait_for(
            fetch_sources_batch(
                db,
                due,
                max_concurrency=concurrency,
                run_post_ingest=False,
            ),
            timeout=180.0,
        )
        processed = int(result["sources_processed"])
        failed = len(result["errors"])
        dur_ms = int(result.get("duration_ms") or 0)
        logger.info(
            "poll_cycle_done lane=%s sources=%d fetched=%d new=%d events=%d failed=%d duration_ms=%d",
            lane,
            processed,
            result["fetched_items"],
            result["new_items"],
            result["events_created_or_updated"],
            failed,
            dur_ms,
        )

        # Monitor core fast-lane sources: alert when all (or >=80% of >=5) fail 3 consecutive cycles
        if lane == "fast" and processed >= 3:
            is_outage = (failed == processed) or (processed >= 5 and (failed / processed) >= 0.8)
            sample_errs = [f"{e.get('slug')}: {str(e.get('error') or '')[:80]}" for e in result["errors"][:5]]
            prev_streak, next_streak = _update_core_sources_streak(
                db,
                degraded=is_outage,
                processed=processed,
                failed=failed,
                duration_ms=dur_ms,
                sample_errors=sample_errs,
            )
            if next_streak == 3 or (next_streak > 3 and (next_streak - 3) % 10 == 0):
                await notify_connector_alert(
                    "core_sources_fast_lane",
                    f"核心高速车道信源连续 {next_streak} 轮大面积失败（{failed}/{processed}），请检查网络或代理状态。",
                    details={
                        "processed": processed,
                        "failed": failed,
                        "duration_ms": dur_ms,
                        "samples": "; ".join(sample_errs[:3]),
                    },
                )
            elif prev_streak >= 3 and next_streak == 0:
                await notify_connector_recovery(
                    "core_sources_fast_lane",
                    f"核心高速车道信源已恢复正常（本轮 {processed - failed}/{processed} 成功）。",
                    details={"duration_ms": dur_ms},
                )
    except Exception as exc:
        logger.exception("[%s lane] Scheduled source poll failed", lane)
        if lane == "fast":
            try:
                prev_streak, next_streak = _update_core_sources_streak(
                    db,
                    degraded=True,
                    processed=0,
                    failed=1,
                    duration_ms=0,
                    sample_errors=[f"{type(exc).__name__}: {str(exc)[:100]}"],
                )
                if next_streak == 3:
                    await notify_connector_alert(
                        "core_sources_fast_lane",
                        f"核心高速车道调度连续 {next_streak} 轮发生未捕获异常：{type(exc).__name__}",
                    )
            except Exception:
                logger.exception("Failed to record core source exception streak")
    finally:
        db.close()


async def _scheduled_enrich_job() -> None:
    db = SessionLocal()
    try:
        # Express projection/backlink/translation is owned exclusively by _scheduled_express_job (every 2m)
        # so the 1m enrichment lane never contends on express_posts row locks.
        stats = await asyncio.wait_for(
            run_post_ingest_enrichment(db, include_express=False),
            timeout=180.0,
        )
        if (
            stats.get("events_translated")
            or stats.get("items_translated")
            or stats.get("enriched")
            or stats.get("express_backlinked")
        ):
            logger.info("enrich_cycle_done stats=%s", stats)
        ai_cfg = load_ai_config(db)
        if ai_cfg.is_ready and ai_cfg.auto_analyze_on_fetch:
            await asyncio.wait_for(
                analyze_pending_events(db, limit=ai_cfg.max_events_per_cycle, is_background=True),
                timeout=120.0,
            )
    except asyncio.TimeoutError:
        db.rollback()
        logger.warning("Scheduled post-ingest enrichment timed out and was cleanly aborted")
    except Exception:
        db.rollback()
        logger.exception("Scheduled post-ingest enrichment failed")
    finally:
        db.close()


def _ensure_editions_sync() -> tuple[str, str] | None:
    """Ensure daily, intraday, and weekly editions exist; return (date_iso, markdown) if webhook notification is still pending."""
    with SessionLocal() as db:
        now = utc_now()
        edition = ensure_daily_edition(db, now)
        ensure_intraday_snapshots(db, now=now)
        ensure_weekly_snapshot(db, now=now)
        if edition is None:
            return None
        ed_date = edition.edition_date.isoformat()
        state_row = db.get(SystemSetting, _WEBHOOK_DAILY_STATE_KEY)
        last_notified = (
            str(state_row.value_json.get("last_notified_date") or "")
            if (state_row and isinstance(state_row.value_json, dict))
            else ""
        )
        if last_notified == ed_date:
            return None
        return ed_date, edition.markdown or ""


def _mark_daily_edition_notified(edition_date_iso: str) -> None:
    with SessionLocal() as db:
        row = db.get(SystemSetting, _WEBHOOK_DAILY_STATE_KEY)
        payload = {"last_notified_date": edition_date_iso, "notified_at": utc_now().isoformat()}
        if row is None:
            db.add(SystemSetting(key=_WEBHOOK_DAILY_STATE_KEY, value_json=payload))
        else:
            row.value_json = payload
        db.commit()


async def _scheduled_publish_daily_edition() -> None:
    """Async APScheduler job: run DB edition snapshot in worker thread, then dispatch webhook on event loop."""
    pending = await asyncio.to_thread(_ensure_editions_sync)
    if pending is None:
        return
    ed_date, markdown = pending
    res = await notify_daily_edition_payload(ed_date, markdown)
    # Mark notified once delivered (or if no channels are configured / push disabled)
    if res.get("skipped") or res.get("sent"):
        await asyncio.to_thread(_mark_daily_edition_notified, ed_date)


def publish_daily_edition() -> None:
    """Synchronous entry point for CLI (--once) and direct calls."""
    pending = _ensure_editions_sync()
    if pending is None:
        return
    ed_date, markdown = pending
    try:
        res = asyncio.run(notify_daily_edition_payload(ed_date, markdown))
        if res.get("skipped") or res.get("sent"):
            _mark_daily_edition_notified(ed_date)
    except Exception:
        logger.exception("Webhook daily edition dispatch failed")


async def _scheduled_express_job() -> None:
    db = SessionLocal()
    try:
        prev_fx = get_fxtwitter_health(db)
        prev_streak = int(prev_fx.get("consecutive_degraded_cycles") or 0)
        stats = await asyncio.wait_for(
            run_express_collection_cycle(db, poll_remote=True, translate=True),
            timeout=240.0,
        )
        logger.info(
            "express_cycle_done duration_ms=%d fx_polled=%d fx_new=%d fx_failed=%d bsky_polled=%d bsky_new=%d backlinked=%d promoted=%d translated=%d",
            int(stats.get("duration_ms") or 0),
            int(stats.get("x_fxtwitter_polled") or 0),
            int(stats.get("x_fxtwitter_new") or 0),
            int(stats.get("x_fxtwitter_failed") or 0),
            int(stats.get("bsky_polled") or 0),
            int(stats.get("bsky_new") or 0),
            int(stats.get("backlinked_events") or 0),
            int(stats.get("promoted_events") or 0),
            int(stats.get("translated") or 0),
        )
        fx_health = get_fxtwitter_health(db)
        streak = int(fx_health.get("consecutive_degraded_cycles") or 0)
        if streak == 3 or (streak > 3 and (streak - 3) % 6 == 0):
            await notify_connector_alert(
                "x_fxtwitter",
                f"fxtwitter 免费 X 连接器连续 {streak} 轮失败率超过 50%，已自动软降级保留历史数据。",
                details={
                    "status": fx_health.get("status"),
                    "host": fx_health.get("active_base_url"),
                    "last_polled": fx_health.get("last_polled"),
                    "last_failed": fx_health.get("last_failed"),
                    "backed_off_handles": fx_health.get("backed_off_handles"),
                },
            )
        elif prev_streak >= 3 and streak == 0:
            await notify_connector_recovery(
                "x_fxtwitter",
                f"fxtwitter 免费 X 连接器已恢复正常（本轮轮询 {fx_health.get('last_polled')} 账号，新增 {fx_health.get('last_new_posts')} 条）。",
                details={"host": fx_health.get("active_base_url")},
            )
        if settings.webhook_notify_express:
            await notify_breaking_express_posts(db)
    except asyncio.TimeoutError:
        db.rollback()
        logger.warning("Scheduled AI Express collection timed out (240s) and was cleanly aborted")
    except Exception:
        db.rollback()
        logger.exception("Scheduled AI Express collection failed")
    finally:
        db.close()


def _decay_event_heat_sync() -> int:
    with SessionLocal() as db:
        return refresh_recent_event_heat_scores(db, lookback_hours=168)


async def _scheduled_decay_heat_job() -> None:
    try:
        updated = await asyncio.to_thread(_decay_event_heat_sync)
        if updated:
            logger.info("event_heat_decay_done updated=%d", updated)
    except Exception:
        logger.exception("Scheduled event heat decay failed")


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
    # Periodic heat_score decay so persisted rankings stay fresh even when no new articles merge
    scheduler.add_job(
        _scheduled_decay_heat_job,
        trigger="interval",
        minutes=15,
        id="decay_event_heat_job",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    # 00:00 UTC is 08:00 UTC+8. Retry missing issues and failed webhook pushes after restarts.
    scheduler.add_job(
        _scheduled_publish_daily_edition,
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
            _scheduled_express_job, trigger="interval", minutes=2, next_run_time=utc_now(),
            id="express_accounts_poll", replace_existing=True, max_instances=1, coalesce=True,
        )
    scheduler.start()
    logger.info(
        "APScheduler started (fast lane every 1m, normal lane every 4m, express every 2m, enrichment every 1m)"
    )


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
