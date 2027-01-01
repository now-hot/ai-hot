from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app import scheduler
from app.config import settings
from app.crawler import cn_community, github_trending
from app.crawler.base import CrawledEntry, CrawlResult
from app.crawler.express_collector import sync_raw_items_into_express
from app.crawler.manager import _ingest_crawl_result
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
