from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, ensure_utc, utc_now
from app.models import Event, FetchRun, RawItem, Source

router = APIRouter(prefix="/api/stream", tags=["stream"])

# Overridable in tests so the long-lived stream does not use the production DB
session_factory = SessionLocal

HEARTBEAT_SECONDS = 15.0


def collect_updates(db: Session, since: datetime) -> dict | None:
    """Return a summary of items ingested after `since`, or None when nothing is new."""
    since = ensure_utc(since) or utc_now()
    new_count = db.scalar(select(func.count(RawItem.id)).where(RawItem.first_seen_at > since)) or 0
    if new_count == 0:
        return None

    latest_seen = db.scalar(select(func.max(RawItem.first_seen_at)).where(RawItem.first_seen_at > since))
    rows = db.execute(
        select(RawItem.title, RawItem.title_zh, Source.name)
        .join(Source, Source.id == RawItem.source_id)
        .where(RawItem.first_seen_at > since)
        .order_by(RawItem.first_seen_at.desc())
        .limit(5)
    ).all()
    events_touched = db.scalar(select(func.count(Event.id)).where(Event.last_activity_at > since)) or 0

    return {
        "new_items": int(new_count),
        "events_touched": int(events_touched),
        "latest_first_seen_at": (ensure_utc(latest_seen) or utc_now()).isoformat(),
        "samples": [
            {"title": title_zh or title, "source": source_name}
            for title, title_zh, source_name in rows
        ],
    }


def _latest_run_at(db: Session) -> datetime | None:
    return ensure_utc(db.scalar(select(func.max(FetchRun.finished_at))))


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/events")
async def stream_events(request: Request):
    """Server-Sent Events: pushes `update` whenever the worker ingests new items."""

    async def _gen():
        db = session_factory()
        try:
            cursor = utc_now()
            last_run = _latest_run_at(db)
            yield "retry: 5000\n\n"
            yield _sse("ready", {"server_time": cursor.isoformat()})
            last_beat = time.monotonic()

            while True:
                if await request.is_disconnected():
                    break
                await asyncio.sleep(max(1.0, settings.stream_poll_seconds))
                # End the previous read transaction so the next query sees newly committed rows
                db.rollback()

                update = collect_updates(db, cursor)
                if update:
                    cursor = datetime.fromisoformat(update["latest_first_seen_at"])
                    yield _sse("update", update)
                    last_beat = time.monotonic()

                run_at = _latest_run_at(db)
                if run_at and (last_run is None or run_at > last_run):
                    last_run = run_at
                    yield _sse("fetch_run", {"finished_at": run_at.isoformat()})
                    last_beat = time.monotonic()

                if time.monotonic() - last_beat >= HEARTBEAT_SECONDS:
                    yield ": ping\n\n"
                    last_beat = time.monotonic()
        finally:
            db.close()

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
