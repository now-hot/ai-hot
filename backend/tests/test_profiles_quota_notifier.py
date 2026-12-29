from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select

from app.config import settings
from app.crawler import express_collector as ec
from app.integrations import notifier
from app.models import DailyEdition, Event, EventItem, FetchRun, MonitoredAccount, RawItem, Source
from app.pipeline.digest import generate_digest_markdown
from app.pipeline.history_context import find_prior_context
from app.pipeline.profiles import build_event_profile_view, get_profile, list_profiles, rank_events_for_profile
from app.pipeline.quota import balance_events


def _make_event(
    db,
    *,
    title: str,
    source: Source,
    category: str = "model_release",
    importance: float = 80.0,
    entities: list[str] | None = None,
    published: datetime | None = None,
    primary_url: str | None = None,
    summary: str = "官方发布新版本并公开完整 API 文档与基准评测数据。",
) -> Event:
    ts = published or datetime.now(timezone.utc)
    url = primary_url or f"https://example.com/news/{uuid4().hex[:8]}"
    ev = Event(
        slug=f"ev-{uuid4().hex[:8]}",
        title=title,
        title_zh=title,
        summary=summary,
        summary_zh=summary,
        category=category,
        content_kind="news",
        credibility_status="official_confirmed",
        importance_score=importance,
        heat_score=importance,
        entities_json=entities or ["OpenAI"],
        primary_url=url,
        first_seen_at=ts,
        last_activity_at=ts,
    )
    ri = RawItem(
        source=source,
        canonical_url=url,
        title=title,
        title_zh=title,
        excerpt=summary,
        excerpt_zh=summary,
        content_kind="news",
        category=category,
        content_hash=uuid4().hex,
        published_at=ts,
        first_seen_at=ts,
    )
    ev.item_links.append(EventItem(raw_item=ri, role="official"))
    db.add(ev)
    return ev


def test_quota_balances_source_category_and_platform_share(db_session):
    sources = db_session.scalars(select(Source).limit(3)).all()
    s1, s2, s3 = sources[0], sources[1], sources[2]
    now = datetime.now(timezone.utc)

    # 4 events from s1 (same source & category), plus 2 from s2/s3 in different categories
    events = [
        _make_event(db_session, title=f"S1 Model {i}", source=s1, category="model_release", importance=95 - i, published=now)
        for i in range(4)
    ]
    events.append(
        _make_event(db_session, title="S2 Coding Release", source=s2, category="ai_coding", importance=80, published=now)
    )
    events.append(
        _make_event(db_session, title="S3 Agent Release", source=s3, category="agent", importance=79, published=now)
    )
    # 3 X-platform events
    for i in range(3):
        events.append(
            _make_event(
                db_session,
                title=f"X Post {i}",
                source=s3,
                category="industry",
                importance=85 - i,
                primary_url=f"https://x.com/openai/status/{2137000000000000100 + i}",
                published=now,
            )
        )
    db_session.commit()

    strict_pick = balance_events(
        events,
        limit=6,
        max_per_source=2,
        max_per_category=2,
        max_platform_share=0.35,  # floor(6 * 0.35) = 2 max X posts
        strict=True,
    )
    s1_count = sum(1 for e in strict_pick if e.title.startswith("S1 Model"))
    x_count = sum(1 for e in strict_pick if "x.com/" in e.primary_url)
    assert s1_count <= 2
    assert x_count <= 2
    assert any(e.title == "S2 Coding Release" for e in strict_pick)
    assert any(e.title == "S3 Agent Release" for e in strict_pick)


def test_processing_profiles_and_30_day_history_context(client, db_session):
    profiles = list_profiles()
    assert [p["id"] for p in profiles] == ["news", "creator", "research"]
    assert get_profile("creator").prompt_markdown
    assert get_profile("research").prompt_markdown

    src = db_session.scalar(select(Source).limit(1))
    now = datetime.now(timezone.utc)
    prior_ev = _make_event(
        db_session,
        title="Anthropic 预览 Claude Code MCP 权限沙箱原型",
        source=src,
        category="ai_coding",
        importance=88,
        entities=["Anthropic", "Claude Code", "MCP"],
        published=now - timedelta(days=10),
        summary="Anthropic 首次公开 Claude Code MCP 沙箱原型，展示多工具权限隔离机制。",
    )
    db_session.flush()
    db_session.add(
        DailyEdition(
            edition_date=(now - timedelta(days=10)).date(),
            markdown="# AI HOT 日报",
            event_ids=[prior_ev.id],
            created_at=now - timedelta(days=10),
        )
    )
    current_ev = _make_event(
        db_session,
        title="Anthropic 正式发布 Claude Code 2.0 与生产级 MCP 护栏",
        source=src,
        category="ai_coding",
        importance=95,
        entities=["Anthropic", "Claude Code", "MCP"],
        published=now - timedelta(hours=1),
        primary_url="https://github.com/anthropics/claude-code",
        summary="Anthropic 正式开源 Claude Code 2.0，延迟降低 42%，支持生产级 MCP 沙箱护栏。",
    )
    research_ev = _make_event(
        db_session,
        title="arXiv 论文：Test-Time Compute 推理扩展定律",
        source=src,
        category="research",
        importance=86,
        entities=["DeepSeek"],
        published=now - timedelta(hours=2),
        primary_url="https://arxiv.org/abs/2612.01234",
        summary="论文验证 32K 上下文下测试时算力缩放规律，评测提升 18.5%。",
    )
    db_session.commit()

    # 1. History context retrieval (30-day window + edition_date tag)
    history = find_prior_context(db_session, current_ev, lookback_days=30)
    assert len(history) == 1
    assert history[0]["event_id"] == prior_ev.id
    assert history[0]["edition_date"] == (now - timedelta(days=10)).date().isoformat()

    # 2. Profile views (creator & research)
    creator_view = build_event_profile_view(current_ev, "creator", prior_context=history)
    assert creator_view["profile"] == "creator"
    assert creator_view["topic_hook"]
    assert len(creator_view["angles"]) >= 2
    assert creator_view["controversy_points"]
    assert "【选题钩子】" in creator_view["studio_seed"]

    research_view = build_event_profile_view(research_ev, "research")
    assert research_view["profile"] == "research"
    assert any(r["kind"] == "paper" for r in research_view["papers_and_repos"])

    # 3. Profile re-ranking boosts research papers for research profile
    ranked_research = rank_events_for_profile([current_ev, research_ev], "research", limit=2)
    assert ranked_research[0].id == current_ev.id or ranked_research[0].id == research_ev.id

    # 4. Digest Markdown renders creator fields & 30-day prior context
    creator_digest = generate_digest_markdown(
        db_session,
        window_hours=24,
        limit=6,
        profile="creator",
        preview=True,
        as_of=now,
    )
    assert "创作者选题版" in creator_digest.title
    assert "选题钩子" in creator_digest.markdown_content
    assert "近 30 天前情" in creator_digest.markdown_content

    # 5. API endpoints expose profiles, profile_view, prior_context, and ETag 304
    r_prof = client.get("/api/digests/profiles")
    assert r_prof.status_code == 200
    assert len(r_prof.json()["profiles"]) == 3
    etag = r_prof.headers.get("etag")
    assert etag
    r_304 = client.get("/api/digests/profiles", headers={"If-None-Match": etag})
    assert r_304.status_code == 304

    r_ev = client.get(f"/api/events/{current_ev.id}?profile=creator")
    assert r_ev.status_code == 200
    ev_data = r_ev.json()
    assert ev_data["profile_view"]["profile"] == "creator"
    assert len(ev_data["prior_context"]) == 1

    r_brief = client.get("/api/editions/intraday?profile=creator")
    assert r_brief.status_code == 200
    brief = r_brief.json()["brief"]
    assert brief["profile"]["id"] == "creator"
    assert brief["headlines"][0]["profile_view"]["profile"] == "creator"


def test_webhook_notifier_retries_and_skips_when_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "feishu_webhook_url", SecretStr(""))
    monkeypatch.setattr(settings, "telegram_bot_token", SecretStr(""))
    monkeypatch.setattr(settings, "telegram_chat_id", "")

    res_skip = asyncio.run(notifier.send_webhook_message("Title", "Body"))
    assert res_skip["skipped"] is True

    calls: list[tuple[str, dict]] = []
    attempts = {"feishu": 0}

    class _FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
            self.content = b"{}"

        def json(self):
            return self._body

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json=None):
            calls.append((url, json))
            if "feishu" in url:
                attempts["feishu"] += 1
                if attempts["feishu"] == 1:
                    return _FakeResp(502, {})
                return _FakeResp(200, {"code": 0})
            return _FakeResp(200, {"ok": True})

    monkeypatch.setattr(notifier.httpx, "AsyncClient", lambda **k: _FakeClient())
    monkeypatch.setattr(settings, "feishu_webhook_url", SecretStr("https://open.feishu.cn/open-apis/bot/v2/hook/test"))
    monkeypatch.setattr(settings, "telegram_bot_token", SecretStr("12345:abc"))
    monkeypatch.setattr(settings, "telegram_chat_id", "-100123456")

    res = asyncio.run(notifier.send_webhook_message("AI HOT 日报", "核心内容", kind="daily_edition"))
    assert res["skipped"] is False
    assert set(res["sent"]) == {"feishu", "telegram"}
    assert res["failed"] == []
    assert attempts["feishu"] == 2  # retried transient 502 once and succeeded


def test_health_connectors_and_sources_health_panel(client, db_session, monkeypatch):
    ec.reset_express_poll_state()
    src = db_session.scalar(select(Source).limit(1))
    src.consecutive_failures = 3
    src.last_error = "HTTP 503"
    db_session.add(
        FetchRun(
            source_id=src.id,
            status="error",
            fetched_count=0,
            new_items_count=0,
            duration_ms=420,
            error_message="HTTP 503",
        )
    )
    db_session.commit()

    # Simulate 3 consecutive degraded fxtwitter cycles -> status turns degraded
    acct = MonitoredAccount(
        handle="DegradedTest",
        display_name="DegradedTest",
        role="company",
        x_handle="DegradedTest",
        priority=100,
        status="active",
    )
    db_session.add(acct)
    db_session.commit()

    class _Resp503:
        status_code = 503
        def json(self):
            return {}

    class _Client:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            return False

    async def fake_get(*a, **k):
        return _Resp503()

    monkeypatch.setattr(ec, "safe_http_get", fake_get)
    monkeypatch.setattr(ec, "build_http_client", lambda *a, **k: _Client())
    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_fxtwitter_force", False)
    monkeypatch.setattr(settings, "x_bearer_token", SecretStr(""))
    monkeypatch.setattr(settings, "x_provider_base_url", "")

    for _ in range(3):
        asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    fx = r_health.json()["connectors"]["x_fxtwitter"]
    assert fx["status"] == "degraded"
    assert fx["consecutive_degraded_cycles"] == 3

    r_metrics = client.get("/api/sources/metrics")
    assert r_metrics.status_code == 200
    metrics = r_metrics.json()
    assert metrics["connectors"]["x_fxtwitter"]["status"] == "degraded"
    failing = [s for s in metrics["sources_health"] if s["source_id"] == src.id]
    assert failing and failing[0]["health_status"] == "failing"
    assert failing[0]["consecutive_failures"] == 3
    assert metrics["health_summary"]["failing"] >= 1


def test_source_metrics_per_source_sampling_and_error_formatting(client, db_session):
    import httpx
    from datetime import timedelta
    from app.crawler.base import format_crawler_error
    from app.crawler.security import UnsafeUrlError
    from app.database import utc_now
    from app.seed_sources import seed_initial_sources

    # Empty-message transport exceptions still produce a clear non-empty error string
    assert format_crawler_error(httpx.ReadTimeout("")) == "ReadTimeout"
    assert format_crawler_error(httpx.ConnectError("connection refused")) == "ConnectError: connection refused"
    assert format_crawler_error(UnsafeUrlError("域名被拦截")) == "域名被拦截"

    sources = db_session.scalars(select(Source).where(Source.enabled.is_(True)).limit(3)).all()
    assert len(sources) == 3
    noisy_src, quiet_src, pending_src = sources
    now = utc_now()

    # Quiet source had 4 runs (1 ok, 3 errors -> 25% -> failing) long before 210 noisy runs
    quiet_src.consecutive_failures = 0
    quiet_src.last_success_at = now - timedelta(hours=10)
    for idx, st in enumerate(("ok", "error", "error", "error")):
        db_session.add(
            FetchRun(
                source_id=quiet_src.id,
                started_at=now - timedelta(hours=12 - idx),
                status=st,
                fetched_count=1 if st == "ok" else 0,
                new_items_count=0,
                duration_ms=100,
            )
        )
    # 210 newer runs on noisy_src exceed the global 200-run window
    noisy_src.last_success_at = now
    for idx in range(210):
        db_session.add(
            FetchRun(
                source_id=noisy_src.id,
                started_at=now - timedelta(seconds=210 - idx),
                status="ok",
                fetched_count=2,
                new_items_count=0,
                duration_ms=50,
            )
        )
    pending_src.last_success_at = None
    pending_src.consecutive_failures = 0
    db_session.commit()

    metrics = client.get("/api/sources/metrics").json()
    by_id = {s["source_id"]: s for s in metrics["sources_health"]}
    assert by_id[quiet_src.id]["sampled_runs"] == 4
    assert by_id[quiet_src.id]["success_rate_pct"] == 25.0
    assert by_id[quiet_src.id]["health_status"] == "failing"
    assert by_id[noisy_src.id]["sampled_runs"] == 10
    assert by_id[noisy_src.id]["health_status"] == "healthy"
    assert by_id[pending_src.id]["sampled_runs"] == 0
    assert by_id[pending_src.id]["success_rate_pct"] is None
    assert by_id[pending_src.id]["health_status"] == "pending"

    # Deprecated built-in feed URLs auto-upgrade via seed_initial_sources while custom URLs stay intact
    ms = db_session.scalar(select(Source).where(Source.slug == "microsoft-ai-blog"))
    lc = db_session.scalar(select(Source).where(Source.slug == "langchain-blog"))
    ms.url = "https://blogs.microsoft.com/ai/feed/"
    ms.consecutive_failures = 4
    ms.last_error = "HTTP 410"
    lc.url = "https://custom.example.com/my-langchain-rss"
    db_session.commit()

    seed_initial_sources(db_session)
    db_session.refresh(ms)
    db_session.refresh(lc)
    assert ms.url == "https://blogs.microsoft.com/blog/tag/ai/feed/"
    assert ms.consecutive_failures == 0
    assert ms.last_error is None
    assert lc.url == "https://custom.example.com/my-langchain-rss"
