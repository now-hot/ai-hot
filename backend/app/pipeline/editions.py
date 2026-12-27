"""Fixed public news issues, independent of private workspace digests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import ensure_utc
from app.models import DailyEdition, Event, EventItem, RawItem
from app.pipeline.digest import digest_inline, digest_source
from app.pipeline.editorial import classify_progress, is_highlight_material, select_highlights
from app.pipeline.quota import QuotaPolicy, apply_quota, event_platform_key, load_editorial_quota

LOCAL = timezone(timedelta(hours=8))


def ensure_daily_edition(db: Session, now: datetime) -> DailyEdition | None:
    """Publish the latest completed [08:00, 08:00) interval, at most once per day."""
    now = ensure_utc(now)
    end = now.replace(hour=0, minute=0, second=0, microsecond=0)  # 08:00 UTC+8
    start = end - timedelta(days=1)
    day = end.date()
    existing = db.get(DailyEdition, day)
    if existing is not None:
        return existing

    candidates = select_highlights(db, start, end, limit=96, historical=True)
    if not candidates:
        # An entirely missing collection window can still be backfilled by a later poll.
        collected = db.scalar(
            select(RawItem.id)
            .join(EventItem, EventItem.raw_item_id == RawItem.id)
            .join(Event, Event.id == EventItem.event_id)
            .where(Event.content_kind == "news", RawItem.content_kind == "news",
                   RawItem.published_at >= start, RawItem.published_at < end)
            .limit(1)
        )
        if not collected:
            return None

    prior = db.scalars(
        select(DailyEdition.event_ids)
        .where(DailyEdition.edition_date < day)
        .order_by(DailyEdition.edition_date.desc())
        .limit(7)
    )
    covered = {key for keys in prior for key in keys}
    selected: list[str] = []
    lines = [
        f"# AI HOT 日报 · {day.isoformat()}", "",
        f"{start:%Y-%m-%d} 08:00 至 {end:%Y-%m-%d} 08:00（UTC+8）", "",
    ]
    quota = load_editorial_quota(db)
    eligible_pairs: list[tuple[Event, RawItem, bool]] = []
    for event in candidates:
        history = [
            link.raw_item for link in event.item_links
            if link.raw_item.content_kind == "news" and ensure_utc(link.raw_item.published_at) < end
        ]
        reports = [item for item in history if ensure_utc(item.published_at) >= start and is_highlight_material(item)]
        follow_up = event.id in covered
        if follow_up:
            progress = classify_progress(history)
            reports = [item for item in reports if progress[item.id].kind == "update"]
        if not reports:
            continue
        # Use the actual report in the edition window, never a later event summary.
        item = max(reports, key=lambda r: (r.source.credibility_tier == "official", ensure_utc(r.published_at), r.id))
        eligible_pairs.append((event, item, follow_up))

    balanced_pairs = apply_quota(
        eligible_pairs,
        QuotaPolicy(
            limit=12,
            max_per_source=quota["max_per_source"],
            max_per_category=quota["max_per_category"],
            max_platform_share=quota["max_x_share"],
            strict=True,
        ),
        source_key=lambda row: row[1].source_id,
        category_key=lambda row: row[0].category or "industry",
        platform_key=lambda row: event_platform_key(row[0]),
    )

    for event, item, follow_up in balanced_pairs:
        selected.append(event.id)
        title = digest_inline(item.title_zh or item.title)
        local_time = ensure_utc(item.published_at).astimezone(LOCAL)
        label = "新进展 · " if follow_up else ""
        lines.extend([
            f"## {len(selected)}. {label}[{title}](/events/{event.id})", "",
            f"{digest_source(item.source.name, item.canonical_url)} · {local_time:%m-%d %H:%M}", "",
        ])
        excerpt = digest_inline(item.excerpt_zh or item.excerpt or "")
        if excerpt and excerpt != title:
            lines.extend([f"> {excerpt}", ""])
    if not selected:
        lines.append("本期暂无符合精选标准的新事件或进展。")

    edition = DailyEdition(edition_date=day, markdown="\n".join(lines), event_ids=selected, created_at=now)
    db.add(edition)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        winner = db.get(DailyEdition, day)
        if winner is None:
            raise
        return winner
    return edition
