from __future__ import annotations

import html
import re
from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import quote
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.crawler.security import UnsafeUrlError, validate_public_http_url
from app.database import ensure_utc, utc_now
from app.models import Digest, Event, EventItem, RawItem
from app.pipeline.history_context import build_prior_context_map
from app.pipeline.profiles import get_profile, rank_events_for_profile, render_profile_markdown_lines
from app.pipeline.quota import load_editorial_quota

CREDIBILITY_LABELS = {
    "official_confirmed": "官方确认",
    "code_verified": "代码/模型实锤",
    "multi_source": "多源交叉",
    "community_buzz": "社区热议",
    "unverified": "待核实",
}

CATEGORY_LABELS = {
    "model_release": "模型发布",
    "ai_coding": "AI 编程",
    "agent": "Agent / 工作流",
    "opensource": "开源生态",
    "research": "前沿论文",
    "product": "产品与 API",
    "funding": "资本动态",
    "policy": "政策与安全",
    "industry": "行业观察",
}


def build_event_markdown(event: Event) -> str:
    """Render a single event card and its verified source timeline as Markdown (ideal for archiving to files-glean)."""
    display_title = event.title_zh or event.title
    cred = CREDIBILITY_LABELS.get(event.credibility_status, event.credibility_status)
    cat = CATEGORY_LABELS.get(event.category, event.category)
    entities = "、".join(event.entities_json or []) or "AI 行业"
    last_ts = ensure_utc(event.last_activity_at)
    ts_str = last_ts.strftime("%Y-%m-%d %H:%M UTC") if last_ts else ""

    lines = [
        f"# {display_title}",
        "",
        f"- **原始标题**：{event.title}",
        f"- **分类**：{cat} ｜ **可信度**：{cred} ｜ **重要度**：{event.importance_score:.0f}/100 ｜ **热度**：{event.heat_score:.0f}/100",
        f"- **关联实体**：{entities}",
        f"- **来源数量**：{event.source_count} 个独立信息源（共 {event.item_count} 条追踪记录）",
        f"- **最近更新**：{ts_str}",
        f"- **核心原文**：{event.primary_url}",
        "",
        "## 事件概览（基于原始事实）",
        "",
        event.summary_zh or event.summary or "暂无摘要。",
        "",
    ]

    if event.ai_analysis_json:
        ai = event.ai_analysis_json
        lines.extend([
            "## AI 结构化分析（独立于原始事实）",
            "",
            f"- **核心变化**：{ai.get('core_change', '未提供')}",
            f"- **行业影响**：{ai.get('industry_impact', '未提供')}",
            f"- **开发者影响**：{ai.get('developer_impact', '未提供')}",
            f"- **后续观察**：{ai.get('watch_next', '未提供')}",
            f"- *分析模型：{ai.get('model_used', 'unknown')}*",
            "",
        ])

    if event.item_links:
        lines.extend(["## 事件追踪时间线与原始出处", ""])
        for link in event.item_links:
            ri = link.raw_item
            src_name = ri.source.name if ri.source else "未知来源"
            pub = ensure_utc(ri.published_at)
            pub_str = pub.strftime("%Y-%m-%d %H:%M UTC") if pub else ""
            lines.append(f"- **[{link.role}] {src_name}**（{pub_str}）：[{ri.title}]({ri.canonical_url})")
            if ri.excerpt:
                lines.append(f"  > {ri.excerpt[:260]}")
        lines.append("")

    lines.append("---")
    lines.append("*由 AI HOT 行业情报引擎自动生成，所有事实均附原始可追溯来源。*")
    return "\n".join(lines)


PERIOD_META = {
    "4h": ("4 小时快报", 4),
    "daily": ("每日行业简报", 24),
    "weekly": ("每周趋势回顾", 168),
}


def digest_inline(value: str) -> str:
    """Keep a feed field on one line, separate from the issue's Markdown structure."""
    text = html.escape(" ".join(value.split()), quote=False)
    return re.sub(r"([\\\[\]*_\x60|~])", r"\\\1", text)


def digest_source(name: str, url: str | None) -> str:
    label = digest_inline(name)
    if not url or re.search(r"[\s\\<>]", url):
        return label
    try:
        url = validate_public_http_url(url, allow_private=False, resolve_dns=False)
    except (UnsafeUrlError, ValueError):
        return label
    # Escaped parentheses keep the destination inside a single CommonMark link.
    destination = quote(url, safe=":/?#[]@!$&'*+,;=%")
    return f"[{label}]({destination})"


def brief_events_query(now: datetime, window_hours: int, limit: int, *, with_sources: bool = False):
    stmt = (
        select(Event)
        .where(
            Event.content_kind == "news",
            Event.last_activity_at.between(now - timedelta(hours=window_hours), now),
        )
        .order_by(Event.importance_score.desc(), Event.last_activity_at.desc(), Event.id)
        .limit(limit)
    )
    if with_sources:
        stmt = stmt.options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    return stmt


def generate_digest_markdown(
    db: Session,
    window_hours: int = 24,
    limit: int = 12,
    ai_overview: str | None = None,
    period_type: str = "daily",
    *,
    preview: bool = False,
    as_of: datetime | None = None,
    events: list[Event] | None = None,
    profile: str = "news",
    include_history: bool = True,
) -> Digest:
    now = as_of or utc_now()
    cutoff = now - timedelta(hours=window_hours)
    spec = get_profile(profile)

    if events is None:
        pool_limit = max(limit * 3, 36)
        raw_pool = list(db.scalars(brief_events_query(now, window_hours, pool_limit, with_sources=True)))
        events = rank_events_for_profile(
            raw_pool,
            spec.id,
            limit=limit,
            strict_quota=True,
            quota_overrides=load_editorial_quota(db),
        )
    else:
        events = list(events)

    prior_map = (
        build_prior_context_map(db, events, lookback_days=30, limit_per_event=2, as_of=now)
        if (include_history and events)
        else {}
    )

    discourse_items = (
        db.scalars(
            select(RawItem)
            .where(RawItem.content_kind == "discourse", RawItem.published_at.between(cutoff, now))
            .options(selectinload(RawItem.source))
            .order_by(RawItem.published_at.desc())
            .limit(30)
        )
        .all()
    )
    discourse_items.sort(
        key=lambda d: int((d.raw_metrics_json or {}).get("points") or 0) + int((d.raw_metrics_json or {}).get("num_comments") or 0) * 2,
        reverse=True,
    )
    top_discourse = discourse_items[:5]

    date_str = now.strftime("%Y-%m-%d")
    period_label = PERIOD_META.get(period_type, ("行业情报简报", window_hours))[0]
    profile_suffix = f"（{spec.label_zh}）" if spec.id != "news" else ""
    title = f"AI HOT {period_label}{profile_suffix} · {date_str}"

    entity_counter: Counter[str] = Counter()
    official_count = 0
    for ev in events:
        if ev.credibility_status in ("official_confirmed", "code_verified"):
            official_count += 1
        for ent in ev.entities_json or []:
            entity_counter[ent] += 1

    hot_entities = "、".join([f"{digest_inline(k)}({v})" for k, v in entity_counter.most_common(8)]) or "暂无"

    lines = [
        f"# {title}",
        "",
        f"> 统计窗口：最近 {window_hours} 小时 ｜ 收录核心事件：**{len(events)}** 起 ｜ 官方/代码实锤：**{official_count}** 起 ｜ 生成时间：{now.strftime('%Y-%m-%d %H:%M UTC')}",
        f"> 高频实体：{hot_entities}",
        "",
    ]

    if ai_overview:
        lines.extend([
            "## 本期趋势总览（AI 提炼）",
            "",
            ai_overview.strip(),
            "",
        ])

    lines.extend(["## 重点事件速览", ""])
    if not events:
        lines.extend([f"最近 {window_hours} 小时暂无新闻事件。", ""])
    else:
        for idx, ev in enumerate(events, start=1):
            ev_title = digest_inline(ev.title_zh or ev.title)
            cred = CREDIBILITY_LABELS.get(ev.credibility_status, ev.credibility_status)
            cat = CATEGORY_LABELS.get(ev.category, ev.category)
            ents = digest_inline(" · ".join((ev.entities_json or [])[:4])) or "AI"
            lines.append(f"### {idx}. {ev_title}")
            lines.append(
                f"- **标签**：`{cat}` ｜ **可信度**：`{cred}` ｜ **重要度**：`{ev.importance_score:.0f}` ｜ **实体**：{ents}"
            )
            if ev.title_zh and ev.title_zh != ev.title:
                lines.append(f"- **原标题**：{digest_inline(ev.title)}")
            summary = ev.summary_zh or ev.summary
            if summary:
                lines.append(f"- **事实摘要**：{digest_inline(summary)}")
            if ev.ai_analysis_json:
                ai = ev.ai_analysis_json
                if ai.get("core_change"):
                    lines.append(f"- **AI 核心变化**：{digest_inline(str(ai['core_change']))}")
                if ai.get("developer_impact"):
                    lines.append(f"- **开发者影响**：{digest_inline(str(ai['developer_impact']))}")
            sources_md = []
            seen_urls: set[str] = set()
            for link in ev.item_links:
                ri = link.raw_item
                if ri.content_kind != "news" or not cutoff <= ensure_utc(ri.published_at) <= now or ri.canonical_url in seen_urls:
                    continue
                seen_urls.add(ri.canonical_url)
                sname = ri.source.name if ri.source else link.role
                sources_md.append(digest_source(sname, ri.canonical_url))
                if len(sources_md) >= 4:
                    break
            if not ev.item_links and ev.primary_url:
                sources_md.append(digest_source("原文", ev.primary_url))
            if sources_md:
                lines.append(f"- **原始来源**：{' · '.join(sources_md)}")
            extra_lines = render_profile_markdown_lines(ev, spec.id, prior_context=prior_map.get(ev.id))
            lines.extend(extra_lines)
            lines.append("")

    if top_discourse:
        lines.extend(["## 社区观点与 AI 圈热议", ""])
        for d in top_discourse:
            sname = d.source.name if d.source else "社区"
            pts = (d.raw_metrics_json or {}).get("points")
            cmts = (d.raw_metrics_json or {}).get("num_comments")
            meta_tag = f"（{pts} 赞 · {cmts} 评）" if pts is not None else ""
            link_url = d.discussion_url or d.canonical_url
            d_title = d.title_zh or d.title
            d_excerpt = d.excerpt_zh or d.excerpt
            lines.append(f"- **{digest_inline(sname)} · {digest_source(d_title, link_url)}**{meta_tag}")
            if d_excerpt:
                lines.append(f"  > {digest_inline(d_excerpt[:220])}")
        lines.append("")

    lines.append("---")
    lines.append("*本简报由 AI HOT 自动汇总。事实摘录、社区观点与 AI 解读已明确区分，点击来源链接即可核验原文。*")

    digest = Digest(
        digest_date=date_str,
        period_type=period_type,
        window_hours=window_hours,
        title=title,
        markdown_content="\n".join(lines),
        event_ids_json=[ev.id for ev in events],
        event_count=len(events),
        ai_enhanced=bool(ai_overview),
    )
    if preview:
        digest.id = str(uuid4())
        digest.created_at = now
        return digest

    db.add(digest)
    db.commit()
    db.refresh(digest)
    return digest
