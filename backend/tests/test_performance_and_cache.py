"""Regression tests for response caching, compact serialization, viral_only filtering, and DB indexes."""
from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import inspect

from app.cache import clear_all_caches
from app.config import settings
from app.database import utc_now
from app.models import Event, ExpressPost
from app.pipeline.weekly_brief import ensure_weekly_snapshot


def test_events_compact_mode_slashes_payload_while_detail_stays_complete(client, db_session):
    now = utc_now()
    ev = Event(
        slug="compact-test-event",
        title="OpenAI launches GPT-6 Turbo",
        title_zh="OpenAI 发布 GPT-6 Turbo",
        summary="OpenAI introduced GPT-6 Turbo with 2x throughput and 50% lower API pricing.",
        summary_zh="OpenAI 发布 GPT-6 Turbo，吞吐翻倍且 API 降价 50%。",
        category="model_release",
        content_kind="news",
        credibility_status="official_confirmed",
        importance_score=92.0,
        heat_score=90.0,
        entities_json=["OpenAI", "GPT"],
        ai_analysis_json={
            "one_liner_zh": "吞吐翻倍且降价 50%。",
            "core_change": "新一代推理架构上线。",
            "industry_impact": "A" * 1500,
            "developer_impact": "B" * 1500,
        },
        deep_brief_json={
            "one_liner_zh": "深度提炼一句话",
            "hard_signals": ["2x throughput", "50% lower", "128K", "GA", "extra"],
            "detailed_paragraphs_zh": ["段落一" * 400, "段落二" * 400],
            "opinion_synthesis": [{"author": "dev1", "quote_zh": "评论" * 200}],
            "repo_intel": {"repo": "openai/gpt6-sdk", "readme_overview_zh": "R" * 1000},
        },
        deep_article_json={
            "title": "深度长文标题",
            "markdown": "M" * 4000,
            "sections": [{"id": "sec-1", "heading": "H1", "body_md": "X" * 3000}],
        },
        first_seen_at=now - timedelta(hours=1),
        last_activity_at=now - timedelta(minutes=10),
    )
    db_session.add(ev)
    db_session.commit()

    # 1. Compact list mode strips giant deep_article_json and bulky deep_brief/ai fields
    r_compact = client.get("/api/events?sort=heat&hours=48&limit=10&compact=true")
    assert r_compact.status_code == 200
    cards = r_compact.json()
    card = next(c for c in cards if c["id"] == ev.id)
    assert card["deep_article_json"] is None
    assert card["deep_brief_json"] == {
        "one_liner_zh": "深度提炼一句话",
        "hard_signals": ["2x throughput", "50% lower", "128K", "GA"],
        "repo_intel": {"repo": "openai/gpt6-sdk"},
    }
    assert card["ai_analysis_json"] == {
        "one_liner_zh": "吞吐翻倍且降价 50%。",
        "core_change": "新一代推理架构上线。",
    }
    assert card["has_repo_intel"] is True
    assert card["discussion_count"] == 1

    # 2. Default (non-compact) list still drops giant deep_article_json while keeping deep_brief_json
    r_default = client.get("/api/events?sort=heat&hours=48&limit=10")
    assert r_default.status_code == 200
    default_card = next(c for c in r_default.json() if c["id"] == ev.id)
    assert default_card["deep_article_json"] is None
    assert len(default_card["deep_brief_json"]["detailed_paragraphs_zh"]) == 2

    # 3. Event detail endpoint preserves the full deep_brief_json, ai_analysis_json, and deep_article_json
    r_detail = client.get(f"/api/events/{ev.id}")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["deep_article_json"]["title"] == "深度长文标题"
    assert len(detail["deep_brief_json"]["detailed_paragraphs_zh"]) == 2
    assert len(detail["ai_analysis_json"]["industry_impact"]) == 1500


def test_express_server_side_viral_only_filter_and_counts(client, db_session):
    now = utc_now()
    viral_post = ExpressPost(
        platform="x",
        external_post_id=f"viral-{uuid4().hex[:8]}",
        canonical_url="https://x.com/OpenAI/status/9000000001",
        author_handle="OpenAI",
        author_name="OpenAI",
        author_role="company",
        is_official=True,
        original_text="Launching GPT-6 today for all API developers.",
        translated_text="今天向所有 API 开发者推出 GPT-6。",
        is_ai_relevant=True,
        express_category="new_model",
        metrics_json={"likes": 4200, "views": 180000},
        importance_score=90.0,
        published_at=now - timedelta(minutes=25),
        first_seen_at=now - timedelta(minutes=20),
        last_activity_at=now - timedelta(minutes=20),
    )
    quiet_post = ExpressPost(
        platform="x",
        external_post_id=f"quiet-{uuid4().hex[:8]}",
        canonical_url="https://x.com/someblogger/status/9000000002",
        author_handle="someblogger",
        author_name="Some Blogger",
        author_role="blogger",
        is_official=False,
        original_text="Testing out an AI prompt tweak this afternoon.",
        translated_text="今天下午测试了一个 AI 提示词小技巧。",
        is_ai_relevant=True,
        express_category="opinion",
        metrics_json={"likes": 5, "views": 120},
        importance_score=35.0,
        published_at=now - timedelta(hours=3),
        first_seen_at=now - timedelta(hours=3),
        last_activity_at=now - timedelta(hours=3),
    )
    db_session.add_all([viral_post, quiet_post])
    db_session.commit()

    r_viral = client.get("/api/express?date=today&viral_only=true&limit=50")
    assert r_viral.status_code == 200
    body_v = r_viral.json()
    assert body_v["viral_only"] is True
    assert body_v["stats"]["viral_filtered_count"] >= 1
    assert body_v["stats"]["unique_filtered_count"] >= 2
    assert all(p["is_viral"] for p in body_v["posts"])
    assert any(p["post_id"] == viral_post.id for p in body_v["posts"])
    assert not any(p["post_id"] == quiet_post.id for p in body_v["posts"])

    r_all = client.get("/api/express?date=today&viral_only=false&limit=50")
    assert r_all.status_code == 200
    body_a = r_all.json()
    assert any(p["post_id"] == quiet_post.id for p in body_a["posts"])


def test_public_response_cache_hit_304_cors_and_auth_bypass(client, db_session, monkeypatch):
    clear_all_caches()
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "response_cache_enabled", True)

    headers = {"Origin": "http://127.0.0.1:3002"}

    # 1. First anonymous GET is a MISS and populates the public cache
    r1 = client.get("/api/digests/profiles", headers=headers)
    assert r1.status_code == 200
    assert r1.headers.get("x-app-cache") == "MISS"
    assert "public," in (r1.headers.get("cache-control") or "")
    assert "app;dur=" in (r1.headers.get("server-timing") or "")
    assert "origin" in (r1.headers.get("vary") or "").lower()
    etag = r1.headers["etag"]

    # 2. Second anonymous GET is a HIT and preserves CORS headers + Vary: Origin
    r2 = client.get("/api/digests/profiles", headers=headers)
    assert r2.status_code == 200
    assert r2.headers.get("x-app-cache") == "HIT"
    assert r2.headers.get("etag") == etag
    assert r2.headers.get("access-control-allow-origin") == "http://127.0.0.1:3002"
    assert "origin" in (r2.headers.get("vary") or "").lower()

    # 3. Conditional If-None-Match hits cache and returns 304 immediately
    r3 = client.get("/api/digests/profiles", headers={**headers, "If-None-Match": etag})
    assert r3.status_code == 304
    assert r3.headers.get("x-app-cache") == "HIT"

    # 4. Authenticated cookie requests NEVER touch or serve from public cache
    r_auth = client.get("/api/digests/profiles", headers={"Cookie": "__Host-aihot-admin=fake"})
    assert r_auth.status_code == 200
    assert r_auth.headers.get("x-app-cache") == "BYPASS"
    assert "private," in (r_auth.headers.get("cache-control") or "")

    clear_all_caches()


def test_weekly_snapshot_reuses_fresh_payload_and_refreshes_on_new_event(db_session):
    now = utc_now()
    ev1 = Event(
        slug="wk-ev-1",
        title="Anthropic releases Claude 4.5 Sonnet",
        title_zh="Anthropic 发布 Claude 4.5 Sonnet",
        summary="Anthropic released Claude 4.5 Sonnet with major coding improvements.",
        summary_zh="Anthropic 发布 Claude 4.5 Sonnet，编程能力大幅提升。",
        category="model_release",
        content_kind="news",
        credibility_status="official_confirmed",
        importance_score=90.0,
        heat_score=85.0,
        entities_json=["Anthropic", "Claude"],
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=2),
    )
    db_session.add(ev1)
    db_session.commit()

    p1 = ensure_weekly_snapshot(db_session, week_key="current", now=now)
    # Second call 10s later with no new events returns exact same generated_at without rebuilding
    p2 = ensure_weekly_snapshot(db_session, week_key="current", now=now + timedelta(seconds=10))
    assert p2["generated_at"] == p1["generated_at"]

    # Adding a newer event invalidates fingerprint and triggers a fresh rebuild
    ev2 = Event(
        slug="wk-ev-2",
        title="DeepSeek open-sources R2 reasoning model",
        title_zh="DeepSeek 开源 R2 推理模型",
        summary="DeepSeek released R2 open weights under MIT license.",
        summary_zh="DeepSeek 以 MIT 协议开源 R2 推理模型权重。",
        category="opensource",
        content_kind="news",
        credibility_status="code_verified",
        importance_score=91.0,
        heat_score=88.0,
        entities_json=["DeepSeek"],
        first_seen_at=now + timedelta(seconds=20),
        last_activity_at=now + timedelta(seconds=20),
    )
    db_session.add(ev2)
    db_session.commit()

    p3 = ensure_weekly_snapshot(db_session, week_key="current", now=now + timedelta(seconds=25))
    assert p3["generated_at"] != p1["generated_at"]
    assert ev2.id in p3["event_ids"]


def test_performance_composite_indexes_created(db_session):
    inspector = inspect(db_session.get_bind())
    ev_indexes = {idx["name"] for idx in inspector.get_indexes("events")}
    exp_indexes = {idx["name"] for idx in inspector.get_indexes("express_posts")}
    fr_indexes = {idx["name"] for idx in inspector.get_indexes("fetch_runs")}
    assert "ix_events_kind_activity" in ev_indexes
    assert "ix_events_act_heat" in ev_indexes
    assert "ix_express_ai_pub" in exp_indexes
    assert "ix_fetch_runs_finished_at" in fr_indexes
