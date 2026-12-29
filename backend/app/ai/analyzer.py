from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.provider import (
    AiProviderConfig,
    assert_ai_budget_available,
    chat_completion,
    load_ai_config,
    record_ai_usage,
)
from app.database import utc_now
from app.models import Event, EventItem, RawItem
from app.pipeline.clustering import find_related_discussions
from app.pipeline.history_context import find_prior_context
from app.pipeline.profiles import get_profile

PROMPT_VERSION = "v3.0"

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    m = _JSON_FENCE_RE.search(text)
    if m:
        text = m.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("AI output is not a JSON object")
    return parsed


def _clean_str_list(val: Any, max_items: int = 4) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for item in val:
        s = str(item or "").strip()
        if s:
            out.append(s[:240])
        if len(out) >= max_items:
            break
    return out


# Distilled from news-dashboard/perspectives.py + ai-daily-digest/summarize.py + x-growth-content-engine
EVENT_SYSTEM_PROMPT = """你是一名严谨、克制、极具洞察力的 AI 行业首席情报编辑与独立创作者顾问。
必须遵守以下铁律：
1. 严格区分三类信息，绝不混为一谈：
   - 【客观事实】：仅保留原文/代码已证实的信息，严禁编造版本号、跑分、价格或时间。
   - 【他人观点】：提炼社区开发者的真实实测、支持与质疑立场。
   - 【可复用原创感悟】：给创作者可直接拿去发 X 评论、发推或写文章开篇的 3 条犀利原创思考（第一人称自然中文，紧扣本事件具体数字/产品/竞品对比，绝不说放之四海而皆准的空话套话！）。
2. 严禁标题党（禁止「震惊」「炸了」「杀疯了」「重磅」「王炸」「史诗级」）。
3. 保留核心英文专业术语（LLM、Agent、MCP、Open-Weight、Token、Benchmark 等）。
4. 严格只输出一个合法 JSON 对象：
{
  "title_zh": "不超过 28 个汉字的克制精准中文标题",
  "one_liner_zh": "一句话说透今天为什么要关心这件事（不超过 45 字，带具体信号）",
  "summary_zh": "100-180 字客观中文事实概要，交代清楚谁做了什么、核心参数与依据",
  "core_change": "最核心的技术或产品实质变化（1-2 句）",
  "industry_impact": "对行业竞争格局与商业模式的实质影响（1-2 句）",
  "developer_impact": "对一线开发者/产品团队的落地影响（1-2 句）",
  "watch_next": "接下来 1-4 周最值得验证的 1 个具体信号（1 句）",
  "verified_facts": ["客观证实的事实要点 1（尽量带具体数字或版本）", "事实要点 2", "事实要点 3"],
  "omissions": ["原文未明说的关键限制、隐形成本或待验证前提 1", "前提 2"],
  "alternative_perspectives": ["社区/竞品/反方质疑视角 1", "反方视角 2"],
  "original_reflections": [
    {"angle": "反共识/信息差", "text": "可直接复制发表的犀利原创感悟（60-110字，自然口语，紧扣本事件具体细节，拒绝空话）"},
    {"angle": "工程/实操视角", "text": "站在真实使用或研发落地角度的原创判断（60-110字）"},
    {"angle": "长期趋势判断", "text": "跳出单条新闻看未来半年生态演进的原创感悟（60-110字）"}
  ],
  "recommended_post_angles": ["适合发 X / 公众号的切入选题 1", "切入选题 2"]
}"""


async def analyze_event_with_ai(
    db: Session,
    event_id: str,
    cfg: AiProviderConfig | None = None,
    *,
    profile: str | None = None,
    is_background: bool = False,
) -> Event:
    provider_cfg = cfg or load_ai_config(db)
    if not provider_cfg.is_ready:
        raise RuntimeError("AI 服务未启用或未配置 API Key，请先在 /settings 中配置 DeepSeek 或兼容接口。")

    event = db.scalar(
        select(Event)
        .where(Event.id == event_id)
        .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
    )
    if event is None:
        raise ValueError("Event not found")

    sources_block: list[str] = []
    for idx, link in enumerate(event.item_links[:6], start=1):
        ri = link.raw_item
        src_name = ri.source.name if ri.source else link.role
        sources_block.append(
            f"[主来源 {idx}] ({link.role} / {src_name})\n"
            f"标题: {ri.title}\n"
            f"摘要: {ri.excerpt or '无'}\n"
            f"链接: {ri.canonical_url}"
        )

    related_discourse = find_related_discussions(db, event, limit=3)
    discourse_block: list[str] = []
    for idx, d in enumerate(related_discourse, start=1):
        sname = d.source.name if d.source else "社区"
        comments_txt = ""
        top_comments = (d.raw_metrics_json or {}).get("top_comments") or []
        if top_comments:
            comments_txt = " | 精选评论: " + " ; ".join(
                f"@{c.get('author')}: {c.get('text', '')[:140]}" for c in top_comments[:2]
            )
        discourse_block.append(
            f"[相关社区观点 {idx}] ({sname})\n标题: {d.title}\n摘录: {d.excerpt[:260]}{comments_txt}"
        )

    user_prompt = (
        f"事件当前可信度: {event.credibility_status}\n"
        f"分类: {event.category}\n"
        f"涉及实体: {', '.join(event.entities_json or []) or '未知'}\n\n"
        f"=== 已采集的原始来源 ===\n" + "\n\n".join(sources_block)
    )
    brief_ctx = event.deep_brief_json if isinstance(event.deep_brief_json, dict) else {}
    if brief_ctx.get("detailed_paragraphs_zh"):
        user_prompt += "\n\n=== 已提取的全文细节 ===\n" + "\n".join(brief_ctx["detailed_paragraphs_zh"][:4])
    if brief_ctx.get("repo_intel"):
        ri_ctx = brief_ctx["repo_intel"]
        user_prompt += (
            f"\n\n=== GitHub 开源仓库档案 ===\n"
            f"仓库: {ri_ctx.get('repo')} | Stars: {ri_ctx.get('stars', 0)} | 今日新增: +{ri_ctx.get('stars_today', 0)} | 语言: {ri_ctx.get('language', '')}\n"
            f"README 概览: {ri_ctx.get('readme_overview_zh') or ri_ctx.get('readme_overview') or ''}\n"
            f"核心特性: {'; '.join((ri_ctx.get('feature_highlights_zh') or ri_ctx.get('feature_highlights') or [])[:4])}"
        )
    if discourse_block:
        user_prompt += "\n\n=== 相关社区观点与开发者讨论 ===\n" + "\n\n".join(discourse_block)

    prior_items = find_prior_context(db, event, lookback_days=30, limit=3)
    if prior_items:
        prior_lines = [f"- {p['date']} [{p.get('relation_label', '前情')}] {p['title']}" for p in prior_items]
        user_prompt += "\n\n=== 近 30 天历史前情 ===\n" + "\n".join(prior_lines)

    active_profile = get_profile(profile) if profile else None
    system_prompt = EVENT_SYSTEM_PROMPT
    if active_profile and active_profile.id != "news" and active_profile.prompt_markdown:
        extra_schema = (
            '  "profile_lens": {"summary": "...", "topic_hook": "...", "angles": ["...", "..."], "controversy_points": ["...", "..."]}'
            if active_profile.id == "creator"
            else '  "profile_lens": {"summary": "...", "background": "...", "technical_details": ["...", "..."], "open_question": "..."}'
        )
        system_prompt = (
            EVENT_SYSTEM_PROMPT
            + f"\n\n=== 当前读者档案要求（{active_profile.label_zh}）===\n"
            + active_profile.prompt_markdown
            + "\n请在 JSON 中额外输出字段：\n"
            + extra_schema
        )

    if is_background:
        assert_ai_budget_available(db, provider_cfg, is_background=True)
    else:
        assert_ai_budget_available(db, provider_cfg)

    try:
        raw_output = await chat_completion(
            provider_cfg,
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.25,
            max_tokens=1800,
            json_mode=True,
        )
    except Exception:
        record_ai_usage(db, succeeded=False)
        raise

    record_ai_usage(db, succeeded=True)
    parsed = _extract_json_object(raw_output)
    title_zh = str(parsed.get("title_zh") or "").strip()[:240]
    summary_zh = str(parsed.get("summary_zh") or "").strip()[:1000]

    if title_zh:
        event.title_zh = title_zh
    if summary_zh:
        event.summary_zh = summary_zh

    raw_refs = parsed.get("original_reflections")
    clean_reflections: list[dict[str, str]] = []
    if isinstance(raw_refs, list):
        for r in raw_refs[:4]:
            if isinstance(r, dict) and str(r.get("text") or "").strip():
                clean_reflections.append(
                    {
                        "angle": str(r.get("angle") or "原创洞察").strip()[:30],
                        "text": str(r.get("text") or "").strip()[:320],
                        "source": "ai_hint",
                    }
                )
            elif isinstance(r, str) and r.strip():
                clean_reflections.append({"angle": "原创洞察", "text": r.strip()[:320], "source": "ai_hint"})

    one_liner_zh = str(parsed.get("one_liner_zh") or "").strip()[:140]
    rec_angles = _clean_str_list(parsed.get("recommended_post_angles"), max_items=3)

    existing_profiles = {}
    if isinstance(event.ai_analysis_json, dict) and isinstance(event.ai_analysis_json.get("profiles"), dict):
        existing_profiles = dict(event.ai_analysis_json["profiles"])
    raw_lens = parsed.get("profile_lens")
    if active_profile and isinstance(raw_lens, dict):
        existing_profiles[active_profile.id] = raw_lens

    event.ai_analysis_json = {
        "one_liner_zh": one_liner_zh,
        "core_change": str(parsed.get("core_change") or "").strip(),
        "industry_impact": str(parsed.get("industry_impact") or "").strip(),
        "developer_impact": str(parsed.get("developer_impact") or "").strip(),
        "watch_next": str(parsed.get("watch_next") or "").strip(),
        "verified_facts": _clean_str_list(parsed.get("verified_facts"), max_items=4),
        "omissions": _clean_str_list(parsed.get("omissions"), max_items=3),
        "alternative_perspectives": _clean_str_list(parsed.get("alternative_perspectives"), max_items=3),
        "original_reflections": clean_reflections,
        "recommended_post_angles": rec_angles,
        "profiles": existing_profiles,
        "provider": provider_cfg.provider_preset,
        "model_used": provider_cfg.model,
        "prompt_version": PROMPT_VERSION,
    }
    if isinstance(event.deep_brief_json, dict):
        updated_brief = dict(event.deep_brief_json)
        updated_brief["mode"] = "ai_enhanced"
        if one_liner_zh:
            updated_brief["one_liner_zh"] = one_liner_zh
        if event.ai_analysis_json.get("core_change"):
            updated_brief["core_value_zh"] = event.ai_analysis_json["core_change"]
        if event.ai_analysis_json.get("omissions"):
            updated_brief["risks_and_limits_zh"] = "；".join(event.ai_analysis_json["omissions"])
        if clean_reflections:
            updated_brief["original_reflections"] = clean_reflections
        if rec_angles:
            updated_brief["recommended_post_angles"] = rec_angles
        event.deep_brief_json = updated_brief
    event.ai_processed_at = utc_now()
    db.commit()
    db.refresh(event)
    return event


async def analyze_pending_events(
    db: Session,
    limit: int = 5,
    *,
    is_background: bool = False,
) -> dict[str, Any]:
    cfg = load_ai_config(db)
    if not cfg.is_ready:
        return {"analyzed": 0, "skipped_reason": "AI provider not enabled or missing API key", "errors": []}

    pending = (
        db.scalars(
            select(Event)
            .where(Event.ai_processed_at.is_(None))
            .order_by(Event.heat_score.desc(), Event.importance_score.desc(), Event.last_activity_at.desc())
            .limit(limit)
        )
        .all()
    )

    analyzed = 0
    errors: list[dict[str, str]] = []
    for ev in pending:
        try:
            await analyze_event_with_ai(db, ev.id, cfg=cfg, is_background=is_background)
            analyzed += 1
        except Exception as exc:
            errors.append({"event_id": ev.id, "title": ev.title[:80], "error": str(exc)})
            if "每日预算上限" in str(exc) or "预算保护线" in str(exc):
                break
    return {"analyzed": analyzed, "total_candidates": len(pending), "errors": errors}


async def generate_ai_digest_overview(
    db: Session,
    events: list[Event],
    discourse_items: list[RawItem] | None = None,
    *,
    profile: str = "news",
    prior_map: dict[str, list[dict[str, Any]]] | None = None,
) -> str | None:
    cfg = load_ai_config(db)
    if not cfg.is_ready or not events:
        return None

    spec = get_profile(profile)
    bullet_facts = []
    for i, ev in enumerate(events[:10], start=1):
        line = (
            f"{i}. [{ev.credibility_status}] {ev.title_zh or ev.title} "
            f"(实体: {', '.join(ev.entities_json or [])}) — {(ev.summary_zh or ev.summary)[:160]}"
        )
        prior_for_ev = (prior_map or {}).get(ev.id) or []
        if prior_for_ev:
            line += " ｜ 前情: " + "；".join(f"{p['date']} {p['title'][:36]}" for p in prior_for_ev[:2])
        bullet_facts.append(line)
    if discourse_items:
        bullet_facts.append("\n社区热议观点：")
        for d in discourse_items[:4]:
            bullet_facts.append(f"- {d.title_zh or d.title} ({d.source.name if d.source else '社区'})")

    profile_directive = (
        f"\n\n=== 读者档案要求（{spec.label_zh} · {spec.target_audience}）===\n{spec.prompt_markdown}"
        if spec.prompt_markdown
        else ""
    )
    system_content = (
        "你是 AI 行业资深编辑（借鉴严肃科技媒体风格，严禁「震惊」「炸了」「王炸」等标题党词汇）。\n"
        "请仅基于提供的事实、近 30 天前情与社区讨论，输出以下严格格式（Markdown）：\n"
        "**本期头条**：<不超过20字的严肃概括>\n"
        "**备选标题**：<偏事实陈述版> ｜ <偏行业视角版>\n\n"
        "- 趋势观察 1（45-70字，有判断有依据）\n"
        "- 趋势观察 2（45-70字）\n"
        "- 趋势观察 3（45-70字，可结合社区讨论热度或近30天演进脉络）"
        + profile_directive
    )

    try:
        assert_ai_budget_available(db, cfg)
        reply = await chat_completion(
            cfg,
            [
                {"role": "system", "content": system_content},
                {"role": "user", "content": "\n".join(bullet_facts)},
            ],
            temperature=0.2,
            max_tokens=600,
        )
        record_ai_usage(db, succeeded=True)
        return reply
    except Exception:
        try:
            record_ai_usage(db, succeeded=False)
        except Exception:
            pass
        return None
