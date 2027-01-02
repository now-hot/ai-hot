from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app import scheduler
from app.config import settings
from app.crawler import cn_community, express_collector as ec, github, github_trending
from app.crawler.base import CrawledEntry, CrawlResult
from app.crawler.express_collector import sync_raw_items_into_express
from app.crawler.manager import _ingest_crawl_result, select_due_sources
from app.database import utc_now
from app.models import Event, EventItem, ExpressPost, MonitoredAccount, RawItem, Source
from app.pipeline.clustering import effective_heat_score, refresh_recent_event_heat_scores
from app.pipeline.express_classifier import (
    EXPRESS_BRIDGE_SOURCE_SLUG,
    promote_breaking_express_posts_to_events,
)
from app.routers.stream import collect_updates
from app.seed_express_accounts import seed_monitored_accounts


def _make_sourced_event(
    db,
    source: Source,
    *,
    title: str,
    slug: str | None = None,
    content_kind: str | None = None,
    credibility: str = "unverified",
    importance: float = 70.0,
    heat: float = 70.0,
    age_hours: float = 1.0,
    entities: list[str] | None = None,
    raw_metrics: dict | None = None,
) -> Event:
    now = utc_now()
    ts = now - timedelta(hours=age_hours)
    kind = content_kind or source.content_kind or "news"
    slug = slug or f"ev-{uuid4().hex[:10]}"
    ev = Event(
        slug=slug,
        title=title,
        title_zh=title,
        summary=f"{title} 完整报道摘要，包含关键基准测试与技术细节说明。",
        summary_zh=f"{title} 完整报道摘要，包含关键基准测试与技术细节说明。",
        category="model_release",
        content_kind=kind,
        credibility_status=credibility,
        importance_score=importance,
        heat_score=heat,
        entities_json=entities or ["OpenAI"],
        primary_url=f"https://example.org/{slug}",
        first_seen_at=ts,
        last_activity_at=ts,
    )
    ri = RawItem(
        source=source,
        canonical_url=f"https://example.org/{slug}",
        title=title,
        title_zh=title,
        excerpt=f"{title} 完整报道摘要，包含关键基准测试与技术细节说明。",
        content_kind=kind,
        category="model_release",
        entities_json=entities or ["OpenAI"],
        raw_metrics_json=raw_metrics or {},
        content_hash=uuid4().hex,
        published_at=ts,
        first_seen_at=ts,
    )
    ev.item_links.append(EventItem(raw_item=ri, role=source.credibility_tier or "media"))
    db.add(ev)
    return ev


def test_realtime_only_filters_non_realtime_sources_discourse_and_promo(client, db_session):
    official_src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    gh_trend_src = db_session.scalar(select(Source).where(Source.slug == "github-trending-ai"))
    hf_models_src = db_session.scalar(select(Source).where(Source.slug == "hf-trending-models"))
    pod_src = db_session.scalar(select(Source).where(Source.source_type == "podcast").limit(1))
    juejin_src = db_session.scalar(select(Source).where(Source.slug == "juejin-ai-hot"))
    assert all([official_src, gh_trend_src, hf_models_src, pod_src, juejin_src])

    ev_news = _make_sourced_event(db_session, official_src, title="OpenAI releases realtime reasoning update", credibility="official_confirmed")
    ev_gh = _make_sourced_event(
        db_session,
        gh_trend_src,
        title="GitHub Trending: acme/ai-tool (+500 stars/day)",
        credibility="community_buzz",
        raw_metrics={"repo": "acme/ai-tool", "stars_today": 500},
    )
    ev_hf = _make_sourced_event(db_session, hf_models_src, title="Hugging Face Trending Model: acme/v1", credibility="code_verified")
    ev_pod = _make_sourced_event(db_session, pod_src, title="Podcast Episode 42: AI agents", content_kind="discourse")
    ev_juejin = _make_sourced_event(db_session, juejin_src, title="掘金热榜 AI 教程", content_kind="discourse")
    # Multi-source event: github_trending PLUS official news -> must STAY in realtime feed!
    ev_mixed = _make_sourced_event(
        db_session,
        gh_trend_src,
        title="Mixed repo that also received official launch coverage",
        credibility="official_confirmed",
        raw_metrics={"repo": "openai/mixed-repo"},
    )
    ev_mixed.item_links.append(
        EventItem(
            role="official",
            raw_item=RawItem(
                source=official_src,
                canonical_url="https://openai.com/news/mixed-repo",
                title="OpenAI launches mixed-repo",
                excerpt="Official blog post with full technical documentation and benchmarks.",
                content_kind="news",
                content_hash=uuid4().hex,
                published_at=utc_now() - timedelta(hours=1),
                first_seen_at=utc_now() - timedelta(hours=1),
            ),
        )
    )
    # Promo spam must always be excluded from events listing
    ev_spam = _make_sourced_event(db_session, official_src, title="AI 代充引流日入 5000 变现课扫码领取", heat=99.0, importance=99.0)
    db_session.commit()

    rt_ids = {item["id"] for item in client.get("/api/events?realtime_only=true&hours=48").json()}
    assert ev_news.id in rt_ids
    assert ev_mixed.id in rt_ids
    assert ev_gh.id not in rt_ids
    assert ev_hf.id not in rt_ids
    assert ev_pod.id not in rt_ids
    assert ev_juejin.id not in rt_ids
    assert ev_spam.id not in rt_ids

    # Dedicated pages (/api/repos and /api/discourse) continue to serve repos and discourse posts
    repos_out = client.get("/api/repos").json()["repos"]
    assert any(r["repo"] == "acme/ai-tool" for r in repos_out)
    disc_out = client.get("/api/discourse").json()["posts"]
    assert any("掘金热榜" in p["title"] for p in disc_out)


def test_comma_separated_credibility_filter_covers_official_and_code(client, db_session):
    official_src = db_session.scalar(select(Source).where(Source.credibility_tier == "official").limit(1))
    code_src = db_session.scalar(select(Source).where(Source.credibility_tier == "code").limit(1))
    media_src = db_session.scalar(select(Source).where(Source.credibility_tier == "media").limit(1))

    ev_off = _make_sourced_event(db_session, official_src, title="Official lab model release", credibility="official_confirmed", importance=88.0)
    ev_code = _make_sourced_event(db_session, code_src, title="Claude Code v3.0 release on GitHub", credibility="code_verified", importance=86.0)
    ev_med = _make_sourced_event(db_session, media_src, title="Unverified industry rumor report", credibility="unverified", importance=84.0)
    db_session.commit()

    both = client.get("/api/events?realtime_only=true&credibility=official_confirmed,code_verified").json()
    both_ids = {item["id"] for item in both}
    assert both_ids == {ev_off.id, ev_code.id}
    assert ev_med.id not in both_ids

    # first_party_only=true still strictly restricts to official_confirmed
    strict = client.get("/api/events?first_party_only=true").json()
    assert [item["id"] for item in strict] == [ev_off.id]


def test_event_detail_lite_mode_and_on_demand_related_endpoint(client, db_session, monkeypatch):
    official_src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    code_src = db_session.scalar(select(Source).where(Source.slug == "gh-openai-codex"))

    ev_main = _make_sourced_event(
        db_session,
        official_src,
        title="OpenAI Codex Agent SDK 2.0 Launch",
        credibility="official_confirmed",
        entities=["OpenAI", "Codex"],
    )
    ev_main.deep_article_json = {"title": "Long article", "markdown": "X" * 2000}
    ev_rel = _make_sourced_event(
        db_session,
        code_src,
        title="openai/codex v2.0.0 release with Codex Agent SDK",
        credibility="code_verified",
        entities=["OpenAI", "Codex"],
        raw_metrics={"repo": "openai/codex", "stars": 12000},
    )
    db_session.commit()

    # 1. lite=true strips heavy fields & skips related/prior/profile computation
    r_lite = client.get(f"/api/events/{ev_main.id}?lite=true")
    assert r_lite.status_code == 200
    lite = r_lite.json()
    assert lite["deep_article_json"] is None
    assert lite["related_events"] == []
    assert lite["related_repos"] == []
    assert lite["prior_context"] == []
    assert lite["profile_view"] is None
    assert len(lite["timeline"]) == 1

    # 2. Default detail still returns full fields
    r_full = client.get(f"/api/events/{ev_main.id}")
    assert r_full.status_code == 200
    full = r_full.json()
    assert full["deep_article_json"]["title"] == "Long article"
    assert full["profile_view"] is not None
    assert any(r["id"] == ev_rel.id for r in full["related_events"])
    assert any(r["repo"] == "openai/codex" for r in full["related_repos"])

    # 3. Lazy /related endpoint returns related events & repos in both admin and public guest mode
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    r_rel = client.get(f"/api/events/{ev_main.id}/related")
    assert r_rel.status_code == 200
    rel_data = r_rel.json()
    assert rel_data["event_id"] == ev_main.id
    assert any(r["id"] == ev_rel.id for r in rel_data["related_events"])
    assert any(r["repo"] == "openai/codex" for r in rel_data["related_repos"])
    assert client.get("/api/events/overview").status_code == 404


@pytest.mark.asyncio
async def test_crawler_timestamps_avoid_fake_now_and_anchor_same_day_official(db_session, monkeypatch):
    fixed_now = datetime(2026, 12, 20, 18, 30, tzinfo=timezone.utc)

    # 1. GitHub Trending anchors to 12h midpoint of the 24h daily board
    gh_html = """
    <article class="Box-row">
      <h2><a href="/acme/llm-agent">acme / llm-agent</a></h2>
      <p>Open-source LLM agent framework for coding workflows.</p>
      <span itemprop="programmingLanguage">Python</span>
      <a href="/acme/llm-agent/stargazers">4,200</a>
      <span>320 stars today</span>
    </article>
    """

    async def _fake_gh_get(_client, _url, **_kw):
        return httpx.Response(200, text=gh_html)

    monkeypatch.setattr(github_trending, "safe_http_get", _fake_gh_get)
    monkeypatch.setattr(github_trending, "utc_now", lambda: fixed_now)
    gh_src = Source(slug="gh-t", name="GH", source_type="github_trending", url="https://github.com/trending", config_json={"enrich_readme": False})
    gh_res = await github_trending.fetch_github_trending_ai(gh_src)
    assert gh_res.status == "ok" and len(gh_res.entries) == 1
    assert gh_res.entries[0].published_at == fixed_now - timedelta(hours=12)
    assert gh_res.entries[0].raw_metrics["published_precision"] == "daily_board"

    # 2. Juejin undated hot-rank (ctime=0) does not fabricate utc_now()
    jj_payload = {
        "err_no": 0,
        "data": [
            {
                "content": {"content_id": "101", "title": "LLM 推理优化实战", "brief": "详细教程", "ctime": 0},
                "content_counter": {"view": 500, "like": 20, "collect": 5, "comment_count": 3, "hot_rank": 100},
                "author": {"name": "dev"},
            }
        ],
    }

    async def _fake_jj_get(_client, _url, **_kw):
        return httpx.Response(200, json=jj_payload)

    monkeypatch.setattr(cn_community, "safe_http_get", _fake_jj_get)
    monkeypatch.setattr(cn_community, "utc_now", lambda: fixed_now)
    jj_res = await cn_community.fetch_juejin(Source(slug="jj", name="JJ", source_type="juejin", url="https://api.juejin.cn/"))
    assert jj_res.status == "ok" and len(jj_res.entries) == 1
    assert jj_res.entries[0].published_at == fixed_now - timedelta(hours=18)
    assert jj_res.entries[0].raw_metrics["published_precision"] == "undated_rank"

    # 3. Same-day day-only official entry anchors to first_seen_at (`now`), while yesterday stays yesterday
    off_src = db_session.scalar(select(Source).where(Source.slug == "anthropic-news"))
    today_midnight = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_midnight = today_midnight - timedelta(days=1)
    ingest_res = _ingest_crawl_result(
        db_session,
        off_src,
        CrawlResult(
            status="ok",
            entries=[
                CrawledEntry(
                    external_id="today-day-only",
                    url="https://www.anthropic.com/news/today-launch",
                    title="Anthropic launches same-day update",
                    published_at=today_midnight,
                    raw_metrics={"published_precision": "day"},
                ),
                CrawledEntry(
                    external_id="yesterday-day-only",
                    url="https://www.anthropic.com/news/yesterday-launch",
                    title="Anthropic published yesterday update",
                    published_at=yesterday_midnight,
                    raw_metrics={"published_precision": "day"},
                ),
            ],
        ),
        duration_ms=15,
    )
    assert ingest_res["new_items"] == 2
    today_ri = db_session.scalar(select(RawItem).where(RawItem.external_id == "today-day-only"))
    yest_ri = db_session.scalar(select(RawItem).where(RawItem.external_id == "yesterday-day-only"))
    assert today_ri.raw_metrics_json["published_precision"] == "day_first_seen"
    assert abs((today_ri.first_seen_at - today_ri.published_at).total_seconds()) < 2
    assert yest_ri.raw_metrics_json["published_precision"] == "day"
    assert yest_ri.published_at.date() == yesterday_midnight.date()


def test_dynamic_heat_decay_ranking_idempotent_refresh_and_scheduler(client, db_session, monkeypatch):
    official_src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    # Stale 40h-old event still has frozen DB heat_score=95.0, while fresh 1h-old event has DB heat_score=55.0
    ev_old = _make_sourced_event(
        db_session, official_src, title="Old 40h event with stale frozen heat",
        credibility="official_confirmed", importance=80.0, heat=95.0, age_hours=40.0,
    )
    ev_new = _make_sourced_event(
        db_session, official_src, title="Fresh 1h event breaking now",
        credibility="official_confirmed", importance=78.0, heat=55.0, age_hours=1.0,
    )
    db_session.commit()

    listed = client.get("/api/events?sort=heat&hours=48&realtime_only=true").json()
    ids = [c["id"] for c in listed]
    assert ids.index(ev_new.id) < ids.index(ev_old.id)
    new_card = next(c for c in listed if c["id"] == ev_new.id)
    old_card = next(c for c in listed if c["id"] == ev_old.id)
    assert new_card["heat_score"] > old_card["heat_score"]

    # Periodic DB decay refresh updates persisted scores and is strictly idempotent
    fixed_now = utc_now()
    updated_1 = refresh_recent_event_heat_scores(db_session, lookback_hours=168, now=fixed_now)
    assert updated_1 >= 1
    db_session.refresh(ev_old)
    assert ev_old.heat_score == effective_heat_score(ev_old, now=fixed_now)
    updated_2 = refresh_recent_event_heat_scores(db_session, lookback_hours=168, now=fixed_now)
    assert updated_2 == 0

    # Scheduler registers decay_event_heat_job
    jobs = AsyncIOScheduler(timezone="UTC")
    monkeypatch.setattr(scheduler, "scheduler", jobs)
    monkeypatch.setattr(jobs, "start", lambda: None)
    scheduler.start_scheduler()
    assert jobs.get_job("decay_event_heat_job") is not None


def test_promote_breaking_express_posts_to_events_and_no_reprojection_loop(client, db_session):
    seed_monitored_accounts(db_session)
    openai_acct = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "OpenAI"))
    assert openai_acct is not None
    now = utc_now()

    breaking = ExpressPost(
        platform="x",
        external_post_id="2200000000000000001",
        canonical_url="https://x.com/OpenAI/status/2200000000000000001",
        primary_account_id=openai_acct.id,
        author_handle="OpenAI",
        author_name="OpenAI",
        author_role="company",
        author_org="OpenAI",
        is_official=True,
        original_text="Introducing GPT-6.5 Realtime with 50% lower audio latency and native tool calling across API tiers.",
        translated_text="正式推出 GPT-6.5 Realtime，语音延迟降低 50%，并在所有 API 层级原生支持工具调用。",
        language="en",
        translation_status="free_translated",
        is_ai_relevant=True,
        express_category="new_model",
        entities_json=["OpenAI", "GPT"],
        metrics_json={"likes": 3200, "views": 210000, "reposts": 540},
        importance_score=92.0,
        velocity_score=85.0,
        published_at=now - timedelta(minutes=15),
        first_seen_at=now - timedelta(minutes=14),
        last_activity_at=now - timedelta(minutes=14),
    )
    reply_noise = ExpressPost(
        platform="x",
        external_post_id="2200000000000000002",
        canonical_url="https://x.com/OpenAI/status/2200000000000000002",
        primary_account_id=openai_acct.id,
        author_handle="OpenAI",
        author_name="OpenAI",
        author_role="company",
        author_org="OpenAI",
        is_official=True,
        original_text="@someuser Thanks for reporting! We are looking into this right now and appreciate the feedback.",
        is_ai_relevant=True,
        express_category="product_launch",
        importance_score=85.0,
        published_at=now - timedelta(minutes=10),
        first_seen_at=now - timedelta(minutes=10),
        last_activity_at=now - timedelta(minutes=10),
    )
    casual_blogger = ExpressPost(
        platform="x",
        external_post_id="2200000000000000003",
        canonical_url="https://x.com/blogger/status/2200000000000000003",
        author_handle="blogger",
        author_name="Blogger",
        author_role="blogger",
        is_official=False,
        original_text="Sharing my personal thoughts on AI coding editors and why I still love terminal workflows.",
        is_ai_relevant=True,
        express_category="opinion",
        importance_score=60.0,
        published_at=now - timedelta(minutes=12),
        first_seen_at=now - timedelta(minutes=12),
        last_activity_at=now - timedelta(minutes=12),
    )
    founder_post = ExpressPost(
        platform="x",
        external_post_id="2200000000000000004",
        canonical_url="https://x.com/founder/status/2200000000000000004",
        author_handle="founder",
        author_name="Founder",
        author_role="founder",
        author_org="StartupAI",
        is_official=False,
        original_text="StartupAI just launched our open-weight reasoning model v2 with full Apache 2.0 weights on Hugging Face.",
        is_ai_relevant=True,
        express_category="new_model",
        entities_json=["Hugging Face"],
        metrics_json={"likes": 1200, "views": 95000},
        importance_score=84.0,
        published_at=now - timedelta(minutes=20),
        first_seen_at=now - timedelta(minutes=20),
        last_activity_at=now - timedelta(minutes=20),
    )
    db_session.add_all([breaking, reply_noise, casual_blogger, founder_post])
    db_session.commit()

    promoted = promote_breaking_express_posts_to_events(db_session, lookback_hours=48, limit=10)
    assert promoted == 2

    db_session.refresh(breaking)
    db_session.refresh(reply_noise)
    db_session.refresh(casual_blogger)
    db_session.refresh(founder_post)
    assert breaking.event_id is not None
    assert founder_post.event_id is not None
    assert reply_noise.event_id is None
    assert casual_blogger.event_id is None

    ev_official = db_session.get(Event, breaking.event_id)
    ev_founder = db_session.get(Event, founder_post.event_id)
    assert ev_official.credibility_status == "official_confirmed"
    assert "GPT-6.5 Realtime" in (ev_official.title_zh or "")
    # Non-official founder post must NOT be elevated to official_confirmed
    assert ev_founder.credibility_status != "official_confirmed"

    # Bridge source stays disabled so generic crawler lanes never poll it
    bridge_src = db_session.scalar(select(Source).where(Source.slug == EXPRESS_BRIDGE_SOURCE_SLUG))
    assert bridge_src is not None and bridge_src.enabled is False

    # Promoted official X announcement appears in homepage realtime feed
    rt_ids = {c["id"] for c in client.get("/api/events?realtime_only=true&hours=48").json()}
    assert breaking.event_id in rt_ids

    # Running sync_raw_items_into_express afterwards must NOT create duplicate ExpressPost rows
    before_count = len(db_session.scalars(select(ExpressPost)).all())
    sync_raw_items_into_express(db_session, lookback_days=3)
    after_count = len(db_session.scalars(select(ExpressPost)).all())
    assert after_count == before_count


def test_stream_collect_updates_only_counts_fresh_news(db_session):
    src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    since = utc_now() - timedelta(seconds=5)
    now = utc_now()

    # Old (>48h) news item & fresh discourse item should NOT trigger homepage new-item banner
    db_session.add_all([
        RawItem(
            source_id=src.id,
            canonical_url="https://example.com/old-backfill",
            title="Old backfilled post",
            content_kind="news",
            content_hash="old1",
            published_at=now - timedelta(hours=72),
            first_seen_at=now,
        ),
        RawItem(
            source_id=src.id,
            canonical_url="https://example.com/fresh-discourse",
            title="Fresh discourse post",
            content_kind="discourse",
            content_hash="disc1",
            published_at=now - timedelta(minutes=5),
            first_seen_at=now,
        ),
    ])
    db_session.commit()
    assert collect_updates(db_session, since) is None

    # Fresh (<48h) news item DOES trigger update
    db_session.add(
        RawItem(
            source_id=src.id,
            canonical_url="https://example.com/fresh-news",
            title="Breaking fresh news",
            content_kind="news",
            content_hash="news1",
            published_at=now - timedelta(minutes=2),
            first_seen_at=now,
        )
    )
    db_session.commit()
    upd = collect_updates(db_session, since)
    assert upd is not None and upd["new_items"] == 1


@pytest.mark.asyncio
async def test_github_releases_filters_prereleases_collapses_all_views_and_decays_entity_heat(
    client, db_session, monkeypatch
):
    async def _fake_repo_intel(_repo):
        return {"stars": 65000, "forks": 9000, "language": "C++", "about": "LLM inference in C/C++"}

    payload = [
        {
            "id": 1,
            "html_url": "https://github.com/QwenLM/qwen-code/releases/tag/v0.36.0-nightly.20270101",
            "tag_name": "v0.36.0-nightly.20270101",
            "name": "Release v0.36.0-nightly.20270101",
            "prerelease": False,
            "draft": False,
            "body": "Automated nightly build",
            "published_at": "2027-01-01T12:00:00Z",
        },
        {
            "id": 2,
            "html_url": "https://github.com/QwenLM/qwen-code/releases/tag/cli-rs-v0.1.0-preview.12",
            "tag_name": "cli-rs-v0.1.0-preview.12",
            "name": "cli-rs-v0.1.0-preview.12",
            "prerelease": True,
            "draft": False,
            "body": "Preview CLI build",
            "published_at": "2027-01-01T11:00:00Z",
        },
        {
            "id": 3,
            "html_url": "https://github.com/QwenLM/qwen-code/releases/tag/b13895",
            "tag_name": "b13895",
            "name": "b13895",
            "prerelease": False,
            "draft": False,
            "body": "- Added GGUF KV cache quantization optimization",
            "published_at": "2027-01-01T10:00:00Z",
        },
        {
            "id": 4,
            "html_url": "https://github.com/QwenLM/qwen-code/releases/tag/b13894",
            "tag_name": "b13894",
            "name": "b13894",
            "prerelease": False,
            "draft": False,
            "body": "- Older rolling CI build",
            "published_at": "2027-01-01T09:00:00Z",
        },
        {
            "id": 5,
            "html_url": "https://github.com/QwenLM/qwen-code/releases/tag/v0.35.0",
            "tag_name": "v0.35.0",
            "name": "v0.35.0 Stable",
            "prerelease": False,
            "draft": False,
            "body": "- Major stable release with MCP tool streaming",
            "published_at": "2027-01-01T08:00:00Z",
        },
    ]

    async def _fake_gh_get(_client, _url, **_kw):
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(github, "fetch_repo_deep_intel", _fake_repo_intel)
    monkeypatch.setattr(github, "safe_http_get", _fake_gh_get)
    gh_src = db_session.scalar(select(Source).where(Source.slug == "gh-llama-cpp"))
    res = await github.fetch_github_releases(gh_src)
    assert res.status == "ok"
    assert [e.raw_metrics["tag"] for e in res.entries] == ["b13895", "v0.35.0"]

    # Pre-existing DB rows: multiple llama.cpp builds + nightly/preview must collapse/filter in ALL homepage tabs
    b_latest = _make_sourced_event(
        db_session,
        gh_src,
        title="ggml-org/llama.cpp b13895",
        credibility="code_verified",
        importance=65.0,
        age_hours=1.0,
        entities=["llama.cpp"],
        raw_metrics={"repo": "ggml-org/llama.cpp", "tag": "b13895"},
    )
    b_older = _make_sourced_event(
        db_session,
        gh_src,
        title="ggml-org/llama.cpp b13894",
        credibility="code_verified",
        importance=64.0,
        age_hours=2.0,
        entities=["llama.cpp"],
        raw_metrics={"repo": "ggml-org/llama.cpp", "tag": "b13894"},
    )
    ev_nightly = _make_sourced_event(
        db_session,
        gh_src,
        title="QwenLM/qwen-code Release v0.36.0-nightly.20270101",
        credibility="code_verified",
        importance=75.0,
        age_hours=0.5,
        entities=["Qwen"],
        raw_metrics={"repo": "QwenLM/qwen-code", "tag": "v0.36.0-nightly.20270101"},
    )
    ev_old_entity = _make_sourced_event(
        db_session,
        gh_src,
        title="ggml-org/llama.cpp v1.0.0 major release",
        credibility="code_verified",
        importance=70.0,
        heat=95.0,
        age_hours=120.0,
        entities=["llama.cpp"],
        raw_metrics={"repo": "ggml-org/llama.cpp", "tag": "v1.0.0"},
    )
    db_session.commit()

    for query_path in (
        "/api/events?realtime_only=true&sort=recent&hours=48",
        "/api/events?realtime_only=true&sort=heat&hours=48&credibility=official_confirmed,code_verified",
        "/api/events?realtime_only=true&featured=true&hours=48",
    ):
        ids = [c["id"] for c in client.get(query_path).json()]
        assert b_latest.id in ids, query_path
        assert b_older.id not in ids, query_path
        assert ev_nightly.id not in ids, query_path

    # Entity profile endpoint returns live time-decayed heat_score rather than stale frozen 95.0
    ent_profile = client.get("/api/events/entities/llama.cpp?days=30").json()
    old_card = next(e for e in ent_profile["events"] if e["id"] == ev_old_entity.id)
    assert old_card["heat_score"] < 15.0


def test_express_promotion_rejects_fluff_and_media_filters_offtopic(client, db_session):
    seed_monitored_accounts(db_session)
    nv_acct = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "NVIDIAAI"))
    xai_acct = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "xai"))
    now = utc_now()

    fluff_new_year = ExpressPost(
        platform="x",
        external_post_id="2200000000000000901",
        canonical_url="https://x.com/NVIDIAAI/status/2200000000000000901",
        primary_account_id=nv_acct.id if nv_acct else None,
        author_handle="NVIDIAAI",
        author_name="NVIDIA AI",
        author_role="company",
        author_org="NVIDIA",
        is_official=True,
        original_text="Bringing this energy into 2027. 🔥",
        translated_text="将这种能量带入 2027 年。🔥",
        is_ai_relevant=True,
        express_category="product_launch",
        media_json=[{"type": "video", "url": "https://pbs.twimg.com/ext_tw_video/1.mp4"}],
        importance_score=76.6,
        published_at=now - timedelta(minutes=25),
        first_seen_at=now - timedelta(minutes=24),
        last_activity_at=now - timedelta(minutes=24),
    )
    fluff_congrats = ExpressPost(
        platform="x",
        external_post_id="2200000000000000902",
        canonical_url="https://x.com/NVIDIAAI/status/2200000000000000902",
        primary_account_id=nv_acct.id if nv_acct else None,
        author_handle="NVIDIAAI",
        author_name="NVIDIA AI",
        author_role="company",
        author_org="NVIDIA",
        is_official=True,
        original_text="Congrats to @River_AI_inc on River-1-Base, pretrained from scratch on NVIDIA GB300 GPUs!",
        is_ai_relevant=True,
        express_category="product_launch",
        importance_score=76.6,
        published_at=now - timedelta(minutes=20),
        first_seen_at=now - timedelta(minutes=20),
        last_activity_at=now - timedelta(minutes=20),
    )
    grok_launch = ExpressPost(
        platform="x",
        external_post_id="2200000000000000903",
        canonical_url="https://x.com/xai/status/2200000000000000903",
        primary_account_id=xai_acct.id if xai_acct else None,
        author_handle="xai",
        author_name="xAI",
        author_role="company",
        author_org="xAI",
        is_official=True,
        original_text="Introducing Grok 5, now available in beta",
        is_ai_relevant=True,
        express_category="product_launch",
        media_json=[{"type": "image", "url": "https://pbs.twimg.com/media/grok5.jpg"}],
        importance_score=88.0,
        published_at=now - timedelta(minutes=15),
        first_seen_at=now - timedelta(minutes=15),
        last_activity_at=now - timedelta(minutes=15),
    )
    db_session.add_all([fluff_new_year, fluff_congrats, grok_launch])
    db_session.commit()

    promoted = promote_breaking_express_posts_to_events(db_session, lookback_hours=48, limit=10)
    assert promoted == 1
    db_session.refresh(fluff_new_year)
    db_session.refresh(fluff_congrats)
    db_session.refresh(grok_launch)
    assert fluff_new_year.event_id is None
    assert fluff_congrats.event_id is None
    assert grok_launch.event_id is not None

    # General tech media sources enforce title_ai_filter_only on realtime homepage feed
    tc_src = db_session.scalar(select(Source).where(Source.slug == "techcrunch-ai"))
    verge_src = db_session.scalar(select(Source).where(Source.slug == "the-verge-ai"))
    assert tc_src.config_json.get("title_ai_filter_only") is True
    assert verge_src.config_json.get("title_ai_filter_only") is True

    ev_offtopic = _make_sourced_event(
        db_session,
        tc_src,
        title="How to take back control of your feeds if you insist on using social media",
    )
    ev_on_topic = _make_sourced_event(
        db_session,
        verge_src,
        title="Anthropic says it inadvertently sent chat data to third parties",
    )
    db_session.commit()

    rt_ids = {c["id"] for c in client.get("/api/events?realtime_only=true&hours=48").json()}
    assert ev_on_topic.id in rt_ids
    assert ev_offtopic.id not in rt_ids


@pytest.mark.asyncio
async def test_bsky_400_backoff_fx_early_failure_backoff_and_unconfigured_bridge_skip(db_session, monkeypatch):
    ec.reset_express_poll_state()

    # 1. Deprecated Bluesky handles are cleaned by seed_monitored_accounts
    ylecun = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "ylecun"))
    if ylecun is None:
        seed_monitored_accounts(db_session)
        ylecun = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "ylecun"))
    ylecun.bsky_actor = "ylecun.bsky.social"
    db_session.commit()
    seed_monitored_accounts(db_session)
    db_session.refresh(ylecun)
    assert ylecun.bsky_actor == ""

    # 2. Any 400/404 Bluesky actor backs off for >= 6h instead of hammering every 10m
    bad_bsky = MonitoredAccount(
        handle="badbsky",
        display_name="Bad Bsky",
        role="researcher",
        x_handle="",
        bsky_actor="nonexistent.bsky.social",
        priority=90,
        status="active",
    )
    db_session.add(bad_bsky)
    db_session.commit()

    bsky_calls: list[str] = []

    async def _fake_bsky_get(_client, url, **_kw):
        bsky_calls.append(url)
        return httpx.Response(400, json={"error": "InvalidRequest", "message": "Actor not found"})

    monkeypatch.setattr(ec, "safe_http_get", _fake_bsky_get)
    s1 = await ec.fetch_bsky_monitored_accounts(db_session, [bad_bsky])
    assert s1["accounts_polled"] == 1 and len(bsky_calls) == 1
    assert bad_bsky.connector_state_json["bsky"]["fail_streak"] == 1
    bsky_calls.clear()
    s2 = await ec.fetch_bsky_monitored_accounts(db_session, [bad_bsky])
    assert s2["accounts_polled"] == 0 and bsky_calls == []

    # 3. FxTwitter: early-cycle 500 account (polled BEFORE first 200 OK) gets backed off once cycle has a success,
    #    and media-rescued account skips middle ?with_replies=1 on next poll within 30m while still probing /statuses
    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_fxtwitter_force", True)
    monkeypatch.setattr(settings, "x_fxtwitter_request_interval_seconds", 0.0)

    early_broken = MonitoredAccount(
        handle="EarlyBroken500",
        display_name="Early Broken",
        role="company",
        x_handle="EarlyBroken500",
        priority=100,
        status="active",
        connector_state_json={"fx": {"rest_id": "999001", "schema_ver": 2}},
    )
    media_rescued = MonitoredAccount(
        handle="MediaRescuedAcct",
        display_name="Media Rescued",
        role="company",
        x_handle="MediaRescuedAcct",
        priority=95,
        status="active",
        connector_state_json={"fx": {"rest_id": "999002", "schema_ver": 2}},
    )
    db_session.add_all([early_broken, media_rescued])
    db_session.commit()

    fx_calls: list[str] = []

    async def _fake_fx_get(_client, url, **_kw):
        fx_calls.append(url)
        if "id:999002/media" in url:
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "results": [
                        {
                            "id": "2137000000000009999",
                            "text": "Official GPU inference benchmark announcement.",
                            "created_timestamp": int(utc_now().timestamp()),
                            "author": {"id": "999002", "screen_name": "MediaRescuedAcct", "name": "Media Rescued"},
                        }
                    ],
                },
            )
        return httpx.Response(500, json={"code": 500})

    monkeypatch.setattr(ec, "safe_http_get", _fake_fx_get)
    fx_res1 = await ec.fetch_x_fxtwitter_accounts(db_session, [early_broken, media_rescued])
    assert fx_res1 == {"accounts_polled": 2, "new_posts": 1, "failed": 1}
    db_session.refresh(early_broken)
    db_session.refresh(media_rescued)
    assert early_broken.connector_state_json["fx"].get("backoff_until") is not None
    assert media_rescued.connector_state_json["fx"].get("preferred_mode") is None
    assert media_rescued.connector_state_json["fx"].get("media_rescued_at") is not None

    # Advance media_rescued past its 4m poll interval (<30m): early_broken stays backed off,
    # and media_rescued probes /statuses then jumps straight to /media without wasting ?with_replies=1
    past_5m = utc_now() - timedelta(minutes=5)
    media_rescued.last_fetched_at = past_5m
    ec._fx_last_polled_at[media_rescued.id] = past_5m
    db_session.commit()
    fx_calls.clear()

    fx_res2 = await ec.fetch_x_fxtwitter_accounts(db_session, [early_broken, media_rescued])
    assert fx_res2 == {"accounts_polled": 1, "new_posts": 0, "failed": 0}
    assert not any("id:999001" in u for u in fx_calls)
    assert any("id:999002/statuses?count=" in u for u in fx_calls)
    assert any("id:999002/media" in u for u in fx_calls)
    assert not any("with_replies=1" in u for u in fx_calls)

    # 4. Unconfigured rsshub_bridge sources are skipped by select_due_sources even if enabled=True in legacy DBs
    monkeypatch.setattr(settings, "rsshub_base_url", "")
    bridge_src = db_session.scalar(select(Source).where(Source.source_type == "rsshub_bridge").limit(1))
    bridge_src.enabled = True
    bridge_src.last_fetched_at = None
    db_session.commit()
    due_slugs = {s.slug for s in select_due_sources(db_session)}
    assert bridge_src.slug not in due_slugs


def test_high_heat_x_people_seeded_and_promoted_with_author_attribution(client, db_session):
    from app.pipeline.quota import event_source_key

    seed_monitored_accounts(db_session)
    for expected_handle, expected_rest_id in (
        ("SpaceXSI", "1661523610111193088"),
        ("ilyasut", "1720046887"),
        ("mustafasuleyman", "2314443930"),
        ("drfeifei", "130745589"),
        ("GergelyOrosz", "30192824"),
        ("Trinkle23897", "2593208798"),
        ("poteto", "2832427459"),
        ("localhost_4173", "974517717200875529"),
    ):
        acct = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == expected_handle))
        assert acct is not None and acct.status == "active", expected_handle
        assert acct.connector_state_json["fx"]["rest_id"] == expected_rest_id

    now = utc_now()
    stale_ev = Event(
        slug=f"stale-old-ev-{uuid4().hex[:6]}",
        title="Four-day-old stale discussion thread",
        summary="Old thread outside 48h window.",
        category="industry",
        content_kind="discourse",
        credibility_status="community_buzz",
        importance_score=50.0,
        heat_score=10.0,
        last_activity_at=now - timedelta(hours=96),
    )
    db_session.add(stale_ev)
    db_session.flush()

    tibo_viral = ExpressPost(
        platform="x",
        external_post_id="2200000000000001101",
        canonical_url="https://x.com/thsottiaux/status/2200000000000001101",
        author_handle="thsottiaux",
        author_name="Tibo (Thibault Sottiaux)",
        author_role="researcher",
        author_org="OpenAI",
        is_official=False,
        original_text="On OpenAI Codex CLI performance: we landed a new sandboxed execution path cutting agent tool latency in half.",
        translated_text="关于 OpenAI Codex CLI 性能：我们上线了新的沙箱执行路径，将智能体工具调用延迟降低了一半。",
        is_ai_relevant=True,
        express_category="opinion",
        entities_json=["OpenAI", "Codex"],
        metrics_json={"likes": 13846, "views": 2833380, "reposts": 610},
        repost_accounts_count=2,
        importance_score=84.5,
        published_at=now - timedelta(hours=3),
        first_seen_at=now - timedelta(hours=3),
        last_activity_at=now - timedelta(hours=3),
    )
    # Simulate a viral post that had been loosely backlinked (`event_id != None`, `raw_item_id == None`) to a >48h stale event
    varun_backlinked = ExpressPost(
        platform="x",
        external_post_id="2200000000000001102",
        canonical_url="https://x.com/_mohansolo/status/2200000000000001102",
        author_handle="_mohansolo",
        author_name="Varun Mohan",
        author_role="founder",
        author_org="Google DeepMind",
        is_official=False,
        event_id=stale_ev.id,
        raw_item_id=None,
        original_text="Hey folks, resetting all Gemini Antigravity coding agent quotas for developers starting right now.",
        translated_text="大家好，从现在起我们将为开发者全面重置 Gemini Antigravity 编程智能体配额。",
        is_ai_relevant=True,
        express_category="opinion",
        entities_json=["Google", "Gemini"],
        metrics_json={"likes": 12997, "views": 820876, "reposts": 420},
        repost_accounts_count=3,
        importance_score=88.9,
        published_at=now - timedelta(hours=2),
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=2),
    )
    # Huge-likes NON-AI rant by a founder must NEVER leak onto the AI homepage
    elon_offtopic = ExpressPost(
        platform="x",
        external_post_id="2200000000000001103",
        canonical_url="https://x.com/elonmusk/status/2200000000000001103",
        author_handle="elonmusk",
        author_name="Elon Musk",
        author_role="founder",
        author_org="xAI",
        is_official=False,
        original_text="The New York Times is truly the worst rag that has ever stained the face of the Earth and deserves zero trust.",
        is_ai_relevant=True,
        express_category="opinion",
        metrics_json={"likes": 285840, "views": 10673696},
        repost_accounts_count=2,
        importance_score=80.9,
        published_at=now - timedelta(hours=1),
        first_seen_at=now - timedelta(hours=1),
        last_activity_at=now - timedelta(hours=1),
    )
    # Vague philosophy quote-reaction with no AI terms in own body must NOT leak onto homepage
    elon_vague_quote = ExpressPost(
        platform="x",
        external_post_id="2200000000000001104",
        canonical_url="https://x.com/elonmusk/status/2200000000000001104",
        author_handle="elonmusk",
        author_name="Elon Musk",
        author_role="founder",
        author_org="xAI",
        is_official=False,
        original_text="Only by rigorously pursuing the truth can you understand the Universe.",
        quoted_post_json={"author_handle": "xai", "text": "Introducing Grok 5 frontier model benchmarks."},
        is_ai_relevant=True,
        express_category="opinion",
        metrics_json={"likes": 23437, "views": 1366699},
        importance_score=66.9,
        published_at=now - timedelta(hours=1),
        first_seen_at=now - timedelta(hours=1),
        last_activity_at=now - timedelta(hours=1),
    )
    db_session.add_all([tibo_viral, varun_backlinked, elon_offtopic, elon_vague_quote])
    db_session.commit()

    promoted = promote_breaking_express_posts_to_events(db_session, lookback_hours=48, limit=10)
    assert promoted == 2
    db_session.refresh(tibo_viral)
    db_session.refresh(varun_backlinked)
    db_session.refresh(elon_offtopic)
    db_session.refresh(elon_vague_quote)
    assert tibo_viral.raw_item_id is not None and tibo_viral.event_id is not None
    assert varun_backlinked.raw_item_id is not None and varun_backlinked.event_id != stale_ev.id
    assert elon_offtopic.raw_item_id is None and elon_offtopic.event_id is None
    assert elon_vague_quote.raw_item_id is None and elon_vague_quote.event_id is None

    ev_tibo = db_session.get(Event, tibo_viral.event_id)
    ev_varun = db_session.get(Event, varun_backlinked.event_id)
    assert event_source_key(ev_tibo) != event_source_key(ev_varun)
    assert (ev_varun.title_zh or "").startswith("Varun Mohan:")

    feed = client.get("/api/events?realtime_only=true&hours=48").json()
    by_id = {c["id"]: c for c in feed}
    assert tibo_viral.event_id in by_id
    assert varun_backlinked.event_id in by_id
    assert by_id[tibo_viral.event_id]["source_names"] == ["X · Tibo (@thsottiaux)"]
    assert by_id[varun_backlinked.event_id]["source_names"] == ["X · Varun Mohan (@_mohansolo)"]
