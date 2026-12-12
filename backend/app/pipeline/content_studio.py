from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.provider import (
    assert_ai_budget_available,
    chat_completion,
    load_ai_config,
    record_ai_usage,
)
from app.database import utc_now
from app.models import ContentSkill, Event, EventItem, GeneratedPost, RawItem
from app.pipeline.clustering import find_related_discussions

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def _extract_json_obj(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    m = _JSON_FENCE_RE.search(text)
    if m:
        text = m.group(1)
    else:
        s = text.find("{")
        e = text.rfind("}")
        if s != -1 and e > s:
            text = text[s : e + 1]
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("Expected JSON object")
    return obj


def _build_event_context_block(db: Session, events: list[Event], rules: dict[str, Any]) -> str:
    blocks: list[str] = []
    include_opinions = bool(rules.get("include_opinions", True))
    include_repo = bool(rules.get("include_repo_metrics", True))

    for idx, ev in enumerate(events, 1):
        brief = ev.deep_brief_json if isinstance(ev.deep_brief_json, dict) else {}
        ai = ev.ai_analysis_json if isinstance(ev.ai_analysis_json, dict) else {}
        lines = [
            f"=== 素材事件 {idx} ===",
            f"中文标题：{ev.title_zh or ev.title}",
            f"英文原标题：{ev.title}",
            f"分类：{ev.category} ｜ 可信度：{ev.credibility_status} ｜ 热度：{ev.heat_score:.0f}",
            f"涉及实体：{', '.join(ev.entities_json or []) or 'AI 行业'}",
            f"核心出处链接：{ev.primary_url}",
        ]
        if brief.get("hard_signals"):
            lines.append("硬核数据信号：" + " · ".join(brief["hard_signals"]))

        paras = brief.get("detailed_paragraphs_zh") or []
        if paras:
            lines.append("详细事实正文：\n" + "\n".join(paras[:4]))
        elif ev.summary_zh or ev.summary:
            lines.append(f"事实摘要：{ev.summary_zh or ev.summary}")

        if brief.get("key_takeaways_zh"):
            lines.append("核心要点：\n- " + "\n- ".join(brief["key_takeaways_zh"][:5]))

        if ai:
            if ai.get("core_change"):
                lines.append(f"AI 核查核心变化：{ai['core_change']}")
            if ai.get("industry_impact"):
                lines.append(f"行业影响：{ai['industry_impact']}")
            if ai.get("omissions"):
                lines.append("原文未提限制：" + "；".join(ai["omissions"]))
            if ai.get("alternative_perspectives"):
                lines.append("反方视角：" + "；".join(ai["alternative_perspectives"]))

        repo = brief.get("repo_intel")
        if include_repo and isinstance(repo, dict) and repo.get("repo"):
            lines.append(
                f"GitHub 仓库：{repo.get('repo')} | Stars: {repo.get('stars', 0)} | Forks: {repo.get('forks', 0)} "
                f"| 今日 +{repo.get('stars_today', 0)} | 语言: {repo.get('language', '')}"
            )
            if repo.get("readme_overview_zh"):
                lines.append(f"README 概览：{repo['readme_overview_zh']}")
            if repo.get("feature_highlights_zh"):
                lines.append("仓库亮点：\n- " + "\n- ".join(repo["feature_highlights_zh"][:4]))
            if repo.get("install_hint"):
                lines.append(f"快速安装命令：{repo['install_hint']}")

        if include_opinions:
            opinions = brief.get("opinion_synthesis") or []
            if not opinions:
                related = find_related_discussions(db, ev, limit=3)
                for d in related:
                    opinions.append(
                        {
                            "stance": "社区讨论",
                            "author": d.author or (d.source.name if d.source else "社区"),
                            "source": d.source.name if d.source else "社区",
                            "quote_zh": (d.excerpt_zh or d.excerpt or d.title_zh or d.title)[:240],
                        }
                    )
            if opinions:
                op_lines = [
                    f"- [{o.get('stance', '观点')}] @{o.get('author', 'dev')} ({o.get('source', '')}): {o.get('quote_zh', '')[:240]}"
                    for o in opinions[:4]
                ]
                lines.append("一线开发者与社区热评：\n" + "\n".join(op_lines))

        blocks.append("\n".join(lines))

    return "\n\n".join(blocks)


def _generate_zero_key_draft(
    skill: ContentSkill,
    events: list[Event],
    custom_topic: str,
    extra_instruction: str,
) -> dict[str, Any]:
    """Deterministic structured fallback draft when no LLM API key is configured."""
    rules = skill.rules_json or {}
    hashtags = [str(h) for h in (rules.get("hashtags") or []) if h]
    lead_ev = events[0] if events else None
    title = (lead_ev.title_zh or lead_ev.title) if lead_ev else (custom_topic[:60] or f"{skill.name} 草稿")

    sections: list[str] = [f"# {title}", ""]
    if extra_instruction.strip():
        sections.extend([f"> 创作切入点：{extra_instruction.strip()}", ""])

    if skill.platform == "x_thread" and lead_ev:
        brief = lead_ev.deep_brief_json or {}
        signals = " · ".join((brief.get("hard_signals") or [])[:3])
        sections.extend([
            f"1/ {title}" + (f"（{signals}）" if signals else ""),
            "",
            f"2/ 核心事实：{(brief.get('detailed_paragraphs_zh') or [lead_ev.summary_zh or lead_ev.summary])[0]}",
            "",
            f"3/ 核心价值：{brief.get('core_value_zh') or '值得持续跟踪其工程落地与定价演进。'}",
            "",
        ])
        ops = brief.get("opinion_synthesis") or []
        if ops:
            sections.extend([
                f"4/ 社区一线声音（@{ops[0].get('author')} · {ops[0].get('stance')}）：「{ops[0].get('quote_zh', '')[:200]}」",
                "",
            ])
        sections.extend([
            f"5/ 风险与后续信号：{brief.get('risks_and_limits_zh') or ''}",
            f"一手出处：{lead_ev.primary_url}",
        ])
    else:
        for idx, ev in enumerate(events, 1):
            brief = ev.deep_brief_json or {}
            ev_title = ev.title_zh or ev.title
            sections.append(f"## {idx}. {ev_title}")
            for p in (brief.get("detailed_paragraphs_zh") or [ev.summary_zh or ev.summary])[:2]:
                sections.append(p)
            if brief.get("key_takeaways_zh"):
                sections.append("")
                for tk in brief["key_takeaways_zh"][:3]:
                    sections.append(f"- {tk}")
            if brief.get("industry_reflection_zh"):
                sections.extend(["", f"**深度思考**：{brief['industry_reflection_zh']}"])
            if rules.get("include_sources", True) and ev.primary_url:
                sections.extend(["", f"原文链接：{ev.primary_url}"])
            sections.append("")

    if hashtags:
        sections.extend(["", " ".join(hashtags)])

    content_md = "\n".join(sections).strip()
    return {
        "title": title,
        "content_md": content_md,
        "hooks": [title, f"深度拆解：{title}", f"一线观察：{title}"],
        "hashtags": hashtags,
        "cover_prompt": f"Minimal editorial tech illustration about {title}, warm paper and terracotta ink style, clean typography layout, no clutter",
        "ai_enhanced": False,
        "model_used": "zero-key-template",
    }


async def generate_post_with_skill(
    db: Session,
    *,
    skill: ContentSkill,
    event_ids: list[str],
    custom_topic: str = "",
    extra_instruction: str = "",
    preview: bool = False,
) -> GeneratedPost:
    """Generate a publication-ready post grounded in selected AI HOT events and the chosen Skill."""
    events: list[Event] = []
    if event_ids:
        loaded = (
            db.scalars(
                select(Event)
                .where(Event.id.in_(event_ids))
                .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
            )
            .all()
        )
        # Preserve caller's ordering
        by_id = {e.id: e for e in loaded}
        events = [by_id[eid] for eid in event_ids if eid in by_id]
        if preview and len(events) != len(event_ids):
            raise ValueError("所选事件不存在")

    if not events and not custom_topic.strip():
        raise ValueError("请至少选择 1 条站内事件或输入自定义选题内容")

    rules = skill.rules_json or {}
    cfg = None if preview else load_ai_config(db)

    if cfg is None or not cfg.is_ready:
        draft = _generate_zero_key_draft(skill, events, custom_topic, extra_instruction)
    else:
        assert_ai_budget_available(db, cfg)
        context_block = _build_event_context_block(db, events, rules) if events else ""
        banned = ", ".join(str(w) for w in (rules.get("banned_words") or []))
        hashtags_hint = " ".join(str(h) for h in (rules.get("hashtags") or []))
        max_len = int(rules.get("max_length", 1500))

        system_msg = (
            f"{skill.system_prompt.strip()[:14000]}\n\n"
            f"=== 当前 Skill 执行约束 ===\n"
            f"- 目标平台：{skill.platform}\n"
            f"- 人设与语气：{skill.tone}\n"
            f"- 目标受众：{skill.target_audience}\n"
            f"- 建议篇幅：约 {max_len} 字以内（若 Skill 自身定义了交付格式，例如选题判断/主推帖子/配图方案/事实核验，请完整遵守并放入 content_md）\n"
            + (f"- 严禁使用词汇：{banned}\n" if banned else "")
            + (f"- 建议话题标签：{hashtags_hint}\n" if hashtags_hint else "")
            + "- 严格忠于素材中的版本号、价格、Stars 等事实数据，严禁凭空编造未披露数字或伪造个人测试截图。\n"
            + (f"\n=== 风格参考示例 ===\n{skill.example_output.strip()}\n" if skill.example_output.strip() else "")
            + "\n必须严格输出一个合法 JSON 对象，字段如下：\n"
            "{\n"
            '  "title": "主标题（精准、有传播力但不低俗）",\n'
            '  "hooks": ["备选标题/开篇钩子1", "备选标题/开篇钩子2", "备选标题/开篇钩子3"],\n'
            '  "content_md": "可直接发布的完整 Markdown 正文（完整遵循 Skill 的交付结构、风格与事实核验要求）",\n'
            '  "hashtags": ["#标签1", "#标签2", "#标签3"],\n'
            '  "cover_prompt": "用于生成该帖封面配图的英文绘画提示词（1-2 句）"\n'
            "}"
        )

        user_parts: list[str] = []
        if context_block:
            user_parts.append(context_block)
        if custom_topic.strip():
            user_parts.append(f"=== 用户补充主题/素材 ===\n{custom_topic.strip()}")
        if extra_instruction.strip():
            user_parts.append(f"=== 本次创作特别要求（优先满足） ===\n{extra_instruction.strip()}")

        try:
            raw_reply = await chat_completion(
                cfg,
                [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": "\n\n".join(user_parts)},
                ],
                temperature=0.45,
                max_tokens=2800,
                json_mode=True,
                timeout_seconds=75.0,
            )
            record_ai_usage(db, succeeded=True)
        except Exception:
            record_ai_usage(db, succeeded=False)
            raise

        try:
            parsed = _extract_json_obj(raw_reply)
            draft = {
                "title": str(parsed.get("title") or "").strip()[:280]
                or (events[0].title_zh if events else custom_topic[:80])
                or skill.name,
                "content_md": str(parsed.get("content_md") or "").strip() or raw_reply.strip(),
                "hooks": [str(h).strip() for h in (parsed.get("hooks") or []) if str(h).strip()][:4],
                "hashtags": [str(h).strip() for h in (parsed.get("hashtags") or []) if str(h).strip()][:8],
                "cover_prompt": str(parsed.get("cover_prompt") or "").strip()[:400],
                "ai_enhanced": True,
                "model_used": f"{cfg.provider_preset}/{cfg.model}",
            }
        except Exception:
            # Graceful fallback if a custom compatible LLM returns plain markdown instead of strict JSON
            fallback_title = (events[0].title_zh if events else custom_topic[:80]) or skill.name
            draft = {
                "title": str(fallback_title)[:280],
                "content_md": raw_reply.strip(),
                "hooks": [str(fallback_title)],
                "hashtags": list(rules.get("hashtags") or []),
                "cover_prompt": "",
                "ai_enhanced": True,
                "model_used": f"{cfg.provider_preset}/{cfg.model}",
            }

    post = GeneratedPost(
        skill_id=skill.id,
        skill_name=skill.name,
        platform=skill.platform,
        source_event_ids_json=[e.id for e in events],
        title=draft["title"],
        content_md=draft["content_md"],
        metadata_json={
            "hooks": draft.get("hooks", []),
            "hashtags": draft.get("hashtags", []),
            "cover_prompt": draft.get("cover_prompt", ""),
            "word_count": len(draft["content_md"]),
            "ai_enhanced": draft.get("ai_enhanced", False),
            "model_used": draft.get("model_used", ""),
            "source_titles": [(e.title_zh or e.title) for e in events],
        },
        extra_instruction=extra_instruction.strip(),
        status="draft",
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    if preview:
        post.id = str(uuid.uuid4())
        return post

    skill.usage_count = (skill.usage_count or 0) + 1
    db.add(post)
    db.commit()
    db.refresh(post)
    return post
