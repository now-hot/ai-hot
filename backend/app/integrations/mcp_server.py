from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import ensure_utc, utc_now
from app.models import Event, EventItem, ExpressPost, RawItem, Source
from app.pipeline.digest import CATEGORY_LABELS, CREDIBILITY_LABELS, brief_events_query
from app.pipeline.express_classifier import EXPRESS_CATEGORY_LABELS
from app.pipeline.history_context import build_prior_context_map, find_prior_context
from app.pipeline.intraday_brief import collapse_same_repo_releases
from app.pipeline.profiles import build_event_profile_view, get_profile, rank_events_for_profile
from app.pipeline.quota import load_editorial_quota
from app.pipeline.topic_tracker import build_topic_dossier, list_curated_tracks_summary

SUPPORTED_PROTOCOL_VERSIONS = {"2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"}
MAX_TEXT_BUDGET = 15_000
MAX_RESOURCE_LINKS = 15

# Strictly compliant with files-glean src/lib/mcp-client.ts safeSchema():
# - JSON Schema 2020-12 without pattern / patternProperties / $id / $dynamicRef
# - annotations.readOnlyHint = true, destructiveHint = false
MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_today_brief",
        "title": "获取今日 AI 行业情报简报",
        "description": (
            "按重要度获取 AI HOT 最近时间窗口内更新的新闻事件、可信度分级、摘要与原始来源链接。"
            "适用于在知拾 AI 对话中快速了解今日 AI 行业动态或基于一手事实撰写内容。"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "hours": {
                    "type": "integer",
                    "description": "统计时间窗口（小时），默认 24，范围 4 到 168。",
                    "minimum": 4,
                    "maximum": 168,
                },
                "limit": {
                    "type": "integer",
                    "description": "返回事件数量上限，默认 8，最多 15。",
                    "minimum": 1,
                    "maximum": 15,
                },
                "category": {
                    "type": "string",
                    "description": "可选分类过滤。",
                    "enum": [
                        "model_release",
                        "ai_coding",
                        "agent",
                        "opensource",
                        "research",
                        "product",
                        "funding",
                        "policy",
                        "industry",
                    ],
                },
                "profile": {
                    "type": "string",
                    "description": "读者档案视角：news（新闻速览，默认）、creator（创作者选题钩子/角度/争议）、research（研究工程细节与论文仓库）。",
                    "enum": ["news", "creator", "research"],
                },
                "lang": {
                    "type": "string",
                    "description": "输出语言：zh（中文，默认）、en（英文原文）、bilingual（中英双语）。",
                    "enum": ["zh", "en", "bilingual"],
                },
                "include_history": {
                    "type": "boolean",
                    "description": "是否附带近 30 天历史前情脉络，默认 true。",
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "search_events",
        "title": "检索 AI 行业聚合事件",
        "description": (
            "按关键词、公司或模型实体（如 OpenAI、Anthropic、Claude、DeepSeek、Qwen）、分类或可信度"
            "搜索 AI HOT 聚合事件卡片并返回原始出处。"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索关键词，匹配事件标题、中文标题和摘要。",
                    "maxLength": 160,
                },
                "entity": {
                    "type": "string",
                    "description": "过滤特定公司或模型实体名称，例如 OpenAI、Anthropic、DeepSeek、Claude、Qwen。",
                    "maxLength": 64,
                },
                "category": {
                    "type": "string",
                    "description": "可选分类过滤。",
                    "enum": [
                        "model_release",
                        "ai_coding",
                        "agent",
                        "opensource",
                        "research",
                        "product",
                        "funding",
                        "policy",
                        "industry",
                    ],
                },
                "credibility": {
                    "type": "string",
                    "description": "可选可信度级别过滤。",
                    "enum": [
                        "official_confirmed",
                        "code_verified",
                        "multi_source",
                        "community_buzz",
                        "unverified",
                    ],
                },
                "hours": {
                    "type": "integer",
                    "description": "回溯时间范围（小时），默认 168（7 天），最大 720。",
                    "minimum": 1,
                    "maximum": 720,
                },
                "limit": {
                    "type": "integer",
                    "description": "返回事件数量上限，默认 8，最多 15。",
                    "minimum": 1,
                    "maximum": 15,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "get_event_detail",
        "title": "查看单个 AI 事件完整时间线",
        "description": (
            "根据 event_id 或 slug 获取单个事件的完整多源追踪时间线、官方事实、社区反馈、AI 分析与所有原文链接。"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["event_id"],
            "properties": {
                "event_id": {
                    "type": "string",
                    "description": "事件的 UUID 或 slug（可从 get_today_brief 或 search_events 返回结果中获取）。",
                    "minLength": 2,
                    "maxLength": 200,
                },
                "profile": {
                    "type": "string",
                    "description": "读者档案视角：news / creator / research。",
                    "enum": ["news", "creator", "research"],
                },
                "lang": {
                    "type": "string",
                    "description": "输出语言：zh / en / bilingual。",
                    "enum": ["zh", "en", "bilingual"],
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "get_entity_timeline",
        "title": "查询公司或模型演进时间线",
        "description": (
            "按时间倒序获取指定 AI 公司、模型或工具（如 OpenAI、Anthropic、DeepSeek、Claude Code、Qwen）的近期演进动态。"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["entity"],
            "properties": {
                "entity": {
                    "type": "string",
                    "description": "实体名称，如 OpenAI、Anthropic、Google、DeepSeek、Qwen、Claude、Codex。",
                    "minLength": 1,
                    "maxLength": 64,
                },
                "days": {
                    "type": "integer",
                    "description": "回溯天数，默认 14，范围 1 到 90。",
                    "minimum": 1,
                    "maximum": 90,
                },
                "limit": {
                    "type": "integer",
                    "description": "返回条数上限，默认 10，最多 15。",
                    "minimum": 1,
                    "maximum": 15,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "get_community_discourse",
        "title": "获取 AI 社区观点帖与开发者热评",
        "description": (
            "获取 Hacker News（含高赞评论）、Lobste.rs、Dev.to、smol.ai AINews、Reddit 等社区关于 AI 的观点帖与开发者实测反馈。"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "query": {
                    "type": "string",
                    "description": "可选关键词或实体过滤，如 Claude、DeepSeek、MCP。",
                    "maxLength": 120,
                },
                "days": {
                    "type": "integer",
                    "description": "回溯天数，默认 7，范围 1 到 30。",
                    "minimum": 1,
                    "maximum": 30,
                },
                "limit": {
                    "type": "integer",
                    "description": "返回帖子上限，默认 8，最多 15。",
                    "minimum": 1,
                    "maximum": 15,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "list_sources_health",
        "title": "查看 AI 情报信源覆盖与健康状态",
        "description": "返回 AI HOT 当前监控的信息源列表、抓取总数、最近成功时间与异常状态。",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "enabled_only": {
                    "type": "boolean",
                    "description": "是否仅返回已启用的信息源，默认 true。",
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "get_ai_express",
        "title": "查询 AI 速递（监测账号一手动态）",
        "description": (
            "获取 AI HOT 持续监测的全球 AI 公司、创始人、研究员、开发者与核心博主的一手中文速递、转发传播热度及原始出处链接。"
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "query": {
                    "type": "string",
                    "description": "可选关键词、账号名或实体过滤，如 Anthropic、OpenAI、karpathy、MCP。",
                    "maxLength": 120,
                },
                "role": {
                    "type": "string",
                    "description": "可选账号身份过滤。",
                    "enum": ["all", "company", "founder", "researcher", "developer", "blogger", "investor", "cn_creator"],
                },
                "category": {
                    "type": "string",
                    "description": "可选速递 10 大分类过滤。",
                    "enum": [
                        "opinion",
                        "research_eval",
                        "product_launch",
                        "tutorial",
                        "safety_policy",
                        "new_model",
                        "business",
                        "enterprise",
                        "funding",
                        "compute_chip",
                    ],
                },
                "hours": {
                    "type": "integer",
                    "description": "回溯时间窗口（小时），默认 48，范围 1 到 336。",
                    "minimum": 1,
                    "maximum": 336,
                },
                "limit": {
                    "type": "integer",
                    "description": "返回条数上限，默认 10，最多 20。",
                    "minimum": 1,
                    "maximum": 20,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "list_topic_tracks",
        "title": "获取 AI 行业六大核心赛道与热点实体目录（Stage 1 发现）",
        "description": "按行业赛道查看近 30 天事件动量、一手速递数与热点实体列表，便于分阶段钻取专题档案。",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "days": {
                    "type": "integer",
                    "description": "统计天数，默认 30，范围 7 到 90。",
                    "minimum": 7,
                    "maximum": 90,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "get_topic_dossier",
        "title": "钻取单个行业赛道或实体纵向档案（Stage 2 深读）",
        "description": "按赛道 slug（如 agent-coding、frontier-models）或实体名（如 Anthropic、DeepSeek）获取纵向时间线、一手速递与开源仓库。",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["topic_key"],
            "properties": {
                "topic_key": {
                    "type": "string",
                    "description": "赛道 slug 或实体名称（可从 list_topic_tracks 获取）。",
                    "minLength": 1,
                    "maxLength": 120,
                },
                "days": {
                    "type": "integer",
                    "description": "回溯天数，默认 30，范围 7 到 90。",
                    "minimum": 7,
                    "maximum": 90,
                },
                "limit": {
                    "type": "integer",
                    "description": "返回事件上限，默认 10，最多 20。",
                    "minimum": 1,
                    "maximum": 20,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]


def _is_safe_https_link(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        return (
            parts.scheme == "https"
            and bool(host)
            and host not in ("localhost", "127.0.0.1")
            and not host.endswith(".local")
            and not host.endswith(".localhost")
            and len(url) <= 2048
        )
    except Exception:
        return False


def _format_event_summary_dict(ev: Event, *, lang: str = "zh") -> dict[str, Any]:
    last_ts = ensure_utc(ev.last_activity_at)
    title_zh = ev.title_zh or ev.title
    title_en = ev.title
    sum_zh = (ev.summary_zh or ev.summary or "")[:400]
    sum_en = (ev.summary or "")[:400]
    display_title = title_en if lang == "en" else (f"{title_zh} / {title_en}" if lang == "bilingual" and title_zh != title_en else title_zh)
    display_summary = sum_en if lang == "en" else sum_zh
    return {
        "id": ev.id,
        "slug": ev.slug,
        "title": display_title,
        "title_zh": title_zh,
        "title_en": title_en,
        "original_title": title_en,
        "summary": display_summary,
        "summary_zh": sum_zh,
        "summary_en": sum_en,
        "category": ev.category,
        "credibility_status": ev.credibility_status,
        "importance_score": ev.importance_score,
        "heat_score": ev.heat_score,
        "source_count": ev.source_count,
        "entities": list(ev.entities_json or []),
        "primary_url": ev.primary_url,
        "last_activity_at": last_ts.isoformat() if last_ts else None,
        "ai_analysis": ev.ai_analysis_json,
    }


def _pack_tool_response(
    markdown_text: str,
    structured: dict[str, Any],
    links: list[tuple[str, str]],
) -> dict[str, Any]:
    trimmed_text = markdown_text[:MAX_TEXT_BUDGET]
    content: list[dict[str, Any]] = [{"type": "text", "text": trimmed_text}]

    seen_urls: set[str] = set()
    link_chars = 0
    for title, url in links:
        if len(seen_urls) >= MAX_RESOURCE_LINKS:
            break
        if not url or url in seen_urls or not _is_safe_https_link(url):
            continue
        clean_title = " ".join((title or url).split())[:140]
        if link_chars + len(clean_title) + len(url) > 3500:
            break
        seen_urls.add(url)
        link_chars += len(clean_title) + len(url)
        content.append({
            "type": "resource_link",
            "uri": url,
            "name": clean_title,
            "title": clean_title,
        })

    return {
        "content": content,
        "structuredContent": structured,
        "isError": False,
    }


def _tool_get_today_brief(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    hours = max(4, min(168, int(args.get("hours", 24))))
    limit = max(1, min(15, int(args.get("limit", 8))))
    category = args.get("category")
    profile = str(args.get("profile") or "news").strip().lower()
    lang = str(args.get("lang") or "zh").strip().lower()
    include_history = bool(args.get("include_history", True))

    now = utc_now()
    stmt = brief_events_query(now, hours, max(limit * 3, 30), with_sources=True)
    if category:
        stmt = stmt.where(Event.category == category)

    pool = collapse_same_repo_releases(list(db.scalars(stmt).all()))
    events = rank_events_for_profile(
        pool,
        profile,
        limit=limit,
        strict_quota=True,
        quota_overrides=load_editorial_quota(db),
    )
    prior_map = (
        build_prior_context_map(db, events, lookback_days=30, limit_per_event=2, as_of=now)
        if (include_history and events)
        else {}
    )
    spec = get_profile(profile)

    lines = [
        f"# AI HOT 情报简报 · {spec.label_zh}（最近 {hours} 小时，共 {len(events)} 起重点事件）",
        "",
    ]
    links: list[tuple[str, str]] = []
    structured_events = []

    for idx, ev in enumerate(events, start=1):
        prior = prior_map.get(ev.id) or []
        pview = build_event_profile_view(ev, spec.id, prior_context=prior)
        d = _format_event_summary_dict(ev, lang=lang)
        d["prior_context"] = prior
        d["profile_view"] = pview
        structured_events.append(d)
        cred = CREDIBILITY_LABELS.get(ev.credibility_status, ev.credibility_status)
        cat = CATEGORY_LABELS.get(ev.category, ev.category)
        lines.append(f"{idx}. **{d['title']}** (`{cat}` / `{cred}` / 重要度 {ev.importance_score:.0f} / ID: `{ev.id}`)")
        if d["summary"]:
            lines.append(f"   - 事实摘要：{d['summary']}")
        if lang == "bilingual" and d["summary_en"] and d["summary_en"] != d["summary_zh"]:
            lines.append(f"   - EN Summary: {d['summary_en']}")
        if spec.id == "creator" and pview.get("topic_hook"):
            lines.append(f"   - 选题钩子：{pview['topic_hook']}")
            if pview.get("angles"):
                lines.append(f"   - 切入角度：{' ｜ '.join(pview['angles'][:2])}")
        elif spec.id == "research" and pview.get("technical_details"):
            lines.append(f"   - 技术细节：{pview['technical_details'][0]}")
        if prior:
            lines.append("   - 近 30 天前情：" + "；".join(f"{p['date']} {p['title'][:45]}" for p in prior[:2]))
        if ev.ai_analysis_json and ev.ai_analysis_json.get("core_change"):
            lines.append(f"   - AI 解读：{ev.ai_analysis_json['core_change']}")
        lines.append(f"   - 实体：{', '.join(d['entities']) or 'AI'} ｜ 来源数：{ev.source_count} ｜ 原文：{ev.primary_url}")
        links.append((d["title"], ev.primary_url))

    if not events:
        lines.append(f"最近 {hours} 小时暂无符合条件的新闻事件。")

    return _pack_tool_response(
        "\n".join(lines),
        {
            "window_hours": hours,
            "profile": spec.id,
            "lang": lang,
            "count": len(structured_events),
            "events": structured_events,
        },
        links,
    )


def _tool_search_events(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    entity = str(args.get("entity") or "").strip()
    category = args.get("category")
    credibility = args.get("credibility")
    hours = max(1, min(720, int(args.get("hours", 168))))
    limit = max(1, min(15, int(args.get("limit", 8))))

    now = utc_now()
    stmt = select(Event).where(Event.last_activity_at.between(now - timedelta(hours=hours), now))

    if category:
        stmt = stmt.where(Event.category == category)
    if credibility:
        stmt = stmt.where(Event.credibility_status == credibility)
    if query:
        pattern = f"%{query}%"
        stmt = stmt.where(
            or_(
                Event.title.ilike(pattern),
                Event.title_zh.ilike(pattern),
                Event.summary.ilike(pattern),
                Event.summary_zh.ilike(pattern),
            )
        )

    candidates = db.scalars(stmt.order_by(Event.importance_score.desc(), Event.last_activity_at.desc()).limit(60)).all()
    if entity:
        ent_lower = entity.lower()
        events = [
            ev
            for ev in candidates
            if any(ent_lower in str(e).lower() for e in (ev.entities_json or []))
            or ent_lower in ev.title.lower()
            or (ev.title_zh and ent_lower in ev.title_zh.lower())
        ][:limit]
    else:
        events = candidates[:limit]

    lines = [f"# AI HOT 事件检索结果（匹配 {len(events)} 起）", ""]
    links: list[tuple[str, str]] = []
    structured_events = []
    for idx, ev in enumerate(events, start=1):
        d = _format_event_summary_dict(ev)
        structured_events.append(d)
        cred = CREDIBILITY_LABELS.get(ev.credibility_status, ev.credibility_status)
        lines.append(f"{idx}. **{d['title']}** (`{cred}` / ID: `{ev.id}`)")
        lines.append(f"   - 摘要：{d['summary']}")
        lines.append(f"   - 来源：{ev.primary_url}")
        links.append((d["title"], ev.primary_url))

    if not events:
        lines.append("未找到匹配的事件。")

    return _pack_tool_response(
        "\n".join(lines),
        {"query": query, "entity": entity, "count": len(structured_events), "events": structured_events},
        links,
    )


def _tool_get_event_detail(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    event_key = str(args.get("event_id") or "").strip()
    if not event_key:
        return {"content": [{"type": "text", "text": "缺少 event_id 参数"}], "isError": True}
    profile = str(args.get("profile") or "news").strip().lower()
    lang = str(args.get("lang") or "zh").strip().lower()

    ev = db.scalar(
        select(Event)
        .where(or_(Event.id == event_key, Event.slug == event_key))
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if ev is None:
        return {"content": [{"type": "text", "text": f"未找到事件: {event_key}"}], "isError": True}

    d = _format_event_summary_dict(ev, lang=lang)
    prior_context = find_prior_context(db, ev, lookback_days=30, limit=3)
    profile_view = build_event_profile_view(ev, profile, prior_context=prior_context)
    d["prior_context"] = prior_context
    d["profile_view"] = profile_view
    timeline = []
    links: list[tuple[str, str]] = [(d["title"], ev.primary_url)]
    lines = [
        f"# {d['title']}",
        f"- 原标题：{ev.title}",
        f"- 可信度：{CREDIBILITY_LABELS.get(ev.credibility_status, ev.credibility_status)} ｜ 重要度：{ev.importance_score:.0f} ｜ 热度：{ev.heat_score:.0f}",
        f"- 关联实体：{', '.join(d['entities']) or '无'}",
        "",
        "## 事实概览",
        d["summary"] or "暂无",
        "",
    ]
    if profile == "creator" and profile_view.get("topic_hook"):
        lines.extend([
            "## 创作者选题视角",
            f"- 选题钩子：{profile_view['topic_hook']}",
            f"- 切入角度：{' ｜ '.join(profile_view.get('angles') or [])}",
            f"- 争议讨论点：{'；'.join(profile_view.get('controversy_points') or [])}",
            "",
        ])
    elif profile == "research":
        lines.extend([
            "## 研究工程视角",
            f"- 背景：{profile_view.get('background', '')}",
            f"- 技术细节：{'；'.join(profile_view.get('technical_details') or [])}",
            "",
        ])
    if prior_context:
        lines.append("## 近 30 天前情脉络")
        for p in prior_context:
            lines.append(f"- [{p['date']} · {p.get('relation_label', '前情')}] {p['title']}")
        lines.append("")

    if ev.ai_analysis_json:
        ai = ev.ai_analysis_json
        lines.extend([
            "## AI 结构化分析",
            f"- 核心变化：{ai.get('core_change', '')}",
            f"- 行业影响：{ai.get('industry_impact', '')}",
            f"- 开发者影响：{ai.get('developer_impact', '')}",
            f"- 后续观察：{ai.get('watch_next', '')}",
            "",
        ])

    lines.append("## 多源追踪时间线")
    for link in ev.item_links:
        ri = link.raw_item
        sname = ri.source.name if ri.source else link.role
        pub = ensure_utc(ri.published_at)
        pub_iso = pub.isoformat() if pub else ""
        ri_title = ri.title if lang == "en" else (ri.title_zh or ri.title)
        ri_excerpt = ri.excerpt if lang == "en" else (ri.excerpt_zh or ri.excerpt)
        timeline.append({
            "role": link.role,
            "source_name": sname,
            "title": ri_title,
            "title_en": ri.title,
            "title_zh": ri.title_zh,
            "excerpt": ri_excerpt,
            "excerpt_en": ri.excerpt,
            "excerpt_zh": ri.excerpt_zh,
            "url": ri.canonical_url,
            "published_at": pub_iso,
        })
        lines.append(f"- [{link.role}] {sname} ({pub_iso}): {ri_title} — {ri.canonical_url}")
        if ri_excerpt:
            lines.append(f"  摘录: {ri_excerpt[:220]}")
        links.append((f"{sname}: {ri_title}", ri.canonical_url))

    d["timeline"] = timeline
    return _pack_tool_response("\n".join(lines), d, links)


def _tool_get_entity_timeline(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    entity = str(args.get("entity") or "").strip()
    if not entity:
        return {"content": [{"type": "text", "text": "缺少 entity 参数"}], "isError": True}
    days = max(1, min(90, int(args.get("days", 14))))
    limit = max(1, min(15, int(args.get("limit", 10))))

    now = utc_now()
    candidates = (
        db.scalars(
            select(Event)
            .where(Event.last_activity_at.between(now - timedelta(days=days), now))
            .order_by(Event.last_activity_at.desc())
            .limit(120)
        )
        .all()
    )
    ent_lower = entity.lower()
    matched = [
        ev
        for ev in candidates
        if any(ent_lower in str(e).lower() for e in (ev.entities_json or []))
        or ent_lower in ev.title.lower()
    ][:limit]

    lines = [f"# {entity} 最近 {days} 天动态时间线（共 {len(matched)} 起）", ""]
    links: list[tuple[str, str]] = []
    items_out = []
    for ev in matched:
        d = _format_event_summary_dict(ev)
        items_out.append(d)
        date_tag = (d["last_activity_at"] or "")[:10]
        lines.append(f"- **{date_tag}** [{CREDIBILITY_LABELS.get(ev.credibility_status, ev.credibility_status)}] **{d['title']}** (ID: `{ev.id}`)")
        if d["summary"]:
            lines.append(f"  {d['summary'][:200]}")
        links.append((d["title"], ev.primary_url))

    if not matched:
        lines.append(f"近 {days} 天内未检索到关于 {entity} 的事件。")

    return _pack_tool_response(
        "\n".join(lines),
        {"entity": entity, "days": days, "count": len(items_out), "events": items_out},
        links,
    )


def _tool_get_community_discourse(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip().lower()
    days = max(1, min(30, int(args.get("days", 7))))
    limit = max(1, min(15, int(args.get("limit", 8))))

    now = utc_now()
    rows = (
        db.scalars(
            select(RawItem)
            .where(RawItem.content_kind == "discourse", RawItem.published_at.between(now - timedelta(days=days), now))
            .options(selectinload(RawItem.source))
            .order_by(RawItem.published_at.desc())
            .limit(100)
        )
        .all()
    )
    if query:
        rows = [
            r
            for r in rows
            if query in r.title.lower()
            or query in (r.title_zh or "").lower()
            or query in (r.excerpt or "").lower()
            or query in (r.excerpt_zh or "").lower()
            or any(query in str(e).lower() for e in (r.entities_json or []))
        ]
    rows.sort(
        key=lambda r: int((r.raw_metrics_json or {}).get("points") or 0) + int((r.raw_metrics_json or {}).get("num_comments") or 0) * 2,
        reverse=True,
    )
    selected = rows[:limit]

    lines = [f"# AI 社区观点帖与开发者热评（最近 {days} 天，共 {len(selected)} 条）", ""]
    links: list[tuple[str, str]] = []
    structured_posts = []
    for idx, r in enumerate(selected, start=1):
        sname = r.source.name if r.source else "社区"
        metrics = dict(r.raw_metrics_json or {})
        url = r.discussion_url or r.canonical_url
        top_comments = metrics.get("top_comments") or []
        d_title = r.title_zh or r.title
        d_excerpt = r.excerpt_zh or r.excerpt
        structured_posts.append({
            "title": d_title,
            "title_en": r.title,
            "title_zh": r.title_zh,
            "source": sname,
            "url": url,
            "points": metrics.get("points"),
            "num_comments": metrics.get("num_comments"),
            "excerpt": d_excerpt,
            "excerpt_en": r.excerpt,
            "excerpt_zh": r.excerpt_zh,
            "top_comments": top_comments,
        })
        lines.append(f"{idx}. **[{sname}] {d_title}** ({metrics.get('points', 0)} 赞 · {metrics.get('num_comments', 0)} 评)")
        if d_excerpt:
            lines.append(f"   - 观点摘要：{d_excerpt[:260]}")
        for c in top_comments[:2]:
            c_txt = c.get("text_zh") or c.get("text") or ""
            lines.append(f"   - 开发者评论 @{c.get('author')}: {c_txt[:180]}")
        lines.append(f"   - 讨论链接：{url}")
        links.append((f"{sname}: {d_title}", url))

    if not selected:
        lines.append("当前筛选条件下暂无社区观点帖。")

    return _pack_tool_response(
        "\n".join(lines),
        {"days": days, "count": len(structured_posts), "posts": structured_posts},
        links,
    )


def _tool_list_sources_health(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    enabled_only = bool(args.get("enabled_only", True))
    stmt = select(Source).order_by(Source.priority.desc(), Source.name.asc())
    if enabled_only:
        stmt = stmt.where(Source.enabled.is_(True))
    sources = db.scalars(stmt).all()

    healthy = sum(1 for s in sources if s.consecutive_failures == 0 and s.last_success_at is not None)
    failing = sum(1 for s in sources if s.consecutive_failures > 0)

    lines = [
        f"# AI HOT 信源健康概览（共 {len(sources)} 个 ｜ 正常 {healthy} ｜ 异常 {failing}）",
        "",
    ]
    rows = []
    for s in sources:
        status_label = "error" if s.consecutive_failures > 0 else ("ok" if s.last_success_at else "pending")
        last_ok = ensure_utc(s.last_success_at)
        rows.append({
            "slug": s.slug,
            "name": s.name,
            "type": s.source_type,
            "group": s.group_name,
            "status": status_label,
            "total_items": s.total_items,
            "last_success_at": last_ok.isoformat() if last_ok else None,
            "last_error": None if settings.aihot_public_mode else s.last_error,
        })
        lines.append(f"- **{s.name}** (`{s.source_type}` / `{status_label}`) — 累计 {s.total_items} 条")

    return _pack_tool_response(
        "\n".join(lines),
        {"total": len(sources), "healthy": healthy, "failing": failing, "sources": rows},
        [],
    )


def _tool_get_ai_express(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip().lower()
    role = str(args.get("role") or "all").strip()
    category = str(args.get("category") or "").strip()
    hours = max(1, min(336, int(args.get("hours", 48))))
    limit = max(1, min(20, int(args.get("limit", 10))))

    now = utc_now()
    stmt = (
        select(ExpressPost)
        .where(
            ExpressPost.is_ai_relevant.is_(True),
            ExpressPost.published_at.between(now - timedelta(hours=hours), now),
        )
        .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
    )
    if role and role != "all":
        stmt = stmt.where(ExpressPost.author_role == role)
    if category and category in EXPRESS_CATEGORY_LABELS:
        stmt = stmt.where(ExpressPost.express_category == category)

    candidates = db.scalars(stmt.limit(120)).all()
    if query:
        candidates = [
            p
            for p in candidates
            if query in p.author_handle.lower()
            or query in p.author_name.lower()
            or query in (p.original_text or "").lower()
            or query in (p.translated_text or "").lower()
            or any(query in str(e).lower() for e in (p.entities_json or []))
        ]
    selected = candidates[:limit]

    lines = [f"# AI 速递一手监测动态（最近 {hours} 小时，共 {len(selected)} 条）", ""]
    links: list[tuple[str, str]] = []
    structured_posts = []
    for idx, p in enumerate(selected, start=1):
        cat_label = EXPRESS_CATEGORY_LABELS.get(p.express_category, "观点访谈")
        pub_iso = (ensure_utc(p.published_at) or now).isoformat()
        text_zh = (p.translated_text or p.original_text or "")[:320]
        structured_posts.append({
            "id": p.id,
            "platform": p.platform,
            "author_handle": p.author_handle,
            "author_name": p.author_name,
            "author_role": p.author_role,
            "is_official": p.is_official,
            "category": p.express_category,
            "category_label": cat_label,
            "text_zh": text_zh,
            "original_text": (p.original_text or "")[:600],
            "repost_accounts_count": p.repost_accounts_count,
            "event_id": p.event_id,
            "url": p.canonical_url,
            "published_at": pub_iso,
        })
        repost_tag = f" · {p.repost_accounts_count} 位监测账号共转" if p.repost_accounts_count else ""
        lines.append(f"{idx}. **{p.author_name} (@{p.author_handle})** [`{cat_label}`{repost_tag}]")
        lines.append(f"   - 速递内容：{text_zh}")
        lines.append(f"   - 原帖出处：{p.canonical_url}" + (f" ｜ 关联事件 ID: `{p.event_id}`" if p.event_id else ""))
        links.append((f"{p.author_name}: {text_zh[:60]}", p.canonical_url))

    if not selected:
        lines.append("当前时间与筛选条件下暂无匹配的 AI 速递。")

    return _pack_tool_response(
        "\n".join(lines),
        {"hours": hours, "count": len(structured_posts), "posts": structured_posts},
        links,
    )


def _tool_list_topic_tracks(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    days = max(7, min(90, int(args.get("days", 30))))
    tracks, _exp_counts, _ins_counts = list_curated_tracks_summary(db, days=days)
    lines = [f"# AI 行业六大核心赛道（近 {days} 天）", ""]
    for t in tracks:
        lines.append(
            f"- **{t['title']}** (`{t['slug']}`) — {t['event_count']} 起事件 · {t['express_count']} 条速递 · "
            f"7日动量 {t['momentum_pct']:+d}% · 关键主体：{', '.join((t.get('key_entities') or [])[:5])}"
        )
    return _pack_tool_response("\n".join(lines), {"window_days": days, "tracks": tracks}, [])


def _tool_get_topic_dossier(db: Session, args: dict[str, Any]) -> dict[str, Any]:
    key = str(args.get("topic_key") or "").strip()
    if not key:
        return {"content": [{"type": "text", "text": "缺少 topic_key 参数"}], "isError": True}
    days = max(7, min(90, int(args.get("days", 30))))
    limit = max(1, min(20, int(args.get("limit", 10))))
    dossier = build_topic_dossier(db, key, days=days, limit=limit)
    if not dossier:
        return {"content": [{"type": "text", "text": f"未找到专题或实体: {key}"}], "isError": True}
    events = dossier.get("events") or []
    lines = [
        f"# {dossier['title']} · 纵向情报档案（近 {days} 天）",
        dossier.get("subtitle") or "",
        "",
        f"共 {len(events)} 起重点事件，{len(dossier.get('express_posts') or [])} 条一手速递。",
        "",
    ]
    links: list[tuple[str, str]] = []
    for idx, ev in enumerate(events[:limit], start=1):
        t = ev.get("title_zh") or ev.get("title") or ""
        lines.append(f"{idx}. **{t}** (ID: `{ev.get('id')}`)")
        if ev.get("primary_url"):
            links.append((t, str(ev["primary_url"])))
    return _pack_tool_response("\n".join(lines), dossier, links)


def verify_mcp_bearer(authorization: str | None) -> bool:
    expected = settings.aihot_mcp_token.strip()
    if not expected:
        return not (settings.aihot_public_mode or settings.aihot_admin_origin)
    if not authorization or not authorization.startswith("Bearer "):
        return False
    return secrets.compare_digest(authorization[7:].strip().encode(), expected.encode())


def handle_mcp_jsonrpc(db: Session, payload: Any) -> tuple[int, dict[str, Any] | None]:
    """Process a single Streamable HTTP MCP JSON-RPC 2.0 request."""
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
        return 400, {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 request"},
        }

    req_id = payload.get("id")
    method = payload["method"]
    params = payload.get("params") or {}

    # Notifications have no id and return 202 with empty body per Streamable HTTP spec
    if req_id is None:
        if method.startswith("notifications/"):
            return 202, None
        return 202, None

    if method == "initialize":
        requested_ver = str(params.get("protocolVersion") or "2025-11-25")
        negotiated = requested_ver if requested_ver in SUPPORTED_PROTOCOL_VERSIONS else "2025-11-25"
        return 200, {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": "aihot-intelligence",
                    "version": settings.app_version,
                },
            },
        }

    if method == "ping":
        return 200, {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return 200, {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOLS},
        }

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return 200, {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Tool arguments must be an object"},
            }

        handlers = {
            "get_today_brief": _tool_get_today_brief,
            "search_events": _tool_search_events,
            "get_event_detail": _tool_get_event_detail,
            "get_entity_timeline": _tool_get_entity_timeline,
            "get_community_discourse": _tool_get_community_discourse,
            "list_sources_health": _tool_list_sources_health,
            "get_ai_express": _tool_get_ai_express,
            "list_topic_tracks": _tool_list_topic_tracks,
            "get_topic_dossier": _tool_get_topic_dossier,
        }
        fn = handlers.get(str(name))
        if fn is None:
            return 200, {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown tool: {name}"},
            }

        try:
            result = fn(db, arguments)
            return 200, {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            return 200, {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                    "isError": True,
                },
            }

    return 200, {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }
