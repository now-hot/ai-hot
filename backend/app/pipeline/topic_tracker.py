from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, defer, load_only, selectinload

from app.database import ensure_utc, utc_now
from app.models import Event, EventItem, ExpressPost, RawItem, Source
from app.pipeline.deep_article import build_zero_key_deep_article
from app.pipeline.deep_reader import clean_summary_text
from app.pipeline.digest import CATEGORY_LABELS, CREDIBILITY_LABELS
from app.pipeline.express_classifier import EXPRESS_CATEGORY_LABELS
from app.pipeline.intraday_brief import (
    CST,
    _LOW_SIGNAL_NOISE_RE,
    _VERIFIED_CREDIBILITY,
    _serialize_brief_event,
    collapse_same_repo_releases,
    event_has_substantive_summary,
)
from app.seed_express_accounts import ACCOUNT_ROLE_LABELS


@dataclass(frozen=True)
class CuratedTrackSpec:
    slug: str
    title: str
    subtitle: str
    accent: str
    categories: frozenset[str]
    express_categories: frozenset[str]
    entities: frozenset[str]
    keyword_pattern: re.Pattern[str]


CURATED_TOPIC_TRACKS: tuple[CuratedTrackSpec, ...] = (
    CuratedTrackSpec(
        slug="agent-coding",
        title="Agent 与 AI 编程",
        subtitle="持续追踪 Claude Code、Codex、Cursor、MCP 与自主 Agent 工作流的演进与工程落地。",
        accent="#7c3aed",
        categories=frozenset({"ai_coding", "agent"}),
        express_categories=frozenset({"tutorial"}),
        entities=frozenset(
            {
                "Claude Code",
                "Codex",
                "Cursor",
                "MCP",
                "OpenHands",
                "OpenCode",
                "LangChain",
                "Dify",
                "Meta Muse",
                "Devin",
                "Windsurf",
                "Cline",
                "Aider",
                "Agent",
            }
        ),
        keyword_pattern=re.compile(
            r"\b(agentic|coding\s+agent|claude\s+code|codex|cursor|windsurf|mcp|model\s+context\s+protocol|"
            r"swe-?bench|openhands|opencode|langchain|langgraph|dify|computer\s+use|browser\s+use|subagent)\b|"
            r"编程助手|代码\s*agent|智能体|工作流编排|多智能体",
            re.I,
        ),
    ),
    CuratedTrackSpec(
        slug="frontier-models",
        title="前沿大模型竞赛",
        subtitle="聚焦 OpenAI、Anthropic、Google、xAI、DeepSeek、Qwen 等核心基础模型发布与能力评测。",
        accent="#2563eb",
        categories=frozenset({"model_release", "research"}),
        express_categories=frozenset({"new_model", "research_eval"}),
        entities=frozenset(
            {
                "OpenAI",
                "Anthropic",
                "Google",
                "DeepMind",
                "xAI",
                "DeepSeek",
                "Qwen",
                "GPT",
                "Claude",
                "Gemini",
                "Grok",
                "Llama",
                "Mistral",
                "GLM",
                "Kimi",
                "MiniMax",
            }
        ),
        keyword_pattern=re.compile(
            r"\b(gpt-?[456](?:\.\d+)?|o[134]-(?:mini|pro|preview)|claude[\s-]?[345](?:\.\d+)?|"
            r"gemini[\s-]?[23](?:\.\d+)?|grok[\s-]?[234]|deepseek-?[rv]\d*|qwen-?[234](?:\.\d+)?|"
            r"llama[\s-]?[34]|foundation\s+model|reasoning\s+model|frontier\s+model|benchmark|leaderboard)\b|"
            r"大模型|基础模型|推理模型|新模型|多模态模型|模型发布|跑分评测",
            re.I,
        ),
    ),
    CuratedTrackSpec(
        slug="open-inference",
        title="开源权重与本地推理",
        subtitle="追踪开放权重模型、vLLM / Ollama / llama.cpp / SGLang 推理引擎与高效微调生态。",
        accent="#0d9488",
        categories=frozenset({"opensource"}),
        express_categories=frozenset({"new_model"}),
        entities=frozenset(
            {
                "Hugging Face",
                "Ollama",
                "vLLM",
                "llama.cpp",
                "SGLang",
                "LiteLLM",
                "Unsloth",
                "DeepSeek",
                "Qwen",
                "Llama",
                "Mistral",
            }
        ),
        keyword_pattern=re.compile(
            r"\b(open[- ]?weight|open[- ]?source|hugging\s*face|vllm|ollama|llama\.cpp|sglang|"
            r"unsloth|litellm|gguf|mlx|quantization|lora|qlora|fine-?tun(?:e|ing)|apache\s*2\.0|mit\s+license)\b|"
            r"开源模型|开放权重|本地部署|推理引擎|量化|微调框架",
            re.I,
        ),
    ),
    CuratedTrackSpec(
        slug="compute-chips",
        title="算力芯片与基础设施",
        subtitle="覆盖 NVIDIA、TPU、ASIC、数据中心集群、显存互联与推理成本优化关键进展。",
        accent="#d97706",
        categories=frozenset({"infra_chips"}),
        express_categories=frozenset({"compute_chip"}),
        entities=frozenset(
            {
                "NVIDIA",
                "AMD",
                "TSMC",
                "Intel",
                "Groq",
                "Cerebras",
                "Blackwell",
                "CUDA",
                "TPU",
            }
        ),
        keyword_pattern=re.compile(
            r"\b(nvidia|blackwell|rubin|h100|h200|b200|gb200|nvlink|cuda|tensorrt|tpu|trainium|"
            r"asic|tsmc|hbm[34]?|datacenter|gigawatt|gpu\s+cluster|fp8|fp4|nvfp4|inference\s+chip|groq|cerebras)\b|"
            r"算力|芯片|显卡|数据中心|万卡集群|半导体|晶圆|光模块|推理成本",
            re.I,
        ),
    ),
    CuratedTrackSpec(
        slug="multimodal-video",
        title="多模态、图像与视频生成",
        subtitle="持续关注视频生成、图像创作、语音交互与端到端多模态模型突破。",
        accent="#db2777",
        categories=frozenset(),
        express_categories=frozenset(),
        entities=frozenset(
            {
                "Sora",
                "Veo",
                "Runway",
                "Midjourney",
                "Kling",
                "Flux",
                "ComfyUI",
                "ElevenLabs",
                "Suno",
                "Wan",
            }
        ),
        keyword_pattern=re.compile(
            r"\b(sora|veo|runway|midjourney|kling|flux|comfyui|elevenlabs|suno|udio|wan\s*2|"
            r"text-to-video|image\s+generation|video\s+generation|voice\s+mode|realtime\s+voice|"
            r"speech-to-speech|world\s+model|diffusion|multimodal|3d\s+generation|tts|asr)\b|"
            r"视频生成|图像生成|文生视频|生图|语音交互|世界模型|多模态|音频合成",
            re.I,
        ),
    ),
    CuratedTrackSpec(
        slug="industry-policy",
        title="商业化、融资与安全治理",
        subtitle="跟踪头部 AI 公司营收定价、投融资并购、企业级规模化落地与全球监管政策。",
        accent="#4f46e5",
        categories=frozenset({"funding", "policy", "industry"}),
        express_categories=frozenset({"funding", "business", "enterprise", "safety_policy"}),
        entities=frozenset({"Y Combinator", "a16z", "Sequoia", "Microsoft", "Apple", "Meta", "Amazon"}),
        keyword_pattern=re.compile(
            r"\b(raises?|funding|valuation|series\s+[a-f]|acquir(?:es|ed|ing)|acquisition|ipo|arr|revenue|"
            r"pricing|enterprise|regulation|eu\s+ai\s+act|lawsuit|copyright|antitrust|alignment|ai\s+safety|"
            r"governance|export\s+control|white\s+house)\b|"
            r"融资|估值|收购|并购|营收|定价|企业落地|监管|法案|版权|诉讼|安全治理|对齐",
            re.I,
        ),
    ),
)

TRACKS_BY_SLUG: dict[str, CuratedTrackSpec] = {t.slug: t for t in CURATED_TOPIC_TRACKS}


def matches_track_event(track: CuratedTrackSpec, ev: Event) -> bool:
    """Determine if an Event belongs to a curated industry track."""
    ev_ents = {str(e).strip().lower() for e in (ev.entities_json or []) if e}
    track_ents = {e.lower() for e in track.entities}
    text = f"{ev.title} {ev.title_zh or ''} {ev.summary or ''} {ev.summary_zh or ''}"

    # Strong category match for focused tracks
    if ev.category in track.categories:
        if track.slug != "frontier-models" or ev.category == "model_release" or (ev_ents & track_ents) or track.keyword_pattern.search(text):
            return True

    # Entity + keyword match
    if ev_ents & track_ents:
        # For broad orgs (OpenAI, Google, Meta, etc.), require topical relevance on narrower tracks
        if track.slug in ("open-inference", "industry-policy", "frontier-models"):
            if ev.category in track.categories or track.keyword_pattern.search(text):
                return True
            if track.slug == "frontier-models" and ev.category in ("model_release", "product", "research"):
                return True
        else:
            return True

    return bool(track.keyword_pattern.search(text))


def matches_track_express(track: CuratedTrackSpec, post: ExpressPost) -> bool:
    if not post.is_ai_relevant:
        return False
    p_ents = {str(e).strip().lower() for e in (post.entities_json or []) if e}
    track_ents = {e.lower() for e in track.entities}
    text = f"{post.original_text or ''} {post.translated_text or ''} {post.author_org or ''}"

    if post.express_category in track.express_categories:
        if track.slug != "agent-coding" or (p_ents & track_ents) or track.keyword_pattern.search(text):
            return True
    if p_ents & track_ents and (track.slug not in ("open-inference", "industry-policy") or track.keyword_pattern.search(text)):
        return True
    return bool(track.keyword_pattern.search(text))


def _matches_entity_event(entity_lower: str, ev: Event) -> bool:
    return any(
        entity_lower == str(e).strip().lower() or entity_lower in str(e).strip().lower()
        for e in (ev.entities_json or [])
        if e
    )


def _matches_entity_express(entity_lower: str, post: ExpressPost) -> bool:
    if any(
        entity_lower == str(e).strip().lower() or entity_lower in str(e).strip().lower()
        for e in (post.entities_json or [])
        if e
    ):
        return True
    hay = f"{post.author_name} {post.author_handle} {post.author_org}".lower()
    return entity_lower in hay


def _has_repo(ev: Event) -> str:
    if isinstance(ev.deep_brief_json, dict):
        ri = ev.deep_brief_json.get("repo_intel")
        if isinstance(ri, dict) and ri.get("repo"):
            return str(ri["repo"]).strip()
    for link in ev.item_links or []:
        if link.raw_item and isinstance(link.raw_item.raw_metrics_json, dict):
            repo = link.raw_item.raw_metrics_json.get("repo")
            if repo:
                return str(repo).strip()
    return ""


def _build_sparkline(
    events: list[Event],
    express_posts: list[ExpressPost],
    *,
    now: datetime,
    bucket_days: int = 14,
) -> list[dict[str, Any]]:
    today_cst = now.astimezone(CST).date()
    day_keys = [(today_cst - timedelta(days=offset)) for offset in range(bucket_days - 1, -1, -1)]
    ev_counts: Counter[str] = Counter()
    exp_counts: Counter[str] = Counter()

    for ev in events:
        ts = ensure_utc(ev.last_activity_at)
        if ts:
            ev_counts[ts.astimezone(CST).date().isoformat()] += 1
    for ep in express_posts:
        ts = ensure_utc(ep.published_at)
        if ts:
            exp_counts[ts.astimezone(CST).date().isoformat()] += 1

    return [
        {
            "date": d.isoformat(),
            "label": f"{d.month}/{d.day}",
            "events": ev_counts.get(d.isoformat(), 0),
            "express": exp_counts.get(d.isoformat(), 0),
        }
        for d in day_keys
    ]


def _momentum_pct(events: list[Event], *, now: datetime) -> tuple[int, int, int]:
    cut_7d = now - timedelta(days=7)
    cut_14d = now - timedelta(days=14)
    last_7d = 0
    prev_7d = 0
    for ev in events:
        ts = ensure_utc(ev.last_activity_at)
        if not ts:
            continue
        if ts >= cut_7d:
            last_7d += 1
        elif ts >= cut_14d:
            prev_7d += 1
    if prev_7d == 0:
        pct = 100 if last_7d > 0 else 0
    else:
        pct = round(((last_7d - prev_7d) / prev_7d) * 100)
    return last_7d, prev_7d, pct


def _fast_repo_event_ids(db: Session, event_ids: list[str]) -> set[str]:
    """Identify which events are linked to GitHub repos in a single lightweight indexed join."""
    if not event_ids:
        return set()
    rows = db.scalars(
        select(EventItem.event_id)
        .join(RawItem, RawItem.id == EventItem.raw_item_id)
        .join(Source, Source.id == RawItem.source_id)
        .where(
            EventItem.event_id.in_(event_ids),
            or_(
                Source.source_type.in_(("github_release", "github_trending")),
                RawItem.canonical_url.ilike("%github.com/%"),
            ),
        )
        .distinct()
    ).all()
    return {str(eid) for eid in rows if eid}


def _fast_article_event_ids(db: Session, event_ids: list[str]) -> set[str]:
    """Check which events already have a persisted deep_article_json without TOAST-loading the JSON."""
    if not event_ids:
        return set()
    rows = db.scalars(
        select(Event.id).where(Event.id.in_(event_ids), Event.deep_article_json.is_not(None))
    ).all()
    return {str(eid) for eid in rows if eid}


def list_curated_tracks_summary(
    db: Session,
    *,
    days: int = 30,
    now: datetime | None = None,
    preloaded_events: list[Event] | None = None,
    repo_event_ids: set[str] | None = None,
    article_event_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, int]]:
    """Compute live summary cards for all curated tracks plus per-entity express/insight counts."""
    ref_now = ensure_utc(now) or utc_now()
    cutoff = ref_now - timedelta(days=days)

    if preloaded_events is not None:
        events = list(preloaded_events)
    else:
        events = list(
            db.scalars(
                select(Event)
                .where(Event.last_activity_at >= cutoff, Event.last_activity_at <= ref_now)
                .options(
                    load_only(
                        Event.id,
                        Event.title,
                        Event.title_zh,
                        Event.summary,
                        Event.summary_zh,
                        Event.category,
                        Event.content_kind,
                        Event.credibility_status,
                        Event.importance_score,
                        Event.heat_score,
                        Event.entities_json,
                        Event.primary_url,
                        Event.last_activity_at,
                    )
                )
                .order_by(Event.last_activity_at.desc())
                .limit(900)
            ).all()
        )
    clean_events = collapse_same_repo_releases(
        [ev for ev in events if not _LOW_SIGNAL_NOISE_RE.search(f"{ev.title} {ev.title_zh or ''}")]
    )
    clean_ids = [ev.id for ev in clean_events]
    if repo_event_ids is None:
        repo_event_ids = _fast_repo_event_ids(db, clean_ids)
    if article_event_ids is None:
        article_event_ids = _fast_article_event_ids(db, clean_ids)

    express_posts = db.scalars(
        select(ExpressPost)
        .where(
            ExpressPost.is_ai_relevant.is_(True),
            ExpressPost.published_at >= cutoff,
            ExpressPost.published_at <= ref_now + timedelta(minutes=5),
        )
        .options(
            load_only(
                ExpressPost.id,
                ExpressPost.is_ai_relevant,
                ExpressPost.express_category,
                ExpressPost.entities_json,
                ExpressPost.original_text,
                ExpressPost.translated_text,
                ExpressPost.author_org,
                ExpressPost.published_at,
            )
        )
        .order_by(ExpressPost.published_at.desc())
        .limit(900)
    ).all()

    entity_express_counts: Counter[str] = Counter()
    for ep in express_posts:
        for ent in set(str(e).strip() for e in (ep.entities_json or []) if e):
            entity_express_counts[ent] += 1

    def _ev_has_insight(ev: Event) -> bool:
        if ev.id in article_event_ids:
            return True
        from app.pipeline.deep_reader import is_low_quality_summary

        title = ev.title_zh or ev.title or ""
        return not is_low_quality_summary(title, ev.summary_zh or ev.summary or "")

    entity_insight_counts: Counter[str] = Counter()
    for ev in clean_events:
        if ev.content_kind == "news" and _ev_has_insight(ev):
            for ent in set(str(e).strip() for e in (ev.entities_json or []) if e):
                entity_insight_counts[ent] += 1

    tracks_out: list[dict[str, Any]] = []
    for spec in CURATED_TOPIC_TRACKS:
        t_events = [ev for ev in clean_events if matches_track_event(spec, ev)]
        t_news = [ev for ev in t_events if (ev.content_kind or "news") == "news"]
        t_express = [ep for ep in express_posts if matches_track_express(spec, ep)]

        verified_count = sum(1 for ev in t_news if ev.credibility_status in _VERIFIED_CREDIBILITY)
        insight_count = sum(1 for ev in t_news if _ev_has_insight(ev))
        repo_count = sum(
            1 for ev in t_events if ev.id in repo_event_ids or "github.com/" in (ev.primary_url or "").lower()
        )

        ent_counter: Counter[str] = Counter()
        for ev in t_events:
            for e in ev.entities_json or []:
                if e:
                    ent_counter[str(e).strip()] += 1

        ranked_news = sorted(
            t_news or t_events,
            key=lambda e: (
                e.credibility_status in _VERIFIED_CREDIBILITY,
                float(e.importance_score or 0.0),
                float(e.heat_score or 0.0),
            ),
            reverse=True,
        )
        latest_ev = max(
            t_events,
            key=lambda e: ensure_utc(e.last_activity_at) or cutoff,
            default=None,
        )
        last_7d, prev_7d, momentum = _momentum_pct(t_events, now=ref_now)
        sparkline = _build_sparkline(t_events, t_express, now=ref_now, bucket_days=14)

        tracks_out.append(
            {
                "slug": spec.slug,
                "title": spec.title,
                "subtitle": spec.subtitle,
                "accent": spec.accent,
                "event_count": len(t_events),
                "news_count": len(t_news),
                "verified_count": verified_count,
                "express_count": len(t_express),
                "insight_count": insight_count,
                "repo_count": repo_count,
                "last_7d_events": last_7d,
                "prev_7d_events": prev_7d,
                "momentum_pct": momentum,
                "sparkline": sparkline,
                "key_entities": [name for name, _ in ent_counter.most_common(6)],
                "latest_title": (latest_ev.title_zh or latest_ev.title) if latest_ev else "",
                "latest_event_id": latest_ev.id if latest_ev else "",
                "latest_at": (ensure_utc(latest_ev.last_activity_at) or ref_now).isoformat() if latest_ev else None,
                "sample_headlines": [
                    {
                        "event_id": ev.id,
                        "title": (ev.title_zh or ev.title).strip(),
                        "credibility_status": ev.credibility_status,
                        "last_activity_at": (ensure_utc(ev.last_activity_at) or ref_now).isoformat(),
                    }
                    for ev in ranked_news[:3]
                ],
            }
        )

    tracks_out.sort(key=lambda t: (t["last_7d_events"], t["event_count"], t["express_count"]), reverse=True)
    return tracks_out, dict(entity_express_counts), dict(entity_insight_counts)


def build_topic_dossier(
    db: Session,
    topic_key: str,
    *,
    days: int = 60,
    limit: int = 60,
    guest: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a complete longitudinal tracking dossier for either a curated track slug or an entity name."""
    from app.routers.events import _serialize_event_card

    ref_now = ensure_utc(now) or utc_now()
    cutoff = ref_now - timedelta(days=days)
    clean_key = topic_key.strip()
    track = TRACKS_BY_SLUG.get(clean_key.lower())

    events = db.scalars(
        select(Event)
        .where(Event.last_activity_at >= cutoff, Event.last_activity_at <= ref_now)
        .options(
            defer(Event.deep_article_json),
            selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source),
        )
        .order_by(Event.last_activity_at.desc())
        .limit(900)
    ).all()
    clean_events = collapse_same_repo_releases(
        [ev for ev in events if not _LOW_SIGNAL_NOISE_RE.search(f"{ev.title} {ev.title_zh or ''}")]
    )

    express_pool = db.scalars(
        select(ExpressPost)
        .where(
            ExpressPost.is_ai_relevant.is_(True),
            ExpressPost.published_at >= cutoff,
            ExpressPost.published_at <= ref_now + timedelta(minutes=5),
        )
        .order_by(ExpressPost.published_at.desc())
        .limit(800)
    ).all()

    if track is not None:
        matched_events = [ev for ev in clean_events if matches_track_event(track, ev)]
        matched_express = [ep for ep in express_pool if matches_track_express(track, ep)]
        kind = "track"
        slug = track.slug
        title = track.title
        subtitle = track.subtitle
        accent = track.accent
    else:
        needle = clean_key.lower()
        matched_events = [ev for ev in clean_events if _matches_entity_event(needle, ev)]
        matched_express = [ep for ep in express_pool if _matches_entity_express(needle, ep)]
        kind = "entity"
        slug = clean_key
        title = clean_key
        subtitle = f"持续追踪「{clean_key}」在过去 {days} 天内的官方发布、一手速递、深度解读与开源进展。"
        accent = "#2563eb"

    news_events = [ev for ev in matched_events if (ev.content_kind or "news") == "news"]
    discourse_events = [ev for ev in matched_events if (ev.content_kind or "news") == "discourse"]
    verified_events = [ev for ev in news_events if ev.credibility_status in _VERIFIED_CREDIBILITY]

    source_counts: Counter[str] = Counter()
    ent_counts: Counter[str] = Counter()
    repos_map: dict[str, dict[str, Any]] = {}

    for ev in matched_events:
        for ent in ev.entities_json or []:
            if ent:
                ent_counts[str(ent).strip()] += 1
        seen_src_for_ev: set[str] = set()
        for link in ev.item_links or []:
            ri = link.raw_item
            if ri and ri.source and ri.source.name not in seen_src_for_ev:
                seen_src_for_ev.add(ri.source.name)
                source_counts[ri.source.name] += 1
            if ri and isinstance(ri.raw_metrics_json, dict) and ri.raw_metrics_json.get("repo"):
                repo_name = str(ri.raw_metrics_json["repo"]).strip()
                if repo_name and repo_name not in repos_map:
                    deep_ri = ((ev.deep_brief_json or {}).get("repo_intel") or {}) if isinstance(ev.deep_brief_json, dict) else {}
                    repos_map[repo_name] = {
                        "repo": repo_name,
                        "url": f"https://github.com/{repo_name}",
                        "title": (ev.title_zh or ev.title).strip(),
                        "stars": int(ri.raw_metrics_json.get("stars") or deep_ri.get("stars") or 0),
                        "summary": clean_summary_text(ev.title_zh or ev.title, ev.summary_zh or ev.summary or "")[:180],
                        "event_id": ev.id,
                        "published_at": (ensure_utc(ev.last_activity_at) or ref_now).isoformat(),
                    }

    # Build express lookup for brief/milestone cross-linking
    express_by_event: dict[str, ExpressPost] = {}
    for ep in matched_express:
        if ep.event_id and ep.event_id not in express_by_event:
            express_by_event[ep.event_id] = ep

    # Ranked milestones & studio brief items (prefer substantive events)
    ranked_news = sorted(
        news_events,
        key=lambda e: (
            event_has_substantive_summary(e),
            e.credibility_status in _VERIFIED_CREDIBILITY,
            float(e.importance_score or 0.0),
            float(e.heat_score or 0.0),
        ),
        reverse=True,
    )
    studio_brief_items = [
        _serialize_brief_event(ev, express_by_event=express_by_event, prev_event_ids=set())
        for ev in ranked_news[:10]
    ]
    milestones = studio_brief_items[:6]

    # Deep insights for this topic (only genuine substantive summaries or persisted articles)
    article_ids = _fast_article_event_ids(db, [e.id for e in news_events])
    substantive_news = [e for e in news_events if e.id in article_ids or event_has_substantive_summary(e)]
    insight_candidates = sorted(
        substantive_news or news_events[:3],
        key=lambda e: (
            e.id in article_ids,
            e.credibility_status in _VERIFIED_CREDIBILITY,
            float(e.importance_score or 0.0),
        ),
        reverse=True,
    )[:8]
    insights_out: list[dict[str, Any]] = []
    for ev in insight_candidates:
        if ev.id in article_ids:
            art = ev.deep_article_json if isinstance(ev.deep_article_json, dict) else build_zero_key_deep_article(db, ev, linked_express=[express_by_event[ev.id]] if ev.id in express_by_event else [], skip_discussions=True)
        else:
            art = build_zero_key_deep_article(
                db,
                ev,
                linked_express=[express_by_event[ev.id]] if ev.id in express_by_event else [],
                skip_discussions=True,
            )
        insights_out.append(
            {
                "event_id": ev.id,
                "title": art.get("title") or ev.title_zh or ev.title,
                "subtitle": clean_summary_text(ev.title_zh or ev.title, art.get("subtitle") or ev.summary_zh or ev.summary),
                "category_label": CATEGORY_LABELS.get(ev.category, "行业观察"),
                "credibility_status": ev.credibility_status,
                "credibility_label": CREDIBILITY_LABELS.get(ev.credibility_status, "待核实"),
                "reading_minutes": int(art.get("reading_minutes") or 3),
                "key_numbers": list(art.get("key_numbers") or [])[:4],
                "last_activity_at": (ensure_utc(ev.last_activity_at) or ref_now).isoformat(),
            }
        )

    # Express cards
    sorted_express = sorted(
        matched_express,
        key=lambda p: (p.is_official, p.repost_accounts_count, float(p.importance_score or 0.0), ensure_utc(p.published_at) or ref_now),
        reverse=True,
    )[:20]
    express_out = [
        {
            "id": ep.id,
            "platform": ep.platform,
            "canonical_url": ep.canonical_url,
            "author_handle": ep.author_handle,
            "author_name": ep.author_name,
            "author_role": ep.author_role,
            "author_role_label": ACCOUNT_ROLE_LABELS.get(ep.author_role, "博主"),
            "author_org": ep.author_org,
            "is_official": ep.is_official,
            "original_text": ep.original_text,
            "translated_text": ep.translated_text or ep.original_text,
            "express_category": ep.express_category,
            "express_category_label": EXPRESS_CATEGORY_LABELS.get(ep.express_category, "观点访谈"),
            "repost_accounts_count": ep.repost_accounts_count,
            "importance_score": round(float(ep.importance_score or 0.0), 1),
            "event_id": ep.event_id,
            "published_at": (ensure_utc(ep.published_at) or ref_now).isoformat(),
        }
        for ep in sorted_express
    ]

    last_7d, prev_7d, momentum = _momentum_pct(matched_events, now=ref_now)
    timeline_buckets = _build_sparkline(matched_events, matched_express, now=ref_now, bucket_days=14)

    related_entities = [
        {"name": name, "count": cnt}
        for name, cnt in ent_counts.most_common(12)
        if name.lower() != clean_key.lower()
    ][:8]

    related_tracks = [
        {"slug": t.slug, "title": t.title, "accent": t.accent}
        for t in CURATED_TOPIC_TRACKS
        if t.slug != slug
    ]

    return {
        "kind": kind,
        "slug": slug,
        "title": title,
        "subtitle": subtitle,
        "accent": accent,
        "days": days,
        "as_of": ref_now.isoformat(),
        "key_entities": [name for name, _ in ent_counts.most_common(8)],
        "stats": {
            "total_events": len(matched_events),
            "news_events": len(news_events),
            "discourse_events": len(discourse_events),
            "verified_events": len(verified_events),
            "express_count": len(matched_express),
            "insight_count": len(insights_out),
            "repo_count": len(repos_map),
            "distinct_sources": len(source_counts),
            "last_7d_events": last_7d,
            "prev_7d_events": prev_7d,
            "momentum_pct": momentum,
        },
        "timeline_buckets": timeline_buckets,
        "milestones": milestones,
        "studio_brief_items": studio_brief_items,
        "events": [_serialize_event_card(ev, guest=guest, compact=True).model_dump() for ev in matched_events[:limit]],
        "insights": insights_out,
        "express_posts": express_out,
        "repos": sorted(repos_map.values(), key=lambda r: (r["stars"], r["published_at"]), reverse=True)[:12],
        "top_sources": [{"name": name, "count": cnt} for name, cnt in source_counts.most_common(10)],
        "related_entities": related_entities,
        "related_tracks": related_tracks,
    }
