from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.database import ensure_utc, utc_now
from app.models import DailyBriefSnapshot, Event, EventItem, ExpressPost, RawItem
from app.pipeline.deep_article import build_zero_key_deep_article
from app.pipeline.digest import CATEGORY_LABELS, CREDIBILITY_LABELS
from app.pipeline.express_classifier import EXPRESS_CATEGORY_LABELS
from app.pipeline.intraday_brief import (
    CST,
    QUICK_SCAN_GROUPS,
    _LOW_SIGNAL_NOISE_RE,
    _VERIFIED_CREDIBILITY,
    _event_repo_key,
    _serialize_brief_event,
    collapse_same_repo_releases,
    event_has_substantive_summary,
)
from app.pipeline.history_context import build_prior_context_map
from app.pipeline.quota import balance_events, load_editorial_quota
from app.pipeline.topic_tracker import (
    CURATED_TOPIC_TRACKS,
    matches_track_event,
    matches_track_express,
)
from app.seed_express_accounts import ACCOUNT_ROLE_LABELS

_WEEK_KEY_RE = re.compile(r"^(\d{4})-W(0[1-9]|[1-4]\d|5[0-3])$")


def _iso_week_key(d: date) -> str:
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def resolve_week_bounds(
    week_param: str = "current",
    *,
    now: datetime | None = None,
) -> tuple[str, datetime, datetime, str, bool]:
    """Resolve an ISO week key (UTC+8 Mon 00:00 -> Sun 23:59) into UTC bounds."""
    ref_now = ensure_utc(now) or utc_now()
    today_cst = ref_now.astimezone(CST).date()
    current_monday = today_cst - timedelta(days=today_cst.weekday())
    current_key = _iso_week_key(current_monday)

    clean = (week_param or "current").strip()
    target_monday = current_monday
    if clean and clean.lower() != "current":
        m = _WEEK_KEY_RE.fullmatch(clean.upper())
        if m:
            y, w = int(m.group(1)), int(m.group(2))
            try:
                target_monday = date.fromisocalendar(y, w, 1)
            except ValueError:
                target_monday = current_monday

    target_sunday = target_monday + timedelta(days=6)
    week_key = _iso_week_key(target_monday)
    is_in_progress = week_key == current_key

    start_cst = datetime.combine(target_monday, time(0, 0), tzinfo=CST)
    end_cst = datetime.combine(target_sunday + timedelta(days=1), time(0, 0), tzinfo=CST)
    start_utc = start_cst.astimezone(timezone.utc)
    end_utc = min(end_cst.astimezone(timezone.utc), ref_now + timedelta(minutes=5)) if is_in_progress else end_cst.astimezone(timezone.utc)
    date_range_label = f"{target_monday.strftime('%m.%d')} – {target_sunday.strftime('%m.%d')}"
    return week_key, start_utc, end_utc, date_range_label, is_in_progress


def _render_weekly_markdown(payload: dict[str, Any]) -> str:
    stats = payload["stats"]
    lines: list[str] = [
        f"# AI HOT 主题周报 · {stats['week_key']}（{stats['date_range_label']}）",
        "",
        (
            f"> 覆盖 {stats['scanned_events']} 起周内事件，保留 {stats['retained_events']} 起高信号进展"
            f"（官方或代码核实 {stats['verified_count']} 起），关联 {stats['express_scanned']} 条一手速递"
            f"与 {stats['insights_count']} 篇深度解读。"
        ),
        "",
    ]

    if payload["headlines"]:
        lines.extend(["## 一、本周核心头条", ""])
        for idx, h in enumerate(payload["headlines"], start=1):
            sigs = f" · 关键数据：{' / '.join(h['hard_signals'][:3])}" if h.get("hard_signals") else ""
            lines.append(f"### {idx}. [{h['title']}](/events/{h['event_id']})")
            lines.append(f"- **可信度与信源**：{h['credibility_label']} · {h['source_name']}{sigs}")
            if h.get("summary"):
                lines.append(f"- **核心进展**：{h['summary']}")
            if h.get("primary_url"):
                lines.append(f"- **原始出处**：[{h['source_name']}]({h['primary_url']})")
            lines.append("")

    if payload["themes"]:
        lines.extend(["## 二、按行业主线重组的本周脉络", ""])
        for theme in payload["themes"]:
            lines.append(f"### {theme['title']}（{theme['event_count']} 起进展 · [进入专题追踪](/topics/{theme['slug']})）")
            lines.append(f"> {theme['lead_summary']}")
            lines.append("")
            for item in theme["items"]:
                src_md = f" · [原文]({item['primary_url']})" if item.get("primary_url") else ""
                lines.append(
                    f"- **[{item['title']}](/events/{item['event_id']})**（{item['credibility_label']} · {item['source_name']}）"
                    f"：{item['summary'][:120]}{src_md}"
                )
            lines.append("")

    if payload["top_express"]:
        lines.extend(["## 三、本周热传一手速递", ""])
        for ep in payload["top_express"][:6]:
            repost_note = f" · {ep['repost_accounts_count']} 个监测号转发" if ep["repost_accounts_count"] else ""
            snippet = ep["translated_text"].replace("\n", " ").strip()[:160]
            lines.append(
                f"- **{ep['author_name']} (@{ep['author_handle']} · {ep['author_role_label']}{repost_note})**："
                f"{snippet} [原帖]({ep['canonical_url']})"
            )
        lines.append("")

    if payload["deep_insights"]:
        lines.extend(["## 四、本周精选深度解读", ""])
        for ins in payload["deep_insights"]:
            lines.append(
                f"- **[{ins['title']}](/insights/{ins['event_id']})**（{ins['credibility_label']} · 约 {ins['reading_minutes']} 分钟阅读）"
            )
        lines.append("")

    return "\n".join(lines).strip()


def build_weekly_brief_payload(
    db: Session,
    *,
    week_key: str = "current",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Assemble a zero-key 4-layer thematic AI Weekly Brief reorganized by industry tracks."""
    ref_now = ensure_utc(now) or utc_now()
    resolved_key, start_utc, end_utc, date_range_label, is_in_progress = resolve_week_bounds(week_key, now=ref_now)

    query = (
        select(Event)
        .where(Event.content_kind == "news", Event.last_activity_at <= end_utc)
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
        .order_by(Event.importance_score.desc(), Event.heat_score.desc(), Event.last_activity_at.desc(), Event.id)
    )
    events = db.scalars(query.where(Event.last_activity_at >= start_utc).limit(260)).all()
    window_note = ""

    # On early Monday morning when the new ISO week only has a handful of events,
    # gracefully widen to rolling 7 days so the weekly tab is always rich and useful.
    effective_start = start_utc
    if is_in_progress and len(events) < 8:
        effective_start = ref_now - timedelta(days=7)
        events = db.scalars(query.where(Event.last_activity_at >= effective_start).limit(260)).all()
        window_note = "本周刚开局，当前自动补齐最近 7 天滚动要闻"

    scanned_events = len(events)
    events = [
        ev for ev in events if not _LOW_SIGNAL_NOISE_RE.search(f"{ev.title} {ev.title_zh or ''}")
    ]
    events.sort(
        key=lambda e: (
            event_has_substantive_summary(e),
            e.credibility_status in _VERIFIED_CREDIBILITY,
            not bool(_event_repo_key(e)),
            float(e.importance_score or 0.0),
            float(e.heat_score or 0.0),
        ),
        reverse=True,
    )
    retained_events = collapse_same_repo_releases(events)[:100]

    # Fetch Express posts for this window
    express_posts = db.scalars(
        select(ExpressPost)
        .where(
            ExpressPost.is_ai_relevant.is_(True),
            ExpressPost.published_at >= effective_start,
            ExpressPost.published_at <= end_utc,
        )
        .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
        .limit(400)
    ).all()

    express_by_event: dict[str, ExpressPost] = {}
    for ep in express_posts:
        if ep.event_id and ep.event_id not in express_by_event:
            express_by_event[ep.event_id] = ep

    # Layer 1: Weekly Headlines (Top 4 verified/highest-impact events with source + entity diversity)
    quota = load_editorial_quota(db)
    balanced_retained = balance_events(
        retained_events,
        limit=len(retained_events),
        max_per_source=max(3, quota["max_per_source"] * 2),
        max_platform_share=quota["max_x_share"],
        strict=True,
    )
    headline_pool = balance_events(
        balanced_retained,
        limit=12,
        max_per_source=1,
        max_platform_share=quota["max_x_share"],
        strict=False,
    )
    headlines_ev: list[Event] = []
    seen_primary_ent: Counter[str] = Counter()
    for ev in headline_pool:
        first_ent = str((ev.entities_json or [""])[0]).lower()
        if first_ent and seen_primary_ent[first_ent] >= 2 and len(headline_pool) > 8:
            continue
        headlines_ev.append(ev)
        if first_ent:
            seen_primary_ent[first_ent] += 1
        if len(headlines_ev) >= 4:
            break
    headline_ids = {ev.id for ev in headlines_ev}
    prior_map = build_prior_context_map(db, balanced_retained[:60], lookback_days=30, limit_per_event=2, as_of=ref_now) if balanced_retained else {}

    # Layer 2: Thematic Storylines organized by Curated Industry Tracks
    themes_out: list[dict[str, Any]] = []
    used_in_themes: set[str] = set()
    for spec in CURATED_TOPIC_TRACKS:
        t_evs = [ev for ev in balanced_retained if matches_track_event(spec, ev)]
        if not t_evs:
            continue
        t_express = [ep for ep in express_posts if matches_track_express(spec, ep)]
        # Prefer non-headline events first, then include headlines if track is small so each theme is cohesive
        non_head = [ev for ev in t_evs if ev.id not in headline_ids]
        raw_pick = non_head if len(non_head) >= 2 else t_evs
        picked = balance_events(raw_pick, limit=5, max_per_source=2, max_platform_share=quota["max_x_share"], strict=False)
        used_in_themes.update(ev.id for ev in picked)

        verified_cnt = sum(1 for ev in t_evs if ev.credibility_status in _VERIFIED_CREDIBILITY)
        ent_counter: Counter[str] = Counter()
        for ev in t_evs:
            for ent in ev.entities_json or []:
                if ent:
                    ent_counter[str(ent).strip()] += 1
        top_ents = [n for n, _ in ent_counter.most_common(5)]
        ent_phrase = "、".join(top_ents[:3]) if top_ents else spec.title
        lead_summary = (
            f"本周「{spec.title}」主线共收录 {len(t_evs)} 起动态（{verified_cnt} 起官方或代码核实"
            + (f"，关联 {len(t_express)} 条一手速递" if t_express else "")
            + f"），核心聚焦 {ent_phrase}。"
        )

        themes_out.append(
            {
                "slug": spec.slug,
                "title": spec.title,
                "subtitle": spec.subtitle,
                "accent": spec.accent,
                "lead_summary": lead_summary,
                "event_count": len(t_evs),
                "verified_count": verified_cnt,
                "express_count": len(t_express),
                "key_entities": top_ents,
                "items": [
                    _serialize_brief_event(
                        ev,
                        express_by_event=express_by_event,
                        prev_event_ids=set(),
                        prior_context=prior_map.get(ev.id),
                    )
                    for ev in picked
                ],
            }
        )

    themes_out.sort(key=lambda t: (t["verified_count"], t["event_count"], t["express_count"]), reverse=True)

    # Layer 3: Top Express & Deep Insights
    top_express_rows = sorted(
        express_posts,
        key=lambda p: (p.repost_accounts_count, p.is_official, float(p.importance_score or 0.0)),
        reverse=True,
    )[:8]
    top_express_out = [
        {
            "id": ep.id,
            "platform": ep.platform,
            "canonical_url": ep.canonical_url,
            "author_handle": ep.author_handle,
            "author_name": ep.author_name,
            "author_role": ep.author_role,
            "author_role_label": ACCOUNT_ROLE_LABELS.get(ep.author_role, "博主"),
            "is_official": ep.is_official,
            "translated_text": ep.translated_text or ep.original_text,
            "express_category_label": EXPRESS_CATEGORY_LABELS.get(ep.express_category, "观点访谈"),
            "repost_accounts_count": ep.repost_accounts_count,
            "importance_score": round(float(ep.importance_score or 0.0), 1),
            "event_id": ep.event_id,
            "published_at": (ensure_utc(ep.published_at) or ref_now).isoformat(),
        }
        for ep in top_express_rows
    ]

    insight_candidates = sorted(
        retained_events,
        key=lambda e: (
            e.deep_article_json is not None,
            e.credibility_status in _VERIFIED_CREDIBILITY,
            float(e.importance_score or 0.0),
        ),
        reverse=True,
    )[:6]
    deep_insights_out: list[dict[str, Any]] = []
    for ev in insight_candidates:
        if isinstance(ev.deep_article_json, dict):
            art = ev.deep_article_json
        else:
            ev_express = [express_by_event[ev.id]] if ev.id in express_by_event else []
            art = build_zero_key_deep_article(db, ev, linked_express=ev_express, skip_discussions=True)
        deep_insights_out.append(
            {
                "event_id": ev.id,
                "title": art.get("title") or ev.title_zh or ev.title,
                "subtitle": art.get("subtitle") or ev.summary_zh or ev.summary,
                "category_label": CATEGORY_LABELS.get(ev.category, "行业观察"),
                "credibility_status": ev.credibility_status,
                "credibility_label": CREDIBILITY_LABELS.get(ev.credibility_status, "待核实"),
                "reading_minutes": int(art.get("reading_minutes") or 3),
                "key_numbers": list(art.get("key_numbers") or [])[:4],
                "last_activity_at": (ensure_utc(ev.last_activity_at) or ref_now).isoformat(),
            }
        )

    # Layer 4: Quick Scan (remaining events not already in headlines or theme highlights)
    covered_ids = headline_ids | used_in_themes
    quick_buckets: dict[str, list[Event]] = defaultdict(list)
    for ev in retained_events:
        if ev.id in covered_ids:
            continue
        matched_grp = "business_policy"
        for gk, _glabel, cats in QUICK_SCAN_GROUPS:
            if ev.category in cats:
                matched_grp = gk
                break
        if len(quick_buckets[matched_grp]) < 8:
            quick_buckets[matched_grp].append(ev)

    quick_scan_out = []
    for gk, glabel, _cats in QUICK_SCAN_GROUPS:
        items = quick_buckets.get(gk) or []
        if not items:
            continue
        quick_scan_out.append(
            {
                "group_key": gk,
                "group_label": glabel,
                "count": len(items),
                "items": [
                    _serialize_brief_event(ev, express_by_event=express_by_event, prev_event_ids=set())
                    for ev in items
                ],
            }
        )

    verified_total = sum(1 for ev in retained_events if ev.credibility_status in _VERIFIED_CREDIBILITY)
    all_included_ids = list(
        dict.fromkeys(
            [ev.id for ev in headlines_ev]
            + [item["event_id"] for th in themes_out for item in th["items"]]
            + [item["event_id"] for g in quick_scan_out for item in g["items"]]
        )
    )

    payload: dict[str, Any] = {
        "week_key": resolved_key,
        "date_range_label": date_range_label,
        "is_in_progress": is_in_progress,
        "window_note": window_note,
        "generated_at": ref_now.isoformat(),
        "stats": {
            "week_key": resolved_key,
            "date_range_label": date_range_label,
            "is_in_progress": is_in_progress,
            "scanned_events": scanned_events,
            "retained_events": len(all_included_ids),
            "verified_count": verified_total,
            "express_scanned": len(express_posts),
            "insights_count": len(deep_insights_out),
            "theme_count": len(themes_out),
        },
        "headlines": [
            _serialize_brief_event(ev, express_by_event=express_by_event, prev_event_ids=set())
            for ev in headlines_ev
        ],
        "themes": themes_out,
        "top_express": top_express_out,
        "deep_insights": deep_insights_out,
        "quick_scan": quick_scan_out,
        "event_ids": all_included_ids,
    }
    payload["markdown"] = _render_weekly_markdown(payload)
    return payload


def ensure_weekly_snapshot(
    db: Session,
    *,
    week_key: str = "current",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return cached weekly snapshot for past weeks, or compute & upsert the current week."""
    ref_now = ensure_utc(now) or utc_now()
    resolved_key, _start, _end, _range_label, is_in_progress = resolve_week_bounds(week_key, now=ref_now)

    existing = db.scalar(
        select(DailyBriefSnapshot).where(
            DailyBriefSnapshot.brief_date == resolved_key,
            DailyBriefSnapshot.round_slot == "weekly",
        )
    )
    # Completed historical weeks are served directly from snapshot once materialized
    if existing is not None and not is_in_progress and existing.total_count > 0:
        return existing.payload_json

    # For the active week, reuse the snapshot when recently built and no newer event/express arrived,
    # avoiding heavy recomputation and unnecessary DB writes on every GET request.
    if (
        existing is not None
        and is_in_progress
        and existing.total_count > 0
        and isinstance(existing.payload_json, dict)
        and existing.updated_at is not None
    ):
        snap_updated = ensure_utc(existing.updated_at)
        if snap_updated is not None and (ref_now - snap_updated).total_seconds() < 180:
            latest_ev_ts = ensure_utc(
                db.scalar(select(func.max(Event.last_activity_at)).where(Event.content_kind == "news"))
            )
            latest_exp_ts = ensure_utc(
                db.scalar(select(func.max(ExpressPost.published_at)).where(ExpressPost.is_ai_relevant.is_(True)))
            )
            ev_count_win = db.scalar(
                select(func.count(Event.id)).where(
                    Event.content_kind == "news",
                    Event.last_activity_at >= _start,
                    Event.last_activity_at <= _end,
                )
            ) or 0
            snap_scanned = int((existing.payload_json.get("stats") or {}).get("scanned_events") or 0)
            if (
                ev_count_win == snap_scanned
                and (latest_ev_ts is None or latest_ev_ts <= snap_updated)
                and (latest_exp_ts is None or latest_exp_ts <= snap_updated)
            ):
                return existing.payload_json

    payload = build_weekly_brief_payload(db, week_key=resolved_key, now=ref_now)
    if existing is None:
        db.add(
            DailyBriefSnapshot(
                brief_date=resolved_key,
                round_slot="weekly",
                round_label=f"AI 周报 · {resolved_key}",
                payload_json=payload,
                event_ids_json=payload["event_ids"],
                express_ids_json=[ep["id"] for ep in payload["top_express"]],
                added_count=0,
                total_count=len(payload["event_ids"]),
            )
        )
    else:
        existing.payload_json = payload
        existing.event_ids_json = payload["event_ids"]
        existing.express_ids_json = [ep["id"] for ep in payload["top_express"]]
        existing.total_count = len(payload["event_ids"])
        existing.updated_at = ref_now
    db.commit()
    return payload


def list_available_weeks(
    db: Session,
    *,
    limit: int = 6,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """List recent ISO weeks with event counts in a single SQL query for the Weekly Digest switcher."""
    ref_now = ensure_utc(now) or utc_now()
    today_cst = ref_now.astimezone(CST).date()
    current_monday = today_cst - timedelta(days=today_cst.weekday())
    earliest_monday = current_monday - timedelta(weeks=max(0, limit - 1))
    range_start_utc = datetime.combine(earliest_monday, time(0, 0), tzinfo=CST).astimezone(timezone.utc)
    range_end_utc = ref_now + timedelta(minutes=5)

    # Single lean timestamp scan instead of N separate COUNT queries
    week_counts: Counter[str] = Counter()
    for ts in db.scalars(
        select(Event.last_activity_at).where(
            Event.content_kind == "news",
            Event.last_activity_at >= range_start_utc,
            Event.last_activity_at <= range_end_utc,
        )
    ):
        dt = ensure_utc(ts)
        if dt is None:
            continue
        d_cst = dt.astimezone(CST).date()
        mon = d_cst - timedelta(days=d_cst.weekday())
        week_counts[_iso_week_key(mon)] += 1

    weeks_out: list[dict[str, Any]] = []
    for offset in range(limit):
        mon = current_monday - timedelta(weeks=offset)
        sun = mon + timedelta(days=6)
        wk = _iso_week_key(mon)
        weeks_out.append(
            {
                "week_key": wk,
                "label": f"{'本周' if offset == 0 else wk} ({mon.strftime('%m.%d')}–{sun.strftime('%m.%d')})",
                "date_range_label": f"{mon.strftime('%m.%d')} – {sun.strftime('%m.%d')}",
                "is_current": offset == 0,
                "event_count": int(week_counts.get(wk, 0)),
            }
        )
    return weeks_out
