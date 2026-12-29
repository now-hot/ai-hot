from __future__ import annotations

import asyncio
import time
from datetime import timedelta

from pydantic import SecretStr
from sqlalchemy import select

from app.config import settings
from app.crawler import express_collector as ec
from app.database import ensure_utc, utc_now
from app.models import ExpressPost, MonitoredAccount


def _acct(db, handle="OpenAI", priority=100, *, bsky_actor=""):
    acct = MonitoredAccount(
        handle=handle,
        display_name=handle,
        role="company",
        organization=handle,
        x_handle=handle,
        bsky_actor=bsky_actor,
        priority=priority,
        is_official=True,
        status="active",
    )
    db.add(acct)
    db.commit()
    return acct


def _post(pid, handle="OpenAI", text="hello AI", **extra):
    base = {
        "id": pid,
        "text": text,
        "url": f"https://x.com/{handle}/status/{pid}",
        "created_timestamp": int(time.time()),
        "likes": 10,
        "reposts": 2,
        "replies": 1,
        "quotes": 0,
        "views": 1000,
        "author": {
            "screen_name": handle,
            "name": handle,
            "avatar_url": "https://pbs.twimg.com/avatar.jpg",
        },
        "media": {"photos": [{"url": "https://pbs.twimg.com/x.jpg"}], "videos": []},
    }
    base.update(extra)
    return base


class _Resp:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def _mock(monkeypatch, handler):
    ec.reset_express_poll_state()

    async def fake_get(client, url, **kwargs):
        return handler(url)

    monkeypatch.setattr(ec, "safe_http_get", fake_get)

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(ec, "build_http_client", lambda *a, **k: _Client())
    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_fxtwitter_force", False)
    monkeypatch.setattr(settings, "x_fxtwitter_request_interval_seconds", 0.0)
    monkeypatch.setattr(settings, "x_bearer_token", SecretStr(""))
    monkeypatch.setattr(settings, "x_provider_base_url", "")
    monkeypatch.setattr(settings, "rsshub_base_url", "")


def test_original_post_ingested(db_session, monkeypatch):
    acct = _acct(db_session)
    payload = {"code": 200, "results": [_post("2137000000000000001")]}
    _mock(monkeypatch, lambda url: _Resp(200, payload))

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))

    assert stats == {"accounts_polled": 1, "new_posts": 1, "failed": 0}
    post = db_session.scalar(select(ExpressPost))
    assert post.external_post_id == "2137000000000000001"
    assert post.author_handle == "OpenAI"
    assert post.media_json and post.media_json[0]["type"] == "image"
    assert acct.avatar_url == "https://pbs.twimg.com/avatar.jpg"


def test_quote_article_and_video_ingested(db_session, monkeypatch):
    acct = _acct(db_session)
    payload = {
        "code": 200,
        "results": [
            _post(
                "2137000000000000010",
                text="Deep dive body",
                article={"title": "Scaling Reasoning Models"},
                quote={
                    "id": "2137000000000000009",
                    "text": "Original benchmark claim",
                    "author": {"screen_name": "AnthropicAI", "name": "Anthropic"},
                },
                media={
                    "photos": [],
                    "videos": [
                        {
                            "url": "https://video.twimg.com/demo.mp4",
                            "thumbnail_url": "https://pbs.twimg.com/thumb.jpg",
                        }
                    ],
                },
            )
        ],
    }
    _mock(monkeypatch, lambda url: _Resp(200, payload))

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))

    assert stats == {"accounts_polled": 1, "new_posts": 1, "failed": 0}
    post = db_session.scalar(select(ExpressPost))
    assert post.original_text.startswith("Scaling Reasoning Models\n\nDeep dive body")
    assert post.quoted_post_json and post.quoted_post_json["author_handle"] == "AnthropicAI"
    assert post.media_json and post.media_json[0]["type"] == "video"


def test_repost_and_reply_filtered(db_session, monkeypatch):
    acct = _acct(db_session)
    payload = {
        "code": 200,
        "results": [
            _post("2137000000000000002", handle="someoneelse"),
            _post("2137000000000000003", replying_to={"screen_name": "x"}),
            _post("2137000000000000004"),
        ],
    }
    _mock(monkeypatch, lambda url: _Resp(200, payload))

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))

    assert stats["new_posts"] == 1
    ids = [p.external_post_id for p in db_session.scalars(select(ExpressPost)).all()]
    assert ids == ["2137000000000000004"]


def test_old_pinned_post_filtered_and_snowflake_fallback(db_session, monkeypatch):
    acct = _acct(db_session)
    now = utc_now()
    two_days_ago_ms = int((now - timedelta(days=2)).timestamp() * 1000)
    snowflake_id = str((two_days_ago_ms - 1288834974657) << 22)
    old_ts = int((now - timedelta(days=30)).timestamp())

    payload = {
        "code": 200,
        "results": [
            _post("2137000000000000020", text="Ancient pinned post", created_timestamp=old_ts),
            _post(snowflake_id, text="Missing timestamp uses snowflake", created_timestamp=None),
        ],
    }
    _mock(monkeypatch, lambda url: _Resp(200, payload))

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))

    assert stats["new_posts"] == 1
    post = db_session.scalar(select(ExpressPost))
    assert post.external_post_id == snowflake_id
    # Decoded from snowflake (~2 days ago), NOT stamped as now
    age = now - ensure_utc(post.published_at)
    assert timedelta(days=1, hours=23) <= age <= timedelta(days=2, hours=1)


def test_dedup_second_cycle(db_session, monkeypatch):
    acct = _acct(db_session)
    payload = {"code": 200, "results": [_post("2137000000000000005")]}
    _mock(monkeypatch, lambda url: _Resp(200, payload))

    first = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))
    acct.last_fetched_at = None
    db_session.commit()
    second = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))

    assert first["new_posts"] == 1
    assert second["new_posts"] == 0
    assert len(db_session.scalars(select(ExpressPost)).all()) == 1


def test_upstream_failure_is_soft(db_session, monkeypatch):
    acct = _acct(db_session)
    _mock(monkeypatch, lambda url: _Resp(503, {}))

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))

    assert stats == {"accounts_polled": 1, "new_posts": 0, "failed": 1}
    assert acct.last_fetched_at is None  # retried next cycle


def test_404_account_backoff_and_429_circuit_breaker(db_session, monkeypatch):
    dead = _acct(db_session, handle="DeadHandle404", priority=100)
    ok = _acct(db_session, handle="HealthyHandle", priority=95)
    calls: list[str] = []

    def handler(url: str):
        calls.append(url)
        if "deadhandle404" in url:
            return _Resp(404, {"code": 404})
        return _Resp(200, {"code": 200, "results": [_post("2137000000000000030", handle="HealthyHandle")]})

    _mock(monkeypatch, handler)

    first = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [dead, ok]))
    assert first == {"accounts_polled": 2, "new_posts": 1, "failed": 1}
    assert dead.last_fetched_at is None

    # Immediate second cycle skips backed-off 404 handle instead of hammering it every 2 min
    calls.clear()
    second = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [dead, ok]))
    assert second == {"accounts_polled": 0, "new_posts": 0, "failed": 0}
    assert calls == []

    # Circuit breaker stops immediately on 429 and enters DB-persisted global cooldown
    others = [_acct(db_session, handle=f"RateLimited{i}", priority=99 - i) for i in range(6)]
    calls.clear()
    _mock(monkeypatch, lambda url: (calls.append(url), _Resp(429, {}))[1])
    tripped = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, others))
    assert tripped == {"accounts_polled": 1, "new_posts": 0, "failed": 1}
    assert len(calls) == 1
    assert ec.get_fxtwitter_health(db_session)["status"] == "cooling_down"

    # Subsequent cycle during 429 cooldown makes zero outbound requests
    calls.clear()
    during_cooldown = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, others))
    assert during_cooldown == {"accounts_polled": 0, "new_posts": 0, "failed": 0}
    assert calls == []

    # Clear persisted cooldown before testing 503 outage threshold
    from app.models import SystemSetting

    row = db_session.get(SystemSetting, ec._CONNECTOR_HEALTH_KEY)
    if row is not None:
        db_session.delete(row)
        db_session.commit()

    # Circuit breaker also trips after threshold consecutive 503s
    more = [_acct(db_session, handle=f"Outage{i}", priority=99 - i) for i in range(ec._FX_CIRCUIT_BREAKER_THRESHOLD + 3)]
    calls.clear()
    _mock(monkeypatch, lambda url: (calls.append(url), _Resp(503, {}))[1])
    outage = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, more))
    assert outage == {
        "accounts_polled": ec._FX_CIRCUIT_BREAKER_THRESHOLD,
        "new_posts": 0,
        "failed": ec._FX_CIRCUIT_BREAKER_THRESHOLD,
    }
    assert len(calls) == ec._FX_CIRCUIT_BREAKER_THRESHOLD


def test_disabled_and_yielding(db_session, monkeypatch):
    acct = _acct(db_session)
    _mock(monkeypatch, lambda url: _Resp(200, {"code": 200, "results": []}))

    monkeypatch.setattr(settings, "x_fxtwitter_enabled", False)
    assert asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))["accounts_polled"] == 0

    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_provider_base_url", "https://provider.example.com")
    assert asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))["accounts_polled"] == 0

    monkeypatch.setattr(settings, "x_provider_base_url", "")
    monkeypatch.setattr(settings, "x_bearer_token", SecretStr("secret-token"))
    assert asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))["accounts_polled"] == 0

    monkeypatch.setattr(settings, "x_fxtwitter_force", True)
    assert asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))["accounts_polled"] == 1


def test_tiered_intervals_and_fair_overdue_ordering(db_session, monkeypatch):
    assert ec._fx_interval_minutes(MonitoredAccount(priority=100)) == 5
    assert ec._fx_interval_minutes(MonitoredAccount(priority=90)) == 10
    assert ec._fx_interval_minutes(MonitoredAccount(priority=80)) == 20

    hi = _acct(db_session, handle="HighTier", priority=100)
    lo = _acct(db_session, handle="LowTier", priority=80)
    polled_handles: list[str] = []

    def handler(url: str):
        polled_handles.append(url.split("/profile/")[1].split("/")[0])
        return _Resp(200, {"code": 200, "results": []})

    _mock(monkeypatch, handler)
    now = utc_now()
    hi.last_fetched_at = now - timedelta(minutes=5)
    lo.last_fetched_at = now - timedelta(minutes=60)
    db_session.commit()
    ec._fx_last_polled_at[hi.id] = now - timedelta(minutes=5)    # 1.0x overdue
    ec._fx_last_polled_at[lo.id] = now - timedelta(minutes=60)   # 3.0x overdue

    # With cap=1, heavily overdue low-tier account must not be starved behind 1.0x-due high-tier account
    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [hi, lo], max_accounts=1))
    assert stats["accounts_polled"] == 1
    assert polled_handles == ["lowtier"]


def test_dual_platform_bsky_not_starved_by_fxtwitter(db_session, monkeypatch):
    dual = _acct(db_session, handle="AnthropicAI", priority=100, bsky_actor="anthropic.com")
    seen_hosts: list[str] = []

    def handler(url: str):
        seen_hosts.append(url)
        if "bsky.app" in url:
            return _Resp(200, {"feed": []})
        return _Resp(200, {"code": 200, "results": [_post("2137000000000000040", handle="AnthropicAI")]})

    _mock(monkeypatch, handler)

    # Cycle 1: both Bluesky AND fxtwitter run on the dual-platform account
    stats1 = asyncio.run(ec.run_express_collection_cycle(db_session, poll_remote=True, translate=False))
    assert stats1["x_fxtwitter_new"] == 1
    assert any("bsky.app" in u for u in seen_hosts)
    assert any("api.fxtwitter.com" in u for u in seen_hosts)

    # Simulate fxtwitter polling 5 min ago (updating last_fetched_at), while Bluesky ran 16 min ago (>15m default)
    now = utc_now()
    dual.last_fetched_at = now - timedelta(minutes=5)
    db_session.commit()
    ec._fx_last_polled_at[dual.id] = now - timedelta(minutes=5)
    ec._bsky_last_polled_at[dual.id] = now - timedelta(minutes=16)

    seen_hosts.clear()
    asyncio.run(ec.run_express_collection_cycle(db_session, poll_remote=True, translate=False))
    assert any("bsky.app" in u for u in seen_hosts), "Bluesky must not be starved by frequent fxtwitter polls"
    assert any("api.fxtwitter.com" in u for u in seen_hosts)


def test_broken_accounts_do_not_stop_the_round_and_back_off(db_session, monkeypatch):
    healthy = _acct(db_session, handle="HealthyOne", priority=100)
    n_bad = ec._FX_CIRCUIT_BREAKER_THRESHOLD + 5
    bad = [_acct(db_session, handle=f"Broken{i}", priority=99 - i) for i in range(n_bad)]
    calls: list[str] = []

    def handler(url: str):
        calls.append(url)
        if "healthyone" in url:
            return _Resp(200, {"code": 200, "results": [_post("2137000000000000099", handle="HealthyOne")]})
        return _Resp(500, {"code": 500, "results": []})

    _mock(monkeypatch, handler)
    first = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [healthy, *bad]))
    # A success earlier in the round keeps it going past the plain threshold.
    assert first == {"accounts_polled": 1 + n_bad, "new_posts": 1, "failed": n_bad}

    # Broken timelines are skipped on the next cycle instead of being requested again.
    calls.clear()
    second = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [healthy, *bad]))
    assert second == {"accounts_polled": 0, "new_posts": 0, "failed": 0}
    assert calls == []


def test_with_replies_fallback_recovers_from_timeout_and_500(db_session, monkeypatch):
    a1 = _acct(db_session, handle="TimeoutAcct", priority=100)
    a2 = _acct(db_session, handle="Http500Acct", priority=99)
    calls: list[str] = []

    def handler(url: str):
        calls.append(url)
        if "timeoutacct" in url:
            if "with_replies=1" not in url:
                raise TimeoutError("plain /statuses timed out")
            return _Resp(200, {"code": 200, "results": [_post("2137000000000000101", handle="TimeoutAcct")]})
        if "http500acct" in url:
            if "with_replies=1" not in url:
                return _Resp(500, {"code": 500})
            return _Resp(200, {"code": 200, "results": [_post("2137000000000000102", handle="Http500Acct")]})
        return _Resp(200, {"code": 200, "results": []})

    _mock(monkeypatch, handler)
    monkeypatch.setattr(settings, "x_fxtwitter_with_replies_fallback", True)

    stats = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [a1, a2]))
    assert stats == {"accounts_polled": 2, "new_posts": 2, "failed": 0}
    assert any("timeoutacct/statuses?with_replies=1" in u for u in calls)
    assert any("http500acct/statuses?with_replies=1" in u for u in calls)


def test_extract_x_status_id_and_thread_assembly(monkeypatch):
    assert ec.extract_x_status_id("2112959650551173522") == "2112959650551173522"
    assert ec.extract_x_status_id("https://x.com/NASA/status/2112959650551173522?s=20") == "2112959650551173522"
    assert ec.extract_x_status_id("https://fxtwitter.com/OpenAI/status/2135793003688288338") == "2135793003688288338"
    assert ec.extract_x_status_id("https://api.fxtwitter.com/2/thread/2135793003688288338") == "2135793003688288338"
    assert ec.extract_x_status_id("https://example.com/blog/post") is None

    thread_payload = {
        "code": 200,
        "status": _post("2137000000000000201", handle="OpenAI", text="Launching GPT-Ada 🧵"),
        "thread": [
            _post("2137000000000000201", handle="OpenAI", text="Launching GPT-Ada 🧵"),
            _post(
                "2137000000000000202",
                handle="OpenAI",
                text="Part 2: 92.4% on SWE-bench with $2/1M tokens.",
                media={"photos": [{"url": "https://pbs.twimg.com/part2.jpg"}], "videos": []},
            ),
            _post("2137000000000000203", handle="random_reply_guy", text="unrelated reply"),
        ],
    }
    _mock(monkeypatch, lambda url: _Resp(200, thread_payload))

    result = asyncio.run(ec.fetch_x_fxtwitter_thread("https://x.com/OpenAI/status/2137000000000000201"))
    assert result is not None
    assert result["thread_count"] == 2
    assert "Launching GPT-Ada" in result["text"]
    assert "Part 2: 92.4%" in result["text"]
    assert "unrelated reply" not in result["text"]
    assert len(result["media"]) == 2
    assert result["metrics"]["thread_count"] == 2


def test_enrich_stub_and_thread_posts_once(db_session, monkeypatch):
    acct = _acct(db_session, handle="OpenAI", priority=100)
    now = utc_now()
    stub = ExpressPost(
        platform="x",
        external_post_id="2137000000000000301",
        canonical_url="https://x.com/i/status/2137000000000000301",
        author_handle="x_creator",
        author_name="X Creator",
        author_role="blogger",
        original_text="Short hot board snippet",
        language="en",
        translation_status="pending",
        is_ai_relevant=True,
        express_category="product_launch",
        metrics_json={"views": 50000},
        published_at=now,
        first_seen_at=now,
        last_activity_at=now,
    )
    db_session.add(stub)
    db_session.commit()

    calls: list[str] = []
    thread_payload = {
        "code": 200,
        "status": _post("2137000000000000301", handle="OpenAI", text="Full announcement from OpenAI 🧵"),
        "thread": [
            _post("2137000000000000301", handle="OpenAI", text="Full announcement from OpenAI 🧵"),
            _post("2137000000000000302", handle="OpenAI", text="Available today in the API with full benchmarks."),
        ],
    }

    def handler(url: str):
        calls.append(url)
        return _Resp(200, thread_payload)

    _mock(monkeypatch, handler)
    first = asyncio.run(ec.enrich_x_posts_via_fxtwitter_thread(db_session, accounts=[acct]))
    assert first == {"checked": 1, "enriched": 1, "failed": 0}
    assert calls == ["https://api.fxtwitter.com/2/thread/2137000000000000301"]

    db_session.refresh(stub)
    assert stub.author_handle == "OpenAI"
    assert stub.primary_account_id == acct.id
    assert stub.canonical_url == "https://x.com/OpenAI/status/2137000000000000301"
    assert "Available today in the API" in stub.original_text
    assert stub.metrics_json.get("fx_thread_enriched") is True
    assert stub.metrics_json.get("thread_count") == 2

    # Second cycle skips already-enriched post
    calls.clear()
    second = asyncio.run(ec.enrich_x_posts_via_fxtwitter_thread(db_session, accounts=[acct]))
    assert second == {"checked": 0, "enriched": 0, "failed": 0}
    assert calls == []


def test_deep_reader_reads_x_thread(monkeypatch):
    from app.pipeline.deep_reader import fetch_full_article_paragraphs

    thread_payload = {
        "code": 200,
        "status": _post("2137000000000000401", handle="AnthropicAI", text="Claude update hits 84.5% on SWE-bench."),
        "thread": [
            _post("2137000000000000401", handle="AnthropicAI", text="Claude update hits 84.5% on SWE-bench."),
            _post("2137000000000000402", handle="AnthropicAI", text="Pricing remains $3/M input tokens."),
        ],
    }
    _mock(monkeypatch, lambda url: _Resp(200, thread_payload))

    res = asyncio.run(fetch_full_article_paragraphs("https://x.com/AnthropicAI/status/2137000000000000401"))
    assert res["ok"] is True
    assert len(res["paragraphs"]) == 2
    assert any("84.5%" in s or "$3/M" in s for s in res["hard_signals"])


def test_fetch_url_endpoint_ingests_thread(client, monkeypatch):
    thread_payload = {
        "code": 200,
        "status": _post("2137000000000000501", handle="NASA", text="AI-assisted mission telemetry demo 🧵"),
        "thread": [
            _post("2137000000000000501", handle="NASA", text="AI-assisted mission telemetry demo 🧵"),
            _post("2137000000000000502", handle="NASA", text="Second thread message with details."),
        ],
    }
    _mock(monkeypatch, lambda url: _Resp(200, thread_payload))

    bad = client.post("/api/express/fetch-url", json={"url": "https://example.com/not-a-tweet", "translate": False})
    assert bad.status_code == 422

    resp = client.post(
        "/api/express/fetch-url",
        json={"url": "https://x.com/NASA/status/2137000000000000501", "translate": False},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["created"] is True
    assert body["thread_count"] == 2
    assert body["post"]["author_handle"] == "NASA"
    assert "Second thread message" in body["post"]["original_text"]


def test_spurious_404_recovers_via_profile_rest_id_and_caches_id(db_session, monkeypatch):
    acct = _acct(db_session, handle="GoogleAI", priority=100)
    calls: list[str] = []

    def handler(url: str):
        calls.append(url)
        if url.endswith("/2/profile/googleai"):
            return _Resp(
                200,
                {
                    "code": 200,
                    "user": {"id": "33838201", "screen_name": "GoogleAI", "protected": False},
                },
            )
        if "/profile/id:33838201/statuses" in url:
            return _Resp(
                200,
                {
                    "code": 200,
                    "results": [
                        _post(
                            "2137000000000000601",
                            handle="GoogleAI",
                            author={"id": "33838201", "screen_name": "GoogleAI", "name": "Google AI"},
                        )
                    ],
                },
            )
        # Screen-name /statuses returns spurious 404
        return _Resp(404, {"code": 404})

    _mock(monkeypatch, handler)
    first = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))
    assert first == {"accounts_polled": 1, "new_posts": 1, "failed": 0}
    assert acct.connector_state_json["fx"]["rest_id"] == "33838201"

    # Next cycle after interval uses id:33838201 directly on the very first request
    calls.clear()
    past = utc_now() - timedelta(minutes=10)
    acct.last_fetched_at = past
    ec._fx_last_polled_at[acct.id] = past
    db_session.commit()

    second = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [acct]))
    assert second == {"accounts_polled": 1, "new_posts": 0, "failed": 0}
    assert len(calls) == 1
    assert "/2/profile/id:33838201/statuses" in calls[0]


def test_media_fallback_preferred_mode_and_protected_account_skip(db_session, monkeypatch):
    ms = _acct(db_session, handle="MicrosoftAI", priority=95)
    priv = _acct(db_session, handle="PrivateExec", priority=94)
    calls: list[str] = []

    def handler(url: str):
        calls.append(url)
        if "microsoftai" in url or "id:88522090" in url:
            if "/media" in url:
                return _Resp(
                    200,
                    {
                        "code": 200,
                        "results": [
                            _post(
                                "2137000000000000701",
                                handle="MicrosoftAI",
                                author={"id": "88522090", "screen_name": "MicrosoftAI", "name": "Microsoft AI"},
                            )
                        ],
                    },
                )
            return _Resp(500, {"code": 500})
        if url.endswith("/2/profile/privateexec"):
            return _Resp(
                200,
                {
                    "code": 200,
                    "user": {"id": "1236101", "screen_name": "PrivateExec", "protected": True},
                },
            )
        return _Resp(404, {"code": 404})

    _mock(monkeypatch, handler)
    first = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [ms, priv]))
    # Protected account is quietly quarantined for 24h without counting as an upstream failure;
    # `/media` rescues the current cycle & caches rest_id without locking preferred_mode to media-only!
    assert first == {"accounts_polled": 2, "new_posts": 1, "failed": 0}
    assert ms.connector_state_json["fx"].get("preferred_mode") is None
    assert ms.connector_state_json["fx"]["rest_id"] == "88522090"
    assert priv.connector_state_json["fx"]["account_state"] == "protected"

    # Subsequent cycle probes id:88522090/statuses first (so pure-text tweets are never missed) and falls back to /media
    calls.clear()
    past = utc_now() - timedelta(minutes=12)
    ms.last_fetched_at = past
    ec._fx_last_polled_at[ms.id] = past
    db_session.commit()

    second = asyncio.run(ec.fetch_x_fxtwitter_accounts(db_session, [ms, priv]))
    assert second == {"accounts_polled": 1, "new_posts": 0, "failed": 0}
    assert any("/2/profile/id:88522090/statuses" in c for c in calls)
    assert any("/2/profile/id:88522090/media" in c for c in calls)


def test_live_post_metric_refresh_monotonic_guard_and_deleted_retirement(db_session, monkeypatch):
    from app.pipeline.express_classifier import upsert_express_post_and_propagation

    now = utc_now()
    pub = now - timedelta(minutes=45)
    stale_refresh = (now - timedelta(minutes=25)).isoformat()

    post, created = upsert_express_post_and_propagation(
        db_session,
        platform="x",
        external_post_id="2137000000000000801",
        canonical_url="https://x.com/karpathy/status/2137000000000000801",
        original_text="Initial thoughts on LLM compilers.",
        translated_text="关于大模型编译器的初步思考。",
        author_handle="karpathy",
        author_name="Andrej Karpathy",
        author_role="researcher",
        metrics={"likes": 45, "reposts": 5, "views": 2200, "fx_thread_enriched": True, "fx_refreshed_at": stale_refresh},
        published_at=pub,
    )
    assert created is True
    initial_imp = post.importance_score
    # Backdate metrics_updated_at so elapsed window >= 3 min computes velocity_per_hour
    post.metrics_json = {**post.metrics_json, "metrics_updated_at": stale_refresh}
    db_session.commit()

    thread_payload = {
        "code": 200,
        "status": _post(
            "2137000000000000801",
            handle="karpathy",
            text="Initial thoughts on LLM compilers.",
            likes=1280,
            reposts=190,
            replies=85,
            views=142000,
        ),
        "thread": [
            _post("2137000000000000801", handle="karpathy", text="Initial thoughts on LLM compilers."),
            _post("2137000000000000802", handle="karpathy", text="Follow-up benchmark: 3.4x speedup on SWE-bench."),
        ],
    }
    _mock(monkeypatch, lambda url: _Resp(200, thread_payload))

    stats = asyncio.run(ec.enrich_x_posts_via_fxtwitter_thread(db_session))
    assert stats == {"checked": 1, "enriched": 1, "failed": 0}
    db_session.refresh(post)
    assert post.metrics_json["likes"] == 1280
    assert post.metrics_json["likes_delta"] == 1235
    assert post.metrics_json["views"] == 142000
    assert post.metrics_json["velocity_per_hour"] > 0
    assert post.importance_score > initial_imp
    assert "Follow-up benchmark: 3.4x speedup" in post.original_text
    # Existing Chinese translation stays visible (non-None) while queued as pending for full re-translation
    assert post.translated_text == "关于大模型编译器的初步思考。"
    assert post.translation_status == "pending"

    # Secondary partial update with lower metrics must NOT clobber higher live metrics
    upsert_express_post_and_propagation(
        db_session,
        platform="x",
        external_post_id="2137000000000000801",
        canonical_url="https://x.com/karpathy/status/2137000000000000801",
        original_text=post.original_text,
        author_handle="karpathy",
        metrics={"likes": 12, "views": 500},
        published_at=pub,
    )
    db_session.commit()
    db_session.refresh(post)
    assert post.metrics_json["likes"] == 1280
    assert post.metrics_json["views"] == 142000

    # Deleted tweet returning 404 twice gets retired via fx_unavailable=True
    _mock(monkeypatch, lambda url: _Resp(404, {"code": 404}))
    post.metrics_json = {**post.metrics_json, "fx_refreshed_at": (now - timedelta(minutes=30)).isoformat()}
    db_session.commit()
    r1 = asyncio.run(ec.enrich_x_posts_via_fxtwitter_thread(db_session))
    assert r1 == {"checked": 1, "enriched": 0, "failed": 1}
    db_session.refresh(post)
    assert post.metrics_json["fx_unavailable_count"] == 1

    post.metrics_json = {**post.metrics_json, "fx_refreshed_at": (now - timedelta(minutes=30)).isoformat()}
    db_session.commit()
    r2 = asyncio.run(ec.enrich_x_posts_via_fxtwitter_thread(db_session))
    assert r2 == {"checked": 1, "enriched": 0, "failed": 1}
    db_session.refresh(post)
    assert post.metrics_json["fx_unavailable"] is True

    # Third cycle skips permanently unavailable tweet even if fx_refreshed_at is old
    post.metrics_json = {**post.metrics_json, "fx_refreshed_at": (now - timedelta(minutes=60)).isoformat()}
    db_session.commit()
    r3 = asyncio.run(ec.enrich_x_posts_via_fxtwitter_thread(db_session))
    assert r3 == {"checked": 0, "enriched": 0, "failed": 0}


def test_fxtwitter_never_holds_uncommitted_writes_across_await(db_session, monkeypatch):
    """Regression test: commit per account/post BEFORE any await so concurrent worker jobs never self-deadlock on PG row locks."""
    from app.pipeline.express_classifier import upsert_express_post_and_propagation

    ec.reset_express_poll_state()
    monkeypatch.setattr(settings, "x_fxtwitter_enabled", True)
    monkeypatch.setattr(settings, "x_fxtwitter_request_interval_seconds", 0.0)
    monkeypatch.setattr(settings, "x_fxtwitter_thread_enrich_limit", 5)

    now = utc_now()
    stale_refresh = (now - timedelta(minutes=45)).isoformat()
    pub = now - timedelta(hours=1)
    for idx in (1, 2):
        upsert_express_post_and_propagation(
            db_session,
            platform="x",
            external_post_id=f"213700000000000090{idx}",
            canonical_url=f"https://x.com/karpathy/status/213700000000000090{idx}",
            original_text=f"Post {idx} about AI systems.",
            author_handle="karpathy",
            author_name="Andrej Karpathy",
            author_role="researcher",
            metrics={"likes": 10, "views": 100, "fx_thread_enriched": True, "fx_refreshed_at": stale_refresh},
            published_at=pub,
        )
    db_session.commit()

    dirty_counts_at_await: list[tuple[int, int]] = []

    async def fake_get(client, url, **kwargs):
        # Every time we suspend on HTTP I/O, there must be ZERO pending uncommitted dirty/new ORM objects!
        dirty_counts_at_await.append((len(db_session.dirty), len(db_session.new)))
        pid = url.rsplit("/", 1)[-1]
        return _Resp(
            200,
            {
                "code": 200,
                "status": _post(pid, handle="karpathy", text=f"Updated {pid}", likes=55, views=900),
                "thread": [],
            },
        )

    monkeypatch.setattr(ec, "safe_http_get", fake_get)
    stats = asyncio.run(ec.enrich_x_posts_via_fxtwitter_thread(db_session))
    assert stats == {"checked": 2, "enriched": 2, "failed": 0}
    assert dirty_counts_at_await == [(0, 0), (0, 0)]


def test_postgres_engine_sets_lock_and_idle_in_transaction_timeouts(monkeypatch):
    """Verify PostgreSQL connections receive lock_timeout, idle_in_transaction_session_timeout, and statement_timeout."""
    from app import database

    captured: dict = {}

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    database.build_engine("postgresql+psycopg://aihot:secret@postgres:5432/aihot")
    opts = str(captured["kwargs"]["connect_args"].get("options") or "")
    assert "lock_timeout=15000" in opts
    assert "idle_in_transaction_session_timeout=60000" in opts
    assert "statement_timeout=120000" in opts


def test_express_avatar_proxy_security_and_caching(client, monkeypatch):
    """Verify /api/express/avatar enforces host/path/SVG/redirect checks and caches valid images."""
    from app.routers import express as express_router
    from app.routers.admin_auth import GUEST_ROUTES

    assert ("GET", "/api/express/avatar") in GUEST_ROUTES
    express_router._avatar_cache.clear()
    monkeypatch.setattr(express_router, "validate_public_http_url", lambda url, allow_private=False: url)

    # Disallowed host rejected
    r_bad_host = client.get("/api/express/avatar", params={"url": "https://evil.example.com/a.jpg"})
    assert r_bad_host.status_code == 400

    # GitHub non-avatar path rejected
    r_bad_gh = client.get("/api/express/avatar", params={"url": "https://github.com/openai/openai-python"})
    assert r_bad_gh.status_code == 400

    class _ImgResp:
        def __init__(self, status_code: int, content: bytes, content_type: str, url: str):
            self.status_code = status_code
            self.content = content
            self.headers = {"content-type": content_type}
            self.url = url

    fetch_calls: list[str] = []

    async def fake_safe_get(_client, url, **kwargs):
        fetch_calls.append(url)
        if "svg-case" in url:
            return _ImgResp(200, b"<svg></svg>", "image/svg+xml", url)
        if "bad-redirect" in url:
            return _ImgResp(200, b"\xff\xd8\xff", "image/jpeg", "https://evil.example.com/leak.jpg")
        return _ImgResp(200, b"\xff\xd8\xff\xe0test-jpeg", "image/jpeg", url)

    monkeypatch.setattr(express_router, "safe_http_get", fake_safe_get)

    # SVG rejected with 415
    r_svg = client.get("/api/express/avatar", params={"url": "https://pbs.twimg.com/profile_images/svg-case.svg"})
    assert r_svg.status_code == 415

    # Redirect outside whitelist rejected with 400
    r_redir = client.get("/api/express/avatar", params={"url": "https://pbs.twimg.com/profile_images/bad-redirect.jpg"})
    assert r_redir.status_code == 400

    # Valid whitelisted JPEG succeeds and is served from in-memory cache on 2nd request
    ok_url = "https://pbs.twimg.com/profile_images/12345/avatar_normal.jpg"
    r1 = client.get("/api/express/avatar", params={"url": ok_url})
    assert r1.status_code == 200
    assert r1.headers["content-type"].startswith("image/jpeg")
    assert r1.headers.get("x-content-type-options") == "nosniff"
    assert "max-age=86400" in (r1.headers.get("cache-control") or "")
    assert r1.content == b"\xff\xd8\xff\xe0test-jpeg"

    before_hits = len(fetch_calls)
    r2 = client.get("/api/express/avatar", params={"url": ok_url})
    assert r2.status_code == 200
    assert r2.content == b"\xff\xd8\xff\xe0test-jpeg"
    assert len(fetch_calls) == before_hits


def test_ai_daily_budget_unlimited_and_background_reserve(client, db_session):
    """Verify daily_request_limit=0 means unlimited, max 1_000_000 works, and background reserves 50% for Studio."""
    import pytest
    from app.ai.provider import assert_ai_budget_available, load_ai_config, record_ai_usage, save_ai_config

    # Unlimited mode via API (0)
    res_zero = client.put(
        "/api/settings/ai",
        json={
            "enabled": True,
            "provider_preset": "ollama",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen2.5:7b",
            "daily_request_limit": 0,
        },
    )
    assert res_zero.status_code == 200
    assert res_zero.json()["daily_request_limit"] == 0

    # Max 1_000_000 accepted
    res_max = client.put(
        "/api/settings/ai",
        json={
            "enabled": True,
            "provider_preset": "ollama",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen2.5:7b",
            "daily_request_limit": 1_000_000,
        },
    )
    assert res_max.status_code == 200
    assert res_max.json()["daily_request_limit"] == 1_000_000

    # Simulate 5 requests already used today
    for _ in range(5):
        record_ai_usage(db_session, succeeded=True)

    # With limit=0 (unlimited), both manual and background are allowed
    save_ai_config(
        db_session,
        enabled=True,
        provider_preset="ollama",
        base_url="http://127.0.0.1:11434/v1",
        model="qwen2.5:7b",
        daily_request_limit=0,
    )
    cfg_unlimited = load_ai_config(db_session)
    assert_ai_budget_available(db_session, cfg_unlimited, is_background=False)
    assert_ai_budget_available(db_session, cfg_unlimited, is_background=True)

    # With limit=10 and 5 used, background hits 50% reserve cap while manual Studio calls still pass
    save_ai_config(
        db_session,
        enabled=True,
        provider_preset="ollama",
        base_url="http://127.0.0.1:11434/v1",
        model="qwen2.5:7b",
        daily_request_limit=10,
    )
    cfg_ten = load_ai_config(db_session)
    assert_ai_budget_available(db_session, cfg_ten, is_background=False)
    with pytest.raises(RuntimeError, match="预算保护线"):
        assert_ai_budget_available(db_session, cfg_ten, is_background=True)



