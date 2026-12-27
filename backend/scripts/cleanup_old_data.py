"""Cold-data retention cleanup utility for AI HOT (safe --dry-run by default).

Prunes expired RawItems (preserving bookmarked events), orphaned hollow Events
(preserving DailyEdition-referenced and bookmarked events), old ExpressPosts,
and old FetchRun logs.

Usage:
    cd backend
    uv run python scripts/cleanup_old_data.py                  # preview counts only
    uv run python scripts/cleanup_old_data.py --apply          # actually prune expired rows
    uv run python scripts/cleanup_old_data.py --raw-days 45 --express-days 60 --runs-days 14 --apply
"""
from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete, func, select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import SessionLocal, utc_now
from app.models import DailyEdition, Event, EventItem, ExpressPost, FetchRun, RawItem


def run_cleanup(
    *,
    raw_days: int = 45,
    express_days: int = 60,
    runs_days: int = 14,
    apply: bool = False,
) -> dict[str, int]:
    now = utc_now()
    raw_cutoff = now - timedelta(days=max(7, raw_days))
    express_cutoff = now - timedelta(days=max(7, express_days))
    runs_cutoff = now - timedelta(days=max(3, runs_days))

    with SessionLocal() as db:
        # Never prune RawItems linked to bookmarked events
        bookmarked_raw_ids = (
            select(EventItem.raw_item_id)
            .join(Event, Event.id == EventItem.event_id)
            .where(Event.bookmarked.is_(True))
        )
        old_raw_cond = (RawItem.published_at < raw_cutoff) & (~RawItem.id.in_(bookmarked_raw_ids))
        old_express_cond = ExpressPost.published_at < express_cutoff
        old_runs_cond = FetchRun.started_at < runs_cutoff

        # Identify edition-referenced events so historical DailyEditions never lose targets
        edition_event_ids: set[str] = set()
        for arr in db.scalars(select(DailyEdition.event_ids)):
            if isinstance(arr, list):
                edition_event_ids.update(str(x) for x in arr if x)

        raw_count = db.scalar(select(func.count(RawItem.id)).where(old_raw_cond)) or 0
        express_count = db.scalar(select(func.count(ExpressPost.id)).where(old_express_cond)) or 0
        runs_count = db.scalar(select(func.count(FetchRun.id)).where(old_runs_cond)) or 0

        # Estimate / prune hollow events with 0 remaining EventItems after raw_items deletion
        remaining_raw_ids = select(RawItem.id).where(~old_raw_cond)
        events_with_remaining_links = select(EventItem.event_id).where(EventItem.raw_item_id.in_(remaining_raw_ids))
        orphan_event_cond = (
            (Event.last_activity_at < raw_cutoff)
            & (Event.bookmarked.is_(False))
            & (~Event.id.in_(events_with_remaining_links))
        )
        if edition_event_ids:
            orphan_event_cond = orphan_event_cond & (~Event.id.in_(edition_event_ids))

        orphan_event_count = db.scalar(select(func.count(Event.id)).where(orphan_event_cond)) or 0

        if apply:
            db.execute(delete(RawItem).where(old_raw_cond))
            db.execute(delete(Event).where(orphan_event_cond))
            db.execute(delete(ExpressPost).where(old_express_cond))
            db.execute(delete(FetchRun).where(old_runs_cond))
            db.commit()

        return {
            "raw_items": int(raw_count),
            "orphan_events": int(orphan_event_count),
            "express_posts": int(express_count),
            "fetch_runs": int(runs_count),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prune expired AI HOT historical records safely.")
    parser.add_argument("--raw-days", type=int, default=45, help="Retention days for non-bookmarked RawItem rows")
    parser.add_argument("--express-days", type=int, default=60, help="Retention days for ExpressPost rows")
    parser.add_argument("--runs-days", type=int, default=14, help="Retention days for FetchRun logs")
    parser.add_argument("--apply", action="store_true", help="Execute deletions (default is dry-run)")
    args = parser.parse_args()

    counts = run_cleanup(
        raw_days=args.raw_days,
        express_days=args.express_days,
        runs_days=args.runs_days,
        apply=args.apply,
    )
    mode = "APPLIED" if args.apply else "DRY-RUN"
    print(
        f"[{mode}] raw_items={counts['raw_items']} "
        f"orphan_events={counts['orphan_events']} "
        f"express_posts={counts['express_posts']} "
        f"fetch_runs={counts['fetch_runs']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
