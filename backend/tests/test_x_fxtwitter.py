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
