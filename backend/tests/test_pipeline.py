from __future__ import annotations

from sqlalchemy import select

from app.database import utc_now
from app.models import RawItem, Source
from app.pipeline.classifier import classify_category, extract_entities, is_ai_relevant
from app.pipeline.clustering import cluster_item_into_event, compute_event_similarity
from app.pipeline.extractor import canonicalize_url, clean_html_to_excerpt, compute_content_hash


def test_url_canonicalization_and_excerpt_cleaning():
    raw = "https://OpenAI.com/news/new-model/?utm_source=x&utm_medium=social&id=42#top"
    assert canonicalize_url(raw) == "https://openai.com/news/new-model?id=42"

    html = "<div><script>evil()</script><p>Anthropic releases <b>Claude 4</b> for coding.</p></div>"
    assert clean_html_to_excerpt(html) == "Anthropic releases Claude 4 for coding."


def test_entity_and_category_classification():
    title = "Anthropic launches Claude Code 2.0 with improved multi-file agent editing"
    entities = extract_entities(title)
    assert "Anthropic" in entities
    assert "Claude" in entities
    assert "Claude Code" in entities
    assert classify_category(title) == "ai_coding"
    assert is_ai_relevant(title)
    assert not is_ai_relevant("Local bakery wins sourdough bread award in Portland")


def test_vendor_isolation_prevents_false_merge():
    sim = compute_event_similarity(
        item_title="OpenAI announces new reasoning model API pricing update",
        item_excerpt="OpenAI updates GPT reasoning API tokens and context window.",
        item_entities=["OpenAI", "GPT"],
        event_title="Anthropic announces new reasoning model API pricing update",
        event_summary="Anthropic updates Claude reasoning API tokens and context window.",
        event_entities=["Anthropic", "Claude"],
    )
    assert sim == 0.0


def test_multi_source_event_clustering_upgrades_credibility(db_session):
    media_src = db_session.scalar(select(Source).where(Source.slug == "techcrunch-ai"))
    official_src = db_session.scalar(select(Source).where(Source.slug == "anthropic-news"))
    assert media_src is not None and official_src is not None

    # 1. Media reports first -> unverified
    url1 = "https://techcrunch.com/2026/12/11/anthropic-launches-claude-code-2"
    ri1 = RawItem(
        source_id=media_src.id,
        canonical_url=url1,
        title="Anthropic launches Claude Code 2.0 with autonomous debugging",
        excerpt="TechCrunch reports Anthropic released Claude Code 2.0 for developers.",
        language="en",
        category="ai_coding",
        entities_json=["Anthropic", "Claude", "Claude Code"],
        content_hash=compute_content_hash("Anthropic launches Claude Code 2.0", url1),
        published_at=utc_now(),
        first_seen_at=utc_now(),
    )
    db_session.add(ri1)
    db_session.flush()
    ev1 = cluster_item_into_event(db_session, ri1, media_src)
    assert ev1.credibility_status == "unverified"
    assert ev1.source_count == 1

    # 2. Official announcement arrives -> merges into same event & upgrades to official_confirmed
    url2 = "https://www.anthropic.com/news/claude-code-2"
    ri2 = RawItem(
        source_id=official_src.id,
        canonical_url=url2,
        title="Introducing Claude Code 2.0 with autonomous debugging",
        excerpt="Official announcement from Anthropic introducing Claude Code 2.0.",
        language="en",
        category="ai_coding",
        entities_json=["Anthropic", "Claude", "Claude Code"],
        content_hash=compute_content_hash("Introducing Claude Code 2.0", url2),
        published_at=utc_now(),
        first_seen_at=utc_now(),
    )
    db_session.add(ri2)
    db_session.flush()
    ev2 = cluster_item_into_event(db_session, ri2, official_src)
    db_session.commit()

    assert ev2.id == ev1.id
    assert ev2.source_count == 2
    assert ev2.item_count == 2
    assert ev2.credibility_status == "official_confirmed"
    assert ev2.primary_url == url2


def test_cjk_title_strict_filter_and_trending_engagement_dampening():
    from app.pipeline.clustering import _extract_engagement

    # CJK+English mixed AI headlines must match even without whitespace around ASCII tokens
    assert is_ai_relevant("国产AI编程助手正式开源", title_only=True)
    assert is_ai_relevant("用Claude写代码一周实测体验", title_only=True)
    assert is_ai_relevant("DeepSeek发布新一代推理模型", title_only=True)

    # Off-topic forum rants with generic body words ("token", "gpu") must be rejected under title_only=True
    assert not is_ai_relevant("最近可太傻逼了", "我登录网站的 token 失效了而且显卡 gpu 报错", title_only=True)

    # Daily GitHub Trending star spikes should be dampened relative to raw HN points
    gh_eng = _extract_engagement({"stars_today": 1600})
    hn_eng = _extract_engagement({"points": 400, "num_comments": 200})
    assert gh_eng < 100
    assert hn_eng > gh_eng
