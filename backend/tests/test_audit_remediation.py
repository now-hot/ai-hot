"""Regression tests for multi-agent deep architecture audit remediations (v2.1)."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select

from app.ai import analyzer
from app.ai.provider import AiProviderConfig
from app.config import settings
from app.crawler import express_collector as ec
from app.crawler.security import UnsafeUrlError
from app.database import utc_now
from app.integrations import notifier
from app.models import Event, EventItem, ExpressPost, MonitoredAccount, RawItem, Source, SystemSetting
from app.pipeline.express_classifier import backlink_orphan_express_posts, upsert_express_post_and_propagation
from app.pipeline.history_context import find_prior_context
from app.pipeline.quota import event_platform_key, event_source_key
from app.routers import agent as agent_router


def _acct(db, handle: str, priority: int = 100) -> MonitoredAccount:
    acct = MonitoredAccount(
        handle=handle,
        display_name=handle,
        role="company",
        organization=handle,
        x_handle=handle,
        priority=priority,
        is_official=True,
        status="active",
    )
    db.add(acct)
    db.commit()
    return acct


class _Resp:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.content = b"{}"

    def json(self):
        return self._payload


def test_db_backed_connector_health_survives_process_split_and_restarts(client, db_session, monkeypatch):
    ec.reset_express_poll_state()
    acct = _acct(db_session, "OpenAI", priority=100)
    dead = _acct(db_session, "DeadAcct404", priority=99)

    async def fake_get(_client, url, **kwargs):
        if "deadacct404" in url:
            return _Resp(404, {"code": 404})
        return _Resp(
            200,
            {
                "code": 200,
                "results": [
                    {
                        "id": "2138000000000000001",
                        "text": "Launching new multimodal model",
                        "url": "https://x.com/OpenAI/status/2138000000000000001",
                        "created_timestamp": int(time.time()),
                        "author": {"screen_name": "OpenAI", "name": "OpenAI", "avatar_url": ""},
                    }
                ],
            },
        )

    class _Client:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(ec, "safe_http_get", fake_get)
    monkeypatch.setattr(ec, "build_http_client", lambda *a, **k: _Client())
    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_fxtwitter_force", False)
    monkeypatch.setattr(settings, "x_bearer_token", SecretStr(""))
    monkeypatch.setattr(settings, "x_provider_base_url", "")
    monkeypatch.setattr(settings, "x_fxtwitter_base_url", "https://api.fxtwitter.com")
    monkeypatch.setattr(settings, "x_fxtwitter_fallback_base_url", "")

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct, dead]))
    assert stats == {"accounts_polled": 2, "new_posts": 1, "failed": 1}

    # Simulate a completely separate API container / worker restart by wiping all in-memory globals!
    ec.reset_express_poll_state()

    # 1. API container's /api/health MUST still report healthy + polled=2 + backed_off=1 from DB!
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    fx = r_health.json()["connectors"]["x_fxtwitter"]
    assert fx["status"] == "healthy"
    assert fx["last_polled"] == 2
    assert fx["last_new_posts"] == 1
    assert fx["backed_off_handles"] == 1

    # 2. Restarted worker MUST respect persisted connector_state_json (neither acct nor backed-off dead is re-polled)
    db_session.refresh(acct)
    db_session.refresh(dead)
    stats_after_restart = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct, dead]))
    assert stats_after_restart["accounts_polled"] == 0

    # 3. Stale liveness detection if worker hasn't reported in >8 minutes
    row = db_session.get(SystemSetting, ec._CONNECTOR_HEALTH_KEY)
    stale_payload = dict(row.value_json)
    stale_payload["x_fxtwitter"] = {
        **stale_payload["x_fxtwitter"],
        "last_cycle_at": (utc_now() - timedelta(minutes=15)).isoformat(),
    }
    row.value_json = stale_payload
    db_session.commit()
    assert ec.get_fxtwitter_health(db_session)["status"] == "stale"


def test_fxtwitter_fallback_failover_and_ssrf_immediate_abort(db_session, monkeypatch):
    ec.reset_express_poll_state()
    acct = _acct(db_session, "AnthropicAI", priority=100)
    urls_called: list[str] = []

    async def fake_get(_client, url, **kwargs):
        urls_called.append(url)
        if url.startswith("https://api.fxtwitter.com"):
            return _Resp(503, {})
        return _Resp(
            200,
            {
                "code": 200,
                "results": [
                    {
                        "id": "2138000000000000010",
                        "text": "Claude fallback test",
                        "created_timestamp": int(time.time()),
                        "author": {"screen_name": "AnthropicAI", "name": "Anthropic"},
                    }
                ],
            },
        )

    class _Client:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(ec, "safe_http_get", fake_get)
    monkeypatch.setattr(ec, "build_http_client", lambda *a, **k: _Client())
    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_fxtwitter_force", False)
    monkeypatch.setattr(settings, "x_bearer_token", SecretStr(""))
    monkeypatch.setattr(settings, "x_provider_base_url", "")
    monkeypatch.setattr(settings, "x_fxtwitter_base_url", "https://api.fxtwitter.com")
    monkeypatch.setattr(settings, "x_fxtwitter_fallback_base_url", "https://fx-fallback.example.workers.dev")

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))
    assert stats == {"accounts_polled": 1, "new_posts": 1, "failed": 0}
    assert urls_called[0].startswith("https://api.fxtwitter.com")
    assert urls_called[1].startswith("https://fx-fallback.example.workers.dev")

    # UnsafeUrlError must abort on attempt 1 (not retry 5 times)
    ec.reset_express_poll_state()
    accts = [_acct(db_session, f"SsrfTest{i}", priority=99 - i) for i in range(5)]
    ssrf_calls: list[str] = []

    async def fake_ssrf(_client, url, **kwargs):
        ssrf_calls.append(url)
        raise UnsafeUrlError("Blocked private IP")

    monkeypatch.setattr(ec, "safe_http_get", fake_ssrf)
    monkeypatch.setattr(settings, "x_fxtwitter_fallback_base_url", "")
    ssrf_stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, accts))
    assert ssrf_stats == {"accounts_polled": 1, "new_posts": 0, "failed": 1}
    assert len(ssrf_calls) == 1


def test_safe_repost_amplification_quote_crosslink_and_event_backlink(db_session, monkeypatch):
    ec.reset_express_poll_state()
    openai_acct = _acct(db_session, "OpenAI", priority=100)
    sama_acct = _acct(db_session, "sama", priority=99)

    now_ts = int(time.time())
    orig_id = "2138000000000000020"
    quote_id = "2138000000000000021"

    async def fake_get(_client, url, **kwargs):
        if "/profile/openai/" in url:
            return _Resp(
                200,
                {
                    "code": 200,
                    "results": [
                        {
                            "id": orig_id,
                            "text": "Introducing GPT-5.2 with native MCP tool use and 40% faster reasoning",
                            "created_timestamp": now_ts,
                            "author": {"screen_name": "OpenAI", "name": "OpenAI"},
                        }
                    ],
                },
            )
        # sama reposts OpenAI (monitored -> MUST count), reposts random stranger (unmonitored -> MUST skip),
        # and quotes OpenAI (MUST NOT self-inflate quote_id, MUST credit orig_id!)
        return _Resp(
            200,
            {
                "code": 200,
                "results": [
                    {
                        "id": orig_id,
                        "text": "Introducing GPT-5.2 with native MCP tool use and 40% faster reasoning",
                        "created_timestamp": now_ts,
                        "author": {"screen_name": "OpenAI", "name": "OpenAI"},
                        "reposted_by": {"screen_name": "sama"},
                    },
                    {
                        "id": "2138000000000000099",
                        "text": "Random unmonitored AI hype tweet",
                        "created_timestamp": now_ts,
                        "author": {"screen_name": "random_stranger_xyz", "name": "Random"},
                        "reposted_by": {"screen_name": "sama"},
                    },
                    {
                        "id": quote_id,
                        "text": "Excited to ship GPT-5.2 today!",
                        "created_timestamp": now_ts,
                        "author": {"screen_name": "sama", "name": "Sam Altman"},
                        "quote": {
                            "id": orig_id,
                            "text": "Introducing GPT-5.2 with native MCP tool use and 40% faster reasoning",
                            "created_timestamp": now_ts,
                            "author": {"screen_name": "OpenAI", "name": "OpenAI"},
                        },
                    },
                ],
            },
        )

    class _Client:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(ec, "safe_http_get", fake_get)
    monkeypatch.setattr(ec, "build_http_client", lambda *a, **k: _Client())
    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_fxtwitter_force", False)
    monkeypatch.setattr(settings, "x_bearer_token", SecretStr(""))
    monkeypatch.setattr(settings, "x_provider_base_url", "")
    monkeypatch.setattr(settings, "x_fxtwitter_base_url", "https://api.fxtwitter.com")
    monkeypatch.setattr(settings, "x_fxtwitter_fallback_base_url", "")

    asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [openai_acct, sama_acct]))

    posts = {p.external_post_id: p for p in db_session.scalars(select(ExpressPost)).all()}
    assert "2138000000000000099" not in posts  # unmonitored repost filtered (zero pollution)
    assert posts[orig_id].repost_accounts_count == 1  # sama amplified OpenAI's post
    assert posts[quote_id].repost_accounts_count == 0  # standalone quote does NOT self-inflate!
    assert posts[orig_id].event_id is None  # arrived before RSS Event

    # Later RSS creates matching Event -> backlink_orphan_express_posts links it retroactively!
    later_ev = Event(
        slug="gpt-52-mcp-launch",
        title="OpenAI introduces GPT-5.2 with native MCP tool use",
        summary="OpenAI launched GPT-5.2 featuring native MCP tool use and 40% faster reasoning.",
        category="model_release",
        content_kind="news",
        entities_json=["OpenAI", "GPT", "MCP"],
        importance_score=95.0,
        last_activity_at=utc_now(),
    )
    db_session.add(later_ev)
    db_session.commit()

    linked = backlink_orphan_express_posts(db_session, lookback_hours=72)
    assert linked >= 1
    db_session.refresh(posts[orig_id])
    assert posts[orig_id].event_id == later_ev.id


def test_quota_hostname_accuracy_source_shallow_merge_and_editorial_settings(client, db_session):
    src_official = db_session.scalar(select(Source).where(Source.credibility_tier == "official").limit(1))
    src_x = Source(
        slug="test-x-rank",
        name="X Board",
        source_type="x_rankings",
        url="https://xbangdan.com/",
        group_name="community",
        credibility_tier="community",
        priority=60,
        config_json={"board": "hot", "custom_flag": True},
    )
    db_session.add(src_x)
    db_session.commit()

    # 3. PATCH /api/sources/{id} with profile shallow-merges config_json without wiping custom_flag/board
    r_patch = client.patch(f"/api/sources/{src_x.id}", json={"profile": "research"})
    assert r_patch.status_code == 200
    cfg = r_patch.json()["config_json"]
    assert cfg["profile"] == "research"
    assert cfg["board"] == "hot"
    assert cfg["custom_flag"] is True

    # 1. dropbox.com must NOT be misclassified as X platform!
    ev_dropbox = Event(
        slug="dropbox-ai",
        title="Dropbox launches AI search",
        primary_url="https://blog.dropbox.com/topics/product-tips/ai-search",
        category="product",
    )
    ri_dropbox = RawItem(
        source=src_official,
        canonical_url="https://blog.dropbox.com/topics/product-tips/ai-search",
        title="Dropbox launches AI search",
        content_hash=uuid4().hex,
    )
    ev_dropbox.item_links.append(EventItem(raw_item=ri_dropbox, role="official"))
    assert event_platform_key(ev_dropbox) != "x"

    # 2. Multi-source event anchored by official RSS (added AFTER x_rankings) resolves to official source, NOT X!
    ev_multi = Event(slug="multi-anchor", title="Official launch", category="model_release")
    ri_x = RawItem(source=src_x, canonical_url="https://xbangdan.com/words/?q=1", title="x buzz", content_hash=uuid4().hex)
    ri_off = RawItem(source=src_official, canonical_url="https://openai.com/news/test", title="official", content_hash=uuid4().hex)
    ev_multi.item_links.append(EventItem(raw_item=ri_x, role="community"))
    ev_multi.item_links.append(EventItem(raw_item=ri_off, role="official"))
    assert event_source_key(ev_multi) == src_official.slug
    assert event_platform_key(ev_multi) != "x"
    db_session.expunge_all()

    # 4. Runtime editorial quota settings API
    r_put = client.put("/api/settings/editorial", json={"max_per_source": 2, "max_per_category": 5, "max_x_share": 0.25})
    assert r_put.status_code == 200
    assert r_put.json() == {"max_per_source": 2, "max_per_category": 5, "max_x_share": 0.25}
    assert client.get("/api/settings/editorial").json()["max_per_source"] == 2


def test_history_context_vendor_guard_and_discourse_retrieval(db_session):
    src = db_session.scalar(select(Source).limit(1))
    now = utc_now()

    # Unrelated Google event (only shares broad vendor 'Google', 0 lexical/track overlap -> MUST NOT match!)
    unrelated_google = Event(
        slug="google-hr-office",
        title="Google opens new Zurich campus dining hall",
        summary="Google expanded office amenities for employees in Switzerland.",
        category="industry",
        content_kind="news",
        entities_json=["Google"],
        first_seen_at=now - timedelta(days=8),
        last_activity_at=now - timedelta(days=8),
    )
    # Related Gemini event + historical HN discussion on Gemini Flash latency
    related_gemini = Event(
        slug="gemini-flash-preview",
        title="Google previews Gemini 2.5 Flash low-latency API",
        summary="Google introduced Gemini 2.5 Flash preview with 3x faster token throughput.",
        category="model_release",
        content_kind="news",
        entities_json=["Google", "Gemini"],
        first_seen_at=now - timedelta(days=12),
        last_activity_at=now - timedelta(days=12),
    )
    disc_gemini = RawItem(
        source=src,
        canonical_url="https://news.ycombinator.com/item?id=99912345",
        discussion_url="https://news.ycombinator.com/item?id=99912345",
        title="Show HN: Benchmarking Gemini 2.5 Flash API latency vs Claude",
        excerpt="Developer benchmark comparing Gemini 2.5 Flash token latency under concurrent load.",
        content_kind="discourse",
        category="model_release",
        entities_json=["Google", "Gemini"],
        raw_metrics_json={"points": 320, "num_comments": 140},
        content_hash=uuid4().hex,
        published_at=now - timedelta(days=5),
        first_seen_at=now - timedelta(days=5),
    )
    current_gemini = Event(
        slug="gemini-flash-ga",
        title="Google releases Gemini 2.5 Flash GA with 50% lower API latency",
        summary="Gemini 2.5 Flash reaches general availability with reduced latency and new pricing.",
        category="model_release",
        content_kind="news",
        entities_json=["Google", "Gemini"],
        first_seen_at=now - timedelta(hours=1),
        last_activity_at=now - timedelta(hours=1),
    )
    db_session.add_all([unrelated_google, related_gemini, disc_gemini, current_gemini])
    db_session.commit()

    prior = find_prior_context(db_session, current_gemini, lookback_days=30, limit=3, as_of=now)
    ids = {p["event_id"] for p in prior}
    assert unrelated_google.id not in ids
    assert related_gemini.id in ids
    assert any(p.get("kind") == "discourse" for p in prior)


def test_profile_markdown_wired_into_llm_and_notifier_scrubs_secrets(db_session, monkeypatch):
    captured_prompts: list[str] = []

    async def fake_chat(cfg, messages, **kwargs):
        captured_prompts.append(messages[0]["content"])
        return '{"title_zh": "测试标题", "summary_zh": "测试摘要", "core_change": "核心变化", "profile_lens": {"summary": "AI创作者摘要", "topic_hook": "AI生成钩子", "angles": ["角度1", "角度2"], "controversy_points": ["争议1"]}}'

    monkeypatch.setattr(analyzer, "chat_completion", fake_chat)
    monkeypatch.setattr(analyzer, "assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr(analyzer, "record_ai_usage", lambda db, succeeded=True: None)
    cfg = AiProviderConfig(enabled=True, provider_preset="deepseek", base_url="https://api.deepseek.com", model="deepseek-chat", api_key="sk-test")

    ev = Event(slug="llm-prof-ev", title="Claude Code 2.0 release", summary="Anthropic ships Claude Code 2.0", category="ai_coding")
    db_session.add(ev)
    db_session.commit()

    asyncio.run(analyzer.analyze_event_with_ai(db_session, ev.id, cfg=cfg, profile="creator"))
    assert any("Creator Profile" in p or "选题钩子" in p for p in captured_prompts)
    assert ev.ai_analysis_json["profiles"]["creator"]["topic_hook"] == "AI生成钩子"

    # Secret scrubbing in notifier
    secret_tok = "123456789:AAFakeSecretTokenValue1234567890"
    scrubbed = notifier._scrub_secrets(
        f"ConnectError for https://api.telegram.org/bot{secret_tok}/sendMessage",
        secret_tok,
    )
    assert secret_tok not in scrubbed
    assert "bot***" in scrubbed


def test_public_head_etag_vary_merge_and_agent_mcp_profiles(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "aihot_public_origin", "https://aihot.example.com")

    # 1. HEAD on public GET route must NOT return 401
    r_head = client.head("/api/digests/profiles")
    assert r_head.status_code == 200
    assert r_head.headers.get("etag")

    # 2. ETag middleware handles weak/gzip tags & preserves CORS Vary: Origin
    r_get = client.get("/api/digests/profiles", headers={"Origin": "http://127.0.0.1:3002"})
    assert r_get.status_code == 200
    vary = (r_get.headers.get("vary") or "").lower()
    assert "origin" in vary and "cookie" in vary
    raw_etag = r_get.headers["etag"]
    gzip_etag = raw_etag[:-1] + '-gzip"'
    r_304 = client.get("/api/digests/profiles", headers={"If-None-Match": gzip_etag})
    assert r_304.status_code == 304

    # 3. Public Agent API accepts ?profile=creator&lang=bi without 422
    r_agent = client.get("/api/v1/agent/featured?profile=creator&lang=bi")
    assert r_agent.status_code == 200
    assert "创作者选题版" in r_agent.text

    # 4. Staged MCP tools (list_topic_tracks & get_today_brief with profile/lang)
    monkeypatch.setattr(settings, "aihot_mcp_token", "test-mcp-token")
    r_tracks = client.post(
        "/mcp",
        headers={"Authorization": "Bearer test-mcp-token"},
        json={"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "list_topic_tracks", "arguments": {"days": 30}}},
    )
    assert r_tracks.status_code == 200
    assert r_tracks.json()["result"]["isError"] is False
    assert len(r_tracks.json()["result"]["structuredContent"]["tracks"]) == 6
