from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, inspect as sa_inspect, select
from sqlalchemy.orm import Session, load_only, selectinload

from app.cache import internal_ttl_cache
from app.config import settings
from app.database import ensure_utc, utc_now
from app.models import DailyBriefSnapshot, DailyEdition, Event, EventItem, ExpressPost, RawItem
from app.pipeline.deep_reader import clean_summary_text, extract_hard_signals, is_low_quality_summary
from app.pipeline.digest import CATEGORY_LABELS, CREDIBILITY_LABELS
from app.pipeline.editorial import selection_reason
from app.pipeline.history_context import build_prior_context_map
from app.pipeline.profiles import build_event_profile_view, get_profile, list_profiles, rank_events_for_profile
from app.pipeline.quota import balance_events, load_editorial_quota

_REPO_TITLE_PREFIX_RE = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\s+")


def _unloaded_attrs(obj: Any) -> set[str] | frozenset[str]:
    try:
        return sa_inspect(obj).unloaded
    except Exception:
        return frozenset()


def _event_repo_key(ev: Event) -> str:
    """Return canonical lowercase repo slug when an Event is a GitHub release/build update."""
    unloaded = _unloaded_attrs(ev)
    brief = (
        ev.deep_brief_json
        if "deep_brief_json" not in unloaded and isinstance(ev.deep_brief_json, dict)
        else {}
    )
    repo_intel = brief.get("repo_intel") if isinstance(brief.get("repo_intel"), dict) else {}
    if repo_intel.get("repo"):
        return str(repo_intel["repo"]).strip().lower()
    if ev.primary_url and "github.com/" in ev.primary_url.lower() and "/releases/" in ev.primary_url.lower():
        parts = ev.primary_url.split("github.com/", 1)[1].split("/")
        if len(parts) >= 2:
            return f"{parts[0]}/{parts[1]}".lower()
    m = _REPO_TITLE_PREFIX_RE.match(ev.title or "")
    if m:
        return m.group(1).lower()
    return ""


def collapse_same_repo_releases(events: list[Event]) -> list[Event]:
    """Keep at most 1 highest-ranked/latest release per GitHub repository so build spam never floods briefs."""
    seen_repos: set[str] = set()
    out: list[Event] = []
    for ev in events:
        rk = _event_repo_key(ev)
        if rk:
            if rk in seen_repos:
                continue
            seen_repos.add(rk)
        out.append(ev)
    return out


def event_has_substantive_summary(ev: Event) -> bool:
    unloaded = _unloaded_attrs(ev)
    title = ev.title_zh or ev.title or ""
    brief = (
        ev.deep_brief_json
        if "deep_brief_json" not in unloaded and isinstance(ev.deep_brief_json, dict)
        else {}
    )
    paras = [p for p in (brief.get("detailed_paragraphs_zh") or []) if isinstance(p, str) and not is_low_quality_summary(title, p)]
    if paras:
        return True
    ai = (
        ev.ai_analysis_json
        if "ai_analysis_json" not in unloaded and isinstance(ev.ai_analysis_json, dict)
        else {}
    )
    if not is_low_quality_summary(title, str(ai.get("one_liner_zh") or "")):
        return True
    return not is_low_quality_summary(title, ev.summary_zh or ev.summary or "")

CST = timezone(timedelta(hours=8))
_LOW_SIGNAL_NOISE_RE = re.compile(
    r"代充|引流|割韭菜|日入|一天\s*\d+\s*条.*收入|接单|变现课|限时抢购|扫码领取|优惠码",
    re.I,
)
_VERIFIED_CREDIBILITY = {"official_confirmed", "code_verified", "multi_source"}

ROUND_SLOTS: list[tuple[str, str, int]] = [
    ("morning", "08:00 早报", 8),
    ("afternoon", "16:00 午后更新", 16),
    ("evening", "21:00 晚间更新", 21),
]

AUDIENCE_BY_CATEGORY: dict[str, str] = {
    "model_release": "大模型应用开发者、AI 产品经理与算力评估团队",
    "ai_coding": "研发工程师、终端/IDE 编程工具用户与技术负责人",
    "agent": "Agent 架构师、自动化工作流开发者与企业效率团队",
    "opensource": "开源社区开发者、私有化部署与本地推理工程师",
    "research": "AI 算法研究员、模型训练工程师与前沿技术追踪者",
    "product": "AI 产品团队、独立开发者与高频工具用户",
    "funding": "科技投资人、AI 创业者与商业战略研究者",
    "policy": "企业合规安全团队、出海产品负责人与行业观察者",
    "industry": "AI 行业从业者、内容创作者与科技决策者",
}

QUICK_SCAN_GROUPS: list[tuple[str, str, set[str]]] = [
    ("models", "新模型与开源权重", {"model_release", "opensource"}),
    ("agent_coding", "Agent 与 AI 编程", {"agent", "ai_coding"}),
    ("product", "产品发布与 API", {"product"}),
    ("research", "前沿研究与评测", {"research"}),
    ("business_policy", "商业、资本与安全监管", {"funding", "policy", "industry"}),
]


def _day_bounds_utc(target_day: date, end_hour_cst: int = 24) -> tuple[datetime, datetime]:
    """Return [start_utc, end_utc] for an intra-day brief window anchored at previous day 21:00 CST."""
    day_start_cst = datetime.combine(target_day, time(0, 0), tzinfo=CST)
    # Include overnight overseas breakthroughs since 20:00 CST the previous evening
    window_start_cst = day_start_cst - timedelta(hours=4)
    if end_hour_cst >= 24:
        window_end_cst = day_start_cst + timedelta(days=1)
    else:
        window_end_cst = day_start_cst + timedelta(hours=end_hour_cst)
    return window_start_cst.astimezone(timezone.utc), window_end_cst.astimezone(timezone.utc)


def _next_round_label(now_cst: datetime, target_day: date) -> str:
    if target_day < now_cst.date():
        return "当日全天定版已归档"
    h = now_cst.hour
    if h < 8:
        return "下一轮定版预告：今日 08:00 早报"
    if h < 16:
        return "下一轮定版预告：今日 16:00 午后更新"
    if h < 21:
        return "下一轮定版预告：今日 21:00 晚间更新"
    return "下一轮定版预告：明日 08:00 早报"


def get_brief_selected_event_ids(db: Session, target_day: date | None = None) -> set[str]:
    """Include today's live selections in badges. Explicit dates only read frozen editions."""
    def _compute() -> set[str]:
        stmt_ed = select(DailyEdition.event_ids).order_by(DailyEdition.edition_date.desc()).limit(14)
        stmt_sn = (
            select(DailyBriefSnapshot.event_ids_json)
            .where(DailyBriefSnapshot.round_slot != "weekly")
            .order_by(DailyBriefSnapshot.created_at.desc())
            .limit(21)
        )
        if target_day is not None:
            stmt_ed = select(DailyEdition.event_ids).where(DailyEdition.edition_date == target_day)
            stmt_sn = select(DailyBriefSnapshot.event_ids_json).where(
                DailyBriefSnapshot.brief_date == target_day.isoformat(),
                DailyBriefSnapshot.round_slot != "weekly",
            )
        ids: set[str] = set()
        for arr in db.scalars(stmt_ed):
            if isinstance(arr, list):
                ids.update(str(x) for x in arr if x)
        for arr in db.scalars(stmt_sn):
            if isinstance(arr, list):
                ids.update(str(x) for x in arr if x)
        if target_day is None:
            now = utc_now()
            start, _ = _day_bounds_utc(now.astimezone(CST).date())
            headlines, themes, groups = _round_selection(db, start, now, live=True, badges_only=True)
            ids.update(e.id for events in (headlines, *themes.values(), *groups.values()) for e in events)
        return ids

    if not settings.response_cache_enabled:
        return _compute()
    cache_key = ("brief_selected_ids", id(db.get_bind()), target_day.isoformat() if target_day else "live")
    return set(internal_ttl_cache.get_or_set(cache_key, 25.0, _compute))


def _serialize_brief_event(
    ev: Event,
    *,
    express_by_event: dict[str, ExpressPost],
    prev_event_ids: set[str],
    profile: str = "news",
    prior_context: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    brief = ev.deep_brief_json if isinstance(ev.deep_brief_json, dict) else {}
    ai = ev.ai_analysis_json if isinstance(ev.ai_analysis_json, dict) else {}
    signals = list(brief.get("hard_signals") or [])
    if not signals:
        signals = extract_hard_signals(f"{ev.title} {ev.summary}", limit=4)

    lead_source = "AI HOT 多源追踪"
    for link in ev.item_links or []:
        if link.raw_item and link.raw_item.source:
            lead_source = link.raw_item.source.name
            if link.role == "official":
                break

    exp = express_by_event.get(ev.id)
    ev_title = (ev.title_zh or ev.title).strip()
    paras_zh = [p.strip() for p in (brief.get("detailed_paragraphs_zh") or []) if isinstance(p, str) and p.strip()]
    summary_candidates = [
        str(ai.get("one_liner_zh") or ""),
        paras_zh[0] if paras_zh else "",
        str(ev.summary_zh or ""),
        str(ev.summary or ""),
    ]
    summary_zh = ""
    for cand in summary_candidates:
        cleaned = clean_summary_text(ev_title, cand)
        if cleaned:
            summary_zh = cleaned[:280]
            break

    return {
        "event_id": ev.id,
        "title": ev_title,
        "original_title": ev.title,
        "summary": summary_zh,
        "category": ev.category,
        "category_label": CATEGORY_LABELS.get(ev.category, "行业观察"),
        "credibility_status": ev.credibility_status,
        "credibility_label": CREDIBILITY_LABELS.get(ev.credibility_status, "待核实"),
        "importance_score": round(float(ev.importance_score or 0.0), 1),
        "heat_score": round(float(ev.heat_score or 0.0), 1),
        "source_count": int(ev.source_count or 1),
        "source_name": lead_source,
        "primary_url": ev.primary_url,
        "entities": list(ev.entities_json or [])[:5],
        "hard_signals": signals[:4],
        "selection_reason": selection_reason(ev),
        "affected_audience": AUDIENCE_BY_CATEGORY.get(ev.category, AUDIENCE_BY_CATEGORY["industry"]),
        "published_at": (ensure_utc(ev.last_activity_at) or utc_now()).isoformat(),
        "is_new": bool(prev_event_ids) and (ev.id not in prev_event_ids),
        "express_post_id": exp.id if exp else None,
        "express_author": f"{exp.author_name} (@{exp.author_handle})" if exp else None,
        "has_deep_article": bool(ev.deep_article_json or ev.deep_brief_json or ev.importance_score >= 55),
        "prior_context": list(prior_context or []),
        "profile_view": build_event_profile_view(ev, profile, prior_context=prior_context),
    }


def _round_selection(
    db: Session,
    start: datetime,
    end: datetime,
    *,
    live: bool,
    badges_only: bool = False,
    profile: str = "news",
) -> tuple[list[Event], dict[str, list[Event]], dict[str, list[Event]]]:
    """Use the same time window, ranking, profile lens, and strict per-source quotas for brief and badges."""
    query = (
        select(Event)
        .where(Event.content_kind == "news", Event.last_activity_at <= end)
        .options(
            load_only(
                Event.id,
                Event.title,
                Event.title_zh,
                Event.summary,
                Event.summary_zh,
                Event.primary_url,
                Event.category,
                Event.credibility_status,
                Event.entities_json,
                Event.deep_brief_json,
                Event.ai_analysis_json,
                Event.importance_score,
                Event.heat_score,
            )
            if badges_only else selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source)
        )
        .order_by(Event.importance_score.desc(), Event.heat_score.desc(), Event.last_activity_at.desc(), Event.id)
    )
    events = db.scalars(query.where(Event.last_activity_at >= start).limit(120)).all()
    if not events and live:
        events = db.scalars(query.where(Event.last_activity_at >= end - timedelta(hours=48)).limit(100)).all()

    events = [
        e for e in events if not _LOW_SIGNAL_NOISE_RE.search(f"{e.title} {e.title_zh or ''}")
    ]
    spec = get_profile(profile)
    events.sort(
        key=lambda e: (
            event_has_substantive_summary(e),
            e.credibility_status in _VERIFIED_CREDIBILITY,
            not bool(_event_repo_key(e)),
            float(e.importance_score or 0.0) + float(spec.category_weights.get(e.category or "", 0.0) if spec.id != "news" else 0.0),
            float(e.heat_score or 0.0),
        ),
        reverse=True,
    )
    events = collapse_same_repo_releases(events)
    quota = load_editorial_quota(db)
    max_per_src = min(quota["max_per_source"], spec.max_per_source) if spec.id != "news" else quota["max_per_source"]
    if not badges_only:
        events = balance_events(
            events,
            limit=80,
            max_per_source=max_per_src,
            max_platform_share=quota["max_x_share"],
            strict=True,
        )
    else:
        events = events[:80]

    headlines = (
        balance_events(events, limit=3, max_per_source=1, strict=False)
        if not badges_only
        else list(events[:3])
    )
    headline_ids = {e.id for e in headlines}
    remaining = [e for e in events if e.id not in headline_ids]
    by_theme: dict[str, list[Event]] = defaultdict(list)

    for ev in remaining:
        ents = list(ev.entities_json or [])
        if ev.category in ("agent", "ai_coding") or "MCP" in ents or "Claude Code" in ents or "Codex" in ents or "Cursor" in ents:
            by_theme["agent_entry"].append(ev)
        elif ev.category == "model_release" or any(e in ents for e in ("GPT", "Claude", "Gemini", "Qwen", "DeepSeek", "Grok")):
            by_theme["model_race"].append(ev)
        elif ev.category == "opensource" or any(e in ents for e in ("Hugging Face", "Ollama", "vLLM", "llama.cpp")):
            by_theme["open_infra"].append(ev)
        elif ev.category in ("funding", "policy"):
            by_theme["capital_policy"].append(ev)

    ranked = sorted(
        ((k, evs) for k, evs in by_theme.items() if len(evs) >= 2),
        key=lambda pair: max(e.importance_score for e in pair[1]),
        reverse=True,
    )
    themes = {
        key: (balance_events(items, limit=4, max_per_source=2, strict=False) if not badges_only else items[:4])
        for key, items in ranked[:3]
    }
    used_ids = {e.id for items in themes.values() for e in items}
    quick = [e for e in remaining if e.id not in used_ids][:45]
    groups = {key: [e for e in quick if e.category in categories] for key, _, categories in QUICK_SCAN_GROUPS}
    return headlines, themes, groups


def _build_storylines(
    themes: dict[str, list[Event]],
    *,
    express_by_event: dict[str, ExpressPost],
    prev_event_ids: set[str],
    profile: str = "news",
    prior_map: dict[str, list[dict[str, Any]]] | None = None,
) -> list[dict[str, Any]]:
    """Synthesize multi-event industry trend storylines (Layer 2 of AI Daily Brief)."""
    theme_meta = {
        "agent_entry": ("Agent 工作流与开发入口演进", "多款编程与通用 Agent 工具同步迭代协议接入、上下文协同与自动化执行边界。"),
        "model_race": ("大模型能力迭代与推理性价比竞争", "头部模型实验室围绕新一代基础模型、API 定价与多模态推理能力展开密集更新。"),
        "open_infra": ("开源权重与本地推理基础设施", "开源模型社区与推理引擎持续降低私有化部署及高吞吐服务门槛。"),
        "capital_policy": ("AI 商业化、算力资本与安全治理", "资本投向、企业采购合规与监管框架正在重塑行业竞争边界。"),
    }

    storylines: list[dict[str, Any]] = []
    for theme_key, picked in themes.items():
        title_zh, base_desc = theme_meta[theme_key]
        merged_ents: list[str] = []
        for e in picked:
            for ent in e.entities_json or []:
                if ent not in merged_ents:
                    merged_ents.append(ent)
        serialized_items = [
            _serialize_brief_event(
                e,
                express_by_event=express_by_event,
                prev_event_ids=prev_event_ids,
                profile=profile,
                prior_context=(prior_map or {}).get(e.id),
            )
            for e in picked
        ]
        ent_prefix = f"涉及 {'、'.join(merged_ents[:5])} 等关键主体：" if merged_ents else ""
        storylines.append(
            {
                "id": theme_key,
                "title": title_zh,
                "synthesis": f"{ent_prefix}{base_desc}",
                "entities": merged_ents[:6],
                "item_count": len(serialized_items),
                "is_new": any(it["is_new"] for it in serialized_items),
                "new_count": sum(1 for it in serialized_items if it["is_new"]),
                "items": serialized_items,
            }
        )

    return storylines


def build_round_brief_payload(
    db: Session,
    *,
    target_day: date,
    end_hour_cst: int,
    round_slot: str,
    round_label: str,
    prev_event_ids: set[str],
    now: datetime | None = None,
    profile: str = "news",
) -> dict[str, Any]:
    ref_now = ensure_utc(now) or utc_now()
    start_utc, end_utc = _day_bounds_utc(target_day, end_hour_cst)
    effective_end = min(end_utc, ref_now)
    spec = get_profile(profile)

    raw_clues = (
        db.scalar(
            select(func.count(RawItem.id)).where(
                RawItem.published_at >= start_utc,
                RawItem.published_at <= effective_end,
            )
        )
        or 0
    )
    express_clues = (
        db.scalar(
            select(func.count(ExpressPost.id)).where(
                ExpressPost.published_at >= start_utc,
                ExpressPost.published_at <= effective_end,
            )
        )
        or 0
    )

    headline_events, themes, groups = _round_selection(
        db,
        start_utc,
        effective_end,
        live=round_slot == "live",
        profile=spec.id,
    )
    events = [e for section in (headline_events, *themes.values(), *groups.values()) for e in section]
    retained_ids = [e.id for e in events]
    prior_map = build_prior_context_map(db, events, lookback_days=30, limit_per_event=2, as_of=ref_now) if events else {}
    linked_express_rows = (
        db.scalars(
            select(ExpressPost)
            .where(ExpressPost.event_id.in_(retained_ids))
            .order_by(ExpressPost.is_official.desc(), ExpressPost.importance_score.desc())
        ).all()
        if retained_ids
        else []
    )
    express_by_event: dict[str, ExpressPost] = {}
    for ep in linked_express_rows:
        if ep.event_id and ep.event_id not in express_by_event:
            express_by_event[ep.event_id] = ep

    # Layer 1: Top 2-3 Headlines
    headlines = [
        _serialize_brief_event(
            e,
            express_by_event=express_by_event,
            prev_event_ids=prev_event_ids,
            profile=spec.id,
            prior_context=prior_map.get(e.id),
        )
        for e in headline_events
    ]

    # Layer 2: Multi-item Storylines
    storylines = _build_storylines(
        themes,
        express_by_event=express_by_event,
        prev_event_ids=prev_event_ids,
        profile=spec.id,
        prior_map=prior_map,
    )

    # Layer 3: Categorized Quick Scan
    quick_scan: list[dict[str, Any]] = []
    for grp_key, grp_label, _ in QUICK_SCAN_GROUPS:
        grp_items = [
            _serialize_brief_event(
                e,
                express_by_event=express_by_event,
                prev_event_ids=prev_event_ids,
                profile=spec.id,
                prior_context=prior_map.get(e.id),
            )
            for e in groups[grp_key]
        ]
        if grp_items:
            quick_scan.append(
                {
                    "group_key": grp_key,
                    "group_label": grp_label,
                    "count": len(grp_items),
                    "new_count": sum(1 for it in grp_items if it["is_new"]),
                    "items": grp_items,
                }
            )

    added_ids = [eid for eid in retained_ids if prev_event_ids and eid not in prev_event_ids]
    deep_reads_count = sum(
        1 for e in events if e.deep_article_json or e.deep_brief_json or e.importance_score >= 60
    )
    now_cst = ref_now.astimezone(CST)

    return {
        "brief_date": target_day.isoformat(),
        "round_slot": round_slot,
        "round_label": round_label,
        "profile": spec.to_public_dict(),
        "available_profiles": list_profiles(),
        "updated_at": ref_now.isoformat(),
        "next_round_label": _next_round_label(now_cst, target_day),
        "has_baseline_round": bool(prev_event_ids),
        "stats": {
            "clues_scanned": raw_clues + express_clues,
            "raw_clues": raw_clues,
            "express_clues": express_clues,
            "retained_count": len(retained_ids),
            "headline_count": len(headlines),
            "storyline_count": len(storylines),
            "quick_scan_count": sum(g["count"] for g in quick_scan),
            "deep_reads_count": deep_reads_count,
            "express_linked_count": len([eid for eid in retained_ids if eid in express_by_event]),
            "added_count": len(added_ids),
            "added_headlines": sum(1 for h in headlines if h["is_new"]),
            "added_storylines": sum(1 for sl in storylines if sl["is_new"]),
            "added_quick_scan": sum(g["new_count"] for g in quick_scan),
        },
        "headlines": headlines,
        "storylines": storylines,
        "quick_scan": quick_scan,
        "event_ids": retained_ids,
        "express_ids": [express_by_event[eid].id for eid in retained_ids if eid in express_by_event],
        "added_event_ids": added_ids,
    }


def ensure_intraday_snapshots(db: Session, target_day: date | None = None, now: datetime | None = None) -> list[DailyBriefSnapshot]:
    """Ensure completed intra-day round snapshots (08:00 / 16:00 / 21:00 CST) exist for target_day."""
    ref_now = ensure_utc(now) or utc_now()
    now_cst = ref_now.astimezone(CST)
    day = target_day or now_cst.date()
    date_str = day.isoformat()

    existing_map = {
        row.round_slot: row
        for row in db.scalars(select(DailyBriefSnapshot).where(DailyBriefSnapshot.brief_date == date_str)).all()
    }

    snapshots: list[DailyBriefSnapshot] = []
    prev_ids: set[str] = set()
    changed = False

    for slot, label, cutoff_hour in ROUND_SLOTS:
        is_due = (day < now_cst.date()) or (day == now_cst.date() and now_cst.hour >= cutoff_hour)
        if not is_due:
            continue
        snap = existing_map.get(slot)
        if snap is None:
            payload = build_round_brief_payload(
                db,
                target_day=day,
                end_hour_cst=cutoff_hour,
                round_slot=slot,
                round_label=label,
                prev_event_ids=prev_ids,
                now=ref_now,
            )
            if payload["stats"]["retained_count"] == 0 and day == now_cst.date():
                continue
            snap = DailyBriefSnapshot(
                brief_date=date_str,
                round_slot=slot,
                round_label=label,
                payload_json=payload,
                event_ids_json=payload["event_ids"],
                express_ids_json=payload["express_ids"],
                added_count=payload["stats"]["added_count"],
                total_count=payload["stats"]["retained_count"],
                created_at=ref_now,
                updated_at=ref_now,
            )
            db.add(snap)
            changed = True
        snapshots.append(snap)
        prev_ids.update(str(x) for x in (snap.event_ids_json or []))

    if changed:
        db.commit()
    return snapshots
