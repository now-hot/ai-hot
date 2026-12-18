from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.crawler.express_collector import sync_raw_items_into_express
from app.crawler.github_deep import parse_readme_markdown
from app.database import utc_now
from app.models import Event, EventItem, ExpressPost, RawItem, Source
from app.pipeline.clustering import recompute_event_aggregates
from app.pipeline.deep_reader import (
    clean_summary_text,
    is_foreign_non_zh_en,
    is_low_quality_summary,
)
from app.pipeline.intraday_brief import collapse_same_repo_releases
from app.pipeline.translator import _protect_terms, _restore_terms
from app.seed_express_accounts import seed_monitored_accounts


def test_summary_quality_and_language_filters():
    assert is_low_quality_summary("Gemini 3.1 Flash TTS", "Gemini 3.1 Flash TTS") is True
    assert is_low_quality_summary("New model", "too short") is True
    assert is_low_quality_summary(
        "anthropics/claude-code v2.1.351",
        "[npm]: https://img.shields.io/npm/v/@anthropic-ai/claude-code.svg [pr]: https://github.com/PRs%20sort%3Aupdated",
    ) is True
    assert is_low_quality_summary(
        "Show HN: Local Coding Agent",
        "Hacker News AI community thread with 78 upvotes and 31 comments.",
    ) is True
    assert is_low_quality_summary(
        "Show HN: 本地编程 Agent",
        "Hacker News AI 社区主题，获 78 赞和 31 条评论。",
    ) is True
    assert clean_summary_text("Short title", "Short title") == ""

    good = "Google DeepMind released Gemini 3.1 Flash TTS with 40% lower latency and expressive multi-speaker audio control."
    assert is_low_quality_summary("Gemini 3.1 Flash TTS", good) is False
    assert clean_summary_text("Gemini 3.1 Flash TTS", good) == good

    assert is_foreign_non_zh_en("今日はClaude Codeでローカル開発を試してみたけどすごく便利！") is True
    assert is_foreign_non_zh_en("오늘 새로 나온 오픈소스 모델을 테스트했습니다") is True
    assert is_foreign_non_zh_en("Anthropic 发布 Claude Code 2.1 并优化多代理并行能力") is False
    assert is_foreign_non_zh_en("vLLM 0.8 adds FP4 kernels for Blackwell GPUs.") is False


def test_github_readme_strips_reference_badges_and_nav_dumps():
    readme = """
# Claude Code

[npm]: https://img.shields.io/npm/v/@anthropic-ai/claude-code.svg
[prs]: https://github.com/anthropics/claude-code/pulls?q=is%3Apr+PRs%20sort%3Aupdated

v2.1.0 / docs / install / changelog / roadmap / license / contributing

Claude Code is an agentic coding tool that lives in your terminal, understands your codebase, and helps you code faster through natural language commands.
"""
    overview = parse_readme_markdown(readme)["readme_overview"]
    assert "img.shields.io" not in overview
    assert "PRs%20sort" not in overview
    assert "agentic coding tool" in overview


def test_translator_protects_repo_slugs_and_brand_terms():
    src = "anthropics/claude-code and ggml-org/llama.cpp improve Claude Code latency with DeepSeek and vLLM."
    protected, mapping = _protect_terms(src)
    assert "anthropics/claude-code" not in protected
    assert "ggml-org/llama.cpp" not in protected
    assert "Claude Code" not in protected
    restored = _restore_terms(protected, mapping)
    assert restored == src


def test_recompute_aggregates_inherits_sibling_summary_for_metadata_only_anchor(db_session):
    now = utc_now()
    official_src = db_session.scalar(select(Source).where(Source.credibility_tier == "official"))
    media_src = db_session.scalar(select(Source).where(Source.credibility_tier == "media"))
    assert official_src and media_src

    ev = Event(
        slug=f"gemini-tts-{uuid4().hex[:6]}",
        title="Gemini 3.1 Flash TTS",
        summary="Gemini 3.1 Flash TTS",  # polluted title-only summary
        summary_zh="Gemini 3.1 Flash TTS",
        category="model_release",
        content_kind="news",
        credibility_status="official_confirmed",
        primary_url="https://blog.google/products/gemini/tts",
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=1),
    )
    db_session.add(ev)
    db_session.flush()

    # Anchor from metadata_only official source (empty excerpt)
    anchor_ri = RawItem(
        source_id=official_src.id,
        canonical_url="https://blog.google/products/gemini/tts",
        title="Gemini 3.1 Flash TTS",
        excerpt="",
        excerpt_zh=None,
        language="en",
        content_kind="news",
        category="model_release",
        content_hash=uuid4().hex,
        published_at=now - timedelta(hours=2),
    )
    # Sibling coverage with real substantive summary
    sibling_ri = RawItem(
        source_id=media_src.id,
        canonical_url="https://example.com/news/gemini-tts-details",
        title="Google unveils Gemini 3.1 Flash TTS for low-latency speech",
        excerpt="Google DeepMind introduced Gemini 3.1 Flash TTS with expressive multi-speaker dialogue synthesis and sub-200ms streaming latency.",
        excerpt_zh="Google DeepMind 推出 Gemini 3.1 Flash TTS，支持高表现力多角色语音合成与低于 200ms 的流式延迟。",
        language="en",
        content_kind="news",
        category="model_release",
        content_hash=uuid4().hex,
        published_at=now - timedelta(hours=1),
    )
    db_session.add_all([anchor_ri, sibling_ri])
    db_session.flush()
    db_session.add_all([
        EventItem(event_id=ev.id, raw_item_id=anchor_ri.id, role="official"),
        EventItem(event_id=ev.id, raw_item_id=sibling_ri.id, role="coverage"),
    ])
    db_session.commit()

    recompute_event_aggregates(db_session, ev)
    db_session.commit()
    db_session.refresh(ev)

    assert "sub-200ms streaming latency" in ev.summary
    assert "低于 200ms" in (ev.summary_zh or "")


def test_collapse_same_repo_releases_and_strict_insights_and_express_filters(client, db_session):
    seed_monitored_accounts(db_session)
    now = utc_now()

    # 1. Collapse repeated daily GitHub builds for same repo
    ev_builds = [
        Event(
            slug=f"llama-b{i}-{uuid4().hex[:5]}",
            title=f"ggml-org/llama.cpp 发布 b1341{i}",
            summary="Routine automated build with minor kernel fix for GGUF inference.",
            category="opensource",
            content_kind="news",
            credibility_status="code_verified",
            importance_score=70.0 + i,
            primary_url=f"https://github.com/ggml-org/llama.cpp/releases/tag/b1341{i}",
            last_activity_at=now - timedelta(minutes=10 * (4 - i)),
        )
        for i in range(4)
    ]
    collapsed = collapse_same_repo_releases(ev_builds)
    assert len(collapsed) == 1

    # 2. Strict /api/insights gate excludes bare title-only events even with high importance_score
    bare_ev = Event(
        slug=f"bare-title-only-{uuid4().hex[:6]}",
        title="Bare Official Title Without Body",
        summary="",
        summary_zh=None,
        category="product",
        content_kind="news",
        credibility_status="official_confirmed",
        importance_score=95.0,
        last_activity_at=now - timedelta(minutes=20),
    )
    rich_ev = Event(
        slug=f"rich-event-{uuid4().hex[:6]}",
        title="Anthropic expands Claude Agent SDK with native sandbox isolation",
        title_zh="Anthropic 扩展 Claude Agent SDK，新增原生沙箱隔离机制",
        summary="Anthropic updated the Claude Agent SDK with built-in container sandboxing, reducing tool execution latency by 35% in production workflows.",
        summary_zh="Anthropic 更新 Claude Agent SDK，内置容器级沙箱隔离能力，在生产工作流中将工具执行延迟降低 35%。",
        category="agent",
        content_kind="news",
        credibility_status="official_confirmed",
        importance_score=85.0,
        last_activity_at=now - timedelta(minutes=15),
    )
    db_session.add_all([bare_ev, rich_ev])
    db_session.commit()

    r_ins = client.get("/api/insights")
    assert r_ins.status_code == 200
    ins_ids = {item["event_id"] for item in r_ins.json()["items"]}
    assert rich_ev.id in ins_ids
    assert bare_ev.id not in ins_ids

    # 3. sync_raw_items_into_express skips media sources & bare title-only official stubs
    media_src = db_session.scalar(select(Source).where(Source.group_name == "media"))
    official_src = db_session.scalar(select(Source).where(Source.group_name == "official"))
    assert media_src and official_src

    media_ri = RawItem(
        source_id=media_src.id,
        canonical_url=f"https://the-decoder.com/article-{uuid4().hex[:6]}",
        title="Secondary Media Article Should Not Enter Express",
        excerpt="A secondary media rewrite summarizing OpenAI pricing changes in detail for readers.",
        language="en",
        content_kind="news",
        category="industry",
        entities_json=["OpenAI"],
        content_hash=uuid4().hex,
        published_at=now - timedelta(minutes=5),
    )
    bare_official_ri = RawItem(
        source_id=official_src.id,
        canonical_url=f"https://openai.com/news/bare-{uuid4().hex[:6]}",
        title="OpenAI Bare Title Only Notice",
        excerpt="",
        excerpt_zh=None,
        language="en",
        content_kind="news",
        category="product",
        entities_json=["OpenAI"],
        content_hash=uuid4().hex,
        published_at=now - timedelta(minutes=4),
    )
    db_session.add_all([media_ri, bare_official_ri])
    db_session.commit()

    sync_raw_items_into_express(db_session, lookback_days=2)
    projected_raw_ids = set(
        db_session.scalars(select(ExpressPost.raw_item_id).where(ExpressPost.raw_item_id.is_not(None))).all()
    )
    assert media_ri.id not in projected_raw_ids
    assert bare_official_ri.id not in projected_raw_ids
