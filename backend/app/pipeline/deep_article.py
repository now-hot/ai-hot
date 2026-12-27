from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.provider import (
    assert_ai_budget_available,
    chat_completion,
    load_ai_config,
    record_ai_usage,
)
from app.database import ensure_utc, utc_now
from app.models import Event, EventItem, ExpressPost, RawItem
from app.pipeline.clustering import find_related_discussions
from app.pipeline.deep_reader import (
    clean_summary_text,
    extract_hard_signals,
    is_foreign_non_zh_en,
    is_low_quality_summary,
)
from app.pipeline.digest import CATEGORY_LABELS, CREDIBILITY_LABELS

DEEP_ARTICLE_SYSTEM_PROMPT = """你是一位兼具工程深度与商业视野的头部科技长文主笔（对标严肃深度科技专栏）。
请仅基于提供的【已核实原始报道】【一手监测账号速递】【开源仓库/全文摘录】与【社区多方评论】，撰写一篇结构完整、可直接阅读与发表的五段式中文深度解读长文。

严格铁律：
1. 事实零编造：严禁虚构原文未出现的跑分、版本号、融资金额、价格或亲身实测经历。不确定或单源消息必须注明归因。
2. 严禁标题党词汇（禁用「震惊」「炸裂」「杀疯了」「王炸」「彻底颠覆」「史诗级」）。
3. 保留核心专业英文术语（Agent、MCP、LLM、Token、SWE-bench、CUDA、Open-Weight 等）。
4. 引用一手速递或社区评论时，准确写出平台与作者署名（如 @author）。
5. 严格只输出一个合法 JSON 对象，格式如下：
{
  "title": "精准有洞察力的独立中文主标题（14-30字）",
  "subtitle": "一句话点透核心变化、关键数字与谁最该关注（35-75字）",
  "sections": [
    {"id": "sec-1", "heading": "核心变化与关键事实", "body_md": "2-3段扎实正文，可使用短列表列出已证实的核心参数或动作"},
    {"id": "sec-2", "heading": "一手信源与事件脉络", "body_md": "梳理官方公告、监测账号速递与代码发布的先后脉络与核心证据"},
    {"id": "sec-3", "heading": "技术路径与行业深层逻辑", "body_md": "剖析这次更新解决的真实工程/成本/产品瓶颈，以及与主流方案的差异"},
    {"id": "sec-4", "heading": "一线开发者与社区交锋", "body_md": "客观呈现社区支持、实测与质疑声音（保留真实作者与平台归因）"},
    {"id": "sec-5", "heading": "落地边界与后续观察指标", "body_md": "明确指出当前限制条件、隐形成本，以及未来 1-4 周值得追踪的验证信号"}
  ]
}"""


def _estimate_reading_minutes(char_count: int) -> int:
    return max(2, min(25, round(char_count / 360)))


def _assemble_article_markdown(
    title: str,
    subtitle: str,
    sections: list[dict[str, str]],
    key_numbers: list[str],
    sources: list[dict[str, str]],
    express_refs: list[dict[str, Any]],
) -> str:
    lines = [f"# {title}", ""]
    if subtitle:
        lines.extend([f"> {subtitle}", ""])
    if key_numbers:
        lines.extend([f"**关键数据与硬核信号**：{' · '.join(key_numbers[:6])}", ""])

    for idx, sec in enumerate(sections, start=1):
        lines.extend([
            f"## {idx}. {sec['heading']}",
            "",
            sec["body_md"].strip(),
            "",
        ])

    if express_refs:
        lines.extend(["## 一手速递引用", ""])
        for ep in express_refs[:5]:
            lines.append(f"- **{ep['author_name']} (@{ep['author_handle']})**：{(ep['text_zh'] or '')[:180]}（[原帖]({ep['canonical_url']})）")
        lines.append("")

    if sources:
        lines.extend(["## 原始资料与核查出处", ""])
        for src in sources[:8]:
            lines.append(f"- [{src['label']}]({src['url']})（{src['source_name']} · {src['published_at'][:16].replace('T', ' ')}）")
        lines.append("")

    return "\n".join(lines).strip()


def build_zero_key_deep_article(
    db: Session,
    event: Event,
    *,
    linked_express: list[ExpressPost] | None = None,
    skip_discussions: bool = False,
) -> dict[str, Any]:
    """Deterministically build a clean, non-hallucinated 5-section structured deep-read article from verified materials."""
    brief = event.deep_brief_json if isinstance(event.deep_brief_json, dict) else {}
    ai = event.ai_analysis_json if isinstance(event.ai_analysis_json, dict) else {}
    repo = brief.get("repo_intel") if isinstance(brief.get("repo_intel"), dict) else None

    if linked_express is None:
        linked_express = db.scalars(
            select(ExpressPost)
            .where(ExpressPost.event_id == event.id)
            .order_by(ExpressPost.is_official.desc(), ExpressPost.importance_score.desc())
            .limit(6)
        ).all()

    title = (event.title_zh or event.title).strip()
    cred_label = CREDIBILITY_LABELS.get(event.credibility_status, "待核实")
    cat_label = CATEGORY_LABELS.get(event.category, "行业观察")
    entities = list(event.entities_json or [])
    ent_str = "、".join(entities[:4]) or "AI 行业"

    key_numbers = list(brief.get("hard_signals") or [])
    if not key_numbers:
        key_numbers = extract_hard_signals(f"{event.title} {event.summary}", limit=6)

    clean_sum_zh = clean_summary_text(title, event.summary_zh or "")
    clean_sum_en = clean_summary_text(event.title, event.summary or "")
    paras_zh = [
        p.strip()
        for p in (brief.get("detailed_paragraphs_zh") or [])
        if isinstance(p, str) and p.strip() and not is_low_quality_summary(title, p) and not is_foreign_non_zh_en(p)
    ]

    subtitle = (
        clean_summary_text(title, str(ai.get("one_liner_zh") or ""))
        or (paras_zh[0][:140] if paras_zh else "")
        or clean_sum_zh[:140]
        or clean_sum_en[:140]
        or f"{ent_str} · {cat_label}（{cred_label}，{event.source_count} 个来源）"
    ).strip()

    # Collect verified sources
    sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    sorted_links = sorted(
        event.item_links or [],
        key=lambda l: ensure_utc(l.raw_item.published_at) or utc_now(),
    )
    for link in sorted_links:
        ri: RawItem = link.raw_item
        if not ri or not ri.canonical_url or ri.canonical_url in seen_urls:
            continue
        seen_urls.add(ri.canonical_url)
        sources.append(
            {
                "label": (ri.title_zh or ri.title).strip(),
                "source_name": ri.source.name if ri.source else link.role,
                "role": link.role,
                "url": ri.canonical_url,
                "published_at": (ensure_utc(ri.published_at) or utc_now()).isoformat(),
            }
        )

    express_refs = [
        {
            "id": ep.id,
            "platform": ep.platform,
            "author_handle": ep.author_handle,
            "author_name": ep.author_name,
            "author_role": ep.author_role,
            "is_official": ep.is_official,
            "text_zh": (ep.translated_text or ep.original_text or "").strip(),
            "original_text": (ep.original_text or "").strip(),
            "canonical_url": ep.canonical_url,
            "repost_accounts_count": ep.repost_accounts_count,
            "published_at": (ensure_utc(ep.published_at) or utc_now()).isoformat(),
        }
        for ep in linked_express
    ]

    # Section 1: Core Facts & Key Changes (strictly grounded prose — zero filler)
    takeaways = [
        t.strip()
        for t in (ai.get("verified_facts") or brief.get("key_takeaways_zh") or [])
        if isinstance(t, str) and t.strip() and not is_low_quality_summary(title, t)
    ]
    sec1_blocks: list[str] = []
    if paras_zh:
        sec1_blocks.extend(paras_zh[:4])
    elif clean_sum_zh or clean_sum_en:
        sec1_blocks.append(clean_sum_zh or clean_sum_en)
    if takeaways:
        sec1_blocks.append("\n".join(f"- {t}" for t in takeaways[:5]))
    if ai.get("core_change") and ai["core_change"] not in " ".join(sec1_blocks):
        sec1_blocks.append(f"**实质变化**：{ai['core_change']}")
    sec1_body = "\n\n".join(sec1_blocks)

    # Section 2: First-Hand Dispatches & Source Timeline
    sec2_lines: list[str] = []
    substantive_express = [
        ep for ep in express_refs[:4] if not is_low_quality_summary(title, ep["text_zh"])
    ]
    if substantive_express:
        sec2_lines.append("关联一手速递动态：")
        for ep in substantive_express:
            badge = "官方账号" if ep["is_official"] else ep["author_role"]
            prop_note = f"（另有 {ep['repost_accounts_count']} 位监测账号转发）" if ep["repost_accounts_count"] > 0 else ""
            sec2_lines.append(
                f"- **{ep['author_name']} (@{ep['author_handle']} · {badge})**{prop_note}：{ep['text_zh'][:280]}"
            )
    if sources:
        sec2_lines.append("原始报道与出处时间线：")
        for s in sources[:6]:
            ts = s["published_at"][:16].replace("T", " ")
            sec2_lines.append(f"- `{ts} UTC` · **{s['source_name']}**（{s['role']}）：[{s['label']}]({s['url']})")
    if len(paras_zh) > 4:
        sec2_lines.extend(paras_zh[4:6])
    sec2_body = "\n\n".join(sec2_lines)

    # Section 3: Open-Source Repo Intel or AI Impact Analysis (ONLY when real data exists; NO canned filler!)
    sec3_blocks: list[str] = []
    if repo and repo.get("repo"):
        stars_str = f"（GitHub 累计 `{int(repo['stars']):,}` Stars）" if repo.get("stars") else ""
        sec3_blocks.append(
            f"关联开源仓库 `{repo['repo']}`{stars_str}：{repo.get('about_zh') or repo.get('about') or ''}"
        )
        overview_txt = str(repo.get("readme_overview_zh") or repo.get("readme_overview") or "").strip()
        if overview_txt and not is_low_quality_summary(title, overview_txt):
            sec3_blocks.append(overview_txt)
        feats = [f for f in (repo.get("feature_highlights_zh") or repo.get("feature_highlights") or []) if not is_low_quality_summary(title, str(f))]
        if feats:
            sec3_blocks.append("仓库核心工程特性：\n" + "\n".join(f"- {f}" for f in feats[:5]))
    if ai.get("industry_impact"):
        sec3_blocks.append(f"**行业格局影响**：{ai['industry_impact']}")
    if ai.get("developer_impact"):
        sec3_blocks.append(f"**开发者落地影响**：{ai['developer_impact']}")
    sec3_body = "\n\n".join(b for b in sec3_blocks if b.strip())

    # Section 4: Community Reactions & Multi-Stance Debate (ZH/EN substantive comments only)
    opinions = [
        op
        for op in (brief.get("opinion_synthesis") or [])
        if isinstance(op, dict)
        and str(op.get("quote_zh") or "").strip()
        and not is_foreign_non_zh_en(str(op.get("quote_zh") or ""))
        and not is_low_quality_summary(title, str(op.get("quote_zh") or ""))
    ]
    if not opinions and not skip_discussions:
        related_disc = find_related_discussions(db, event, limit=4)
        for d in related_disc:
            txt = (d.excerpt_zh or d.excerpt or "").strip()
            if txt and not is_foreign_non_zh_en(txt) and not is_low_quality_summary(d.title_zh or d.title, txt):
                opinions.append(
                    {
                        "author": d.author or (d.source.name if d.source else "社区作者"),
                        "platform": d.source.name if d.source else "社区",
                        "stance": "社区讨论",
                        "quote_zh": txt[:320],
                        "url": d.discussion_url or d.canonical_url,
                    }
                )
    sec4_blocks: list[str] = []
    for op in opinions[:6]:
        author = str(op.get("author") or "开发者").lstrip("@")
        plat = str(op.get("platform") or op.get("source") or "社区")
        stance = str(op.get("stance") or "社区观点")
        q_zh = str(op.get("quote_zh") or "").strip()
        if q_zh:
            sec4_blocks.append(f"> **[{stance}] {plat} @{author}**：「{q_zh}」")
    if ai.get("alternative_perspectives"):
        sec4_blocks.append("补充反方与审慎视角：\n" + "\n".join(f"- {p}" for p in ai["alternative_perspectives"]))
    sec4_body = "\n\n".join(sec4_blocks)

    # Section 5: Caveats & Watch Next (ONLY when AI-authored omissions/watch_next exist — zero canned boilerplate)
    sec5_blocks: list[str] = []
    if ai.get("omissions"):
        sec5_blocks.append("当前材料中需要注意的前提与限制：\n" + "\n".join(f"- {o}" for o in ai["omissions"]))
    if ai.get("watch_next"):
        sec5_blocks.append(f"**后续跟踪重点**：{ai['watch_next']}")
    sec5_body = "\n\n".join(sec5_blocks)

    raw_sections = [
        {"id": "sec-1", "heading": "核心事实与原文要点", "body_md": sec1_body},
        {"id": "sec-2", "heading": "多源报道与出处脉络", "body_md": sec2_body},
        {"id": "sec-3", "heading": "技术与项目拆解", "body_md": sec3_body},
        {"id": "sec-4", "heading": "社区实测与讨论", "body_md": sec4_body},
        {"id": "sec-5", "heading": "限制条件与后续观察", "body_md": sec5_body},
    ]
    sections = [s for s in raw_sections if s["body_md"].strip()]
    if not sections:
        sections = [{"id": "sec-1", "heading": "原始出处摘要", "body_md": f"当前事件仅收录原始出处链接：{event.primary_url}"}]

    full_md = _assemble_article_markdown(title, subtitle, sections, key_numbers, sources, express_refs)
    char_count = len(full_md)

    return {
        "title": title,
        "subtitle": subtitle,
        "mode": "ai_enhanced_brief" if event.ai_analysis_json else "zero_key_article",
        "reading_minutes": _estimate_reading_minutes(char_count),
        "word_count": char_count,
        "key_numbers": key_numbers[:6],
        "toc": [{"id": s["id"], "heading": s["heading"]} for s in sections],
        "sections": sections,
        "sources": sources[:10],
        "express_refs": express_refs[:6],
        "markdown": full_md,
        "generated_at": utc_now().isoformat(),
    }


async def generate_ai_deep_article(db: Session, event: Event) -> dict[str, Any]:
    """Use configured Platform AI to author a publication-grade 5-section deep-read article grounded in sources."""
    cfg = load_ai_config(db)
    if not cfg.is_ready:
        raise RuntimeError("平台 AI 未启用或未配置 API Key，请先在设置中配置模型或使用个人 AI 生成。")

    linked_express = db.scalars(
        select(ExpressPost)
        .where(ExpressPost.event_id == event.id)
        .order_by(ExpressPost.is_official.desc(), ExpressPost.importance_score.desc())
        .limit(6)
    ).all()

    base = build_zero_key_deep_article(db, event, linked_express=linked_express)
    material_payload = {
        "event_title": event.title_zh or event.title,
        "original_title": event.title,
        "credibility_status": event.credibility_status,
        "category": event.category,
        "entities": list(event.entities_json or []),
        "key_numbers": base["key_numbers"],
        "sources": base["sources"][:6],
        "express_dispatches": [
            {
                "author": f"{e['author_name']} (@{e['author_handle']})",
                "is_official": e["is_official"],
                "text": e["text_zh"] or e["original_text"],
            }
            for e in base["express_refs"][:5]
        ],
        "extracted_sections": base["sections"],
    }

    assert_ai_budget_available(db, cfg)
    try:
        raw = await chat_completion(
            cfg,
            [
                {"role": "system", "content": DEEP_ARTICLE_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(material_payload, ensure_ascii=False)},
            ],
            temperature=0.25,
            max_tokens=3600,
            json_mode=True,
            timeout_seconds=75.0,
        )
    except Exception:
        record_ai_usage(db, succeeded=False)
        raise

    record_ai_usage(db, succeeded=True)
    content = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, re.S)
    parsed = json.loads(fence.group(1) if fence else content[content.find("{") : content.rfind("}") + 1])
    if not isinstance(parsed, dict) or not isinstance(parsed.get("sections"), list):
        raise ValueError("模型未返回有效章节结构")

    title = str(parsed.get("title") or base["title"]).strip()[:160]
    subtitle = str(parsed.get("subtitle") or base["subtitle"]).strip()[:280]
    clean_sections: list[dict[str, str]] = []
    for idx, sec in enumerate(parsed["sections"][:6], start=1):
        if isinstance(sec, dict) and str(sec.get("body_md") or "").strip():
            clean_sections.append(
                {
                    "id": f"sec-{idx}",
                    "heading": str(sec.get("heading") or f"核心拆解 {idx}").strip()[:80],
                    "body_md": str(sec["body_md"]).strip(),
                }
            )
    if not clean_sections:
        raise ValueError("模型未返回可用章节正文")

    full_md = _assemble_article_markdown(
        title,
        subtitle,
        clean_sections,
        base["key_numbers"],
        base["sources"],
        base["express_refs"],
    )
    article = {
        **base,
        "title": title,
        "subtitle": subtitle,
        "mode": "ai_article",
        "model_used": f"{cfg.provider_preset}/{cfg.model}",
        "reading_minutes": _estimate_reading_minutes(len(full_md)),
        "word_count": len(full_md),
        "toc": [{"id": s["id"], "heading": s["heading"]} for s in clean_sections],
        "sections": clean_sections,
        "markdown": full_md,
        "generated_at": utc_now().isoformat(),
    }
    event.deep_article_json = article
    db.commit()
    db.refresh(event)
    return article
