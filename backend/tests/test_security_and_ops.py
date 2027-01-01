from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from app.ai import analyzer as ai_analyzer
from app.ai.provider import save_ai_config
from app.crawler.security import UnsafeUrlError, safe_http_get, validate_public_http_url
from app.database import utc_now
from app.models import RawItem, Source
from app.pipeline.clustering import cluster_item_into_event
from app.pipeline.extractor import compute_content_hash


def test_ssrf_url_validation_blocks_private_and_metadata_targets():
    blocked_urls = [
        "http://127.0.0.1:8000/secret",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.12/internal.xml",
        "http://192.168.1.1/feed",
        "http://[::1]/feed",
        "file:///etc/passwd",
        "https://user:pass@example.com/feed",
    ]
    for bad in blocked_urls:
        with pytest.raises(UnsafeUrlError):
            validate_public_http_url(bad, allow_private=False, resolve_dns=False)

    assert validate_public_http_url("https://openai.com/news/rss.xml", allow_private=False, resolve_dns=False)


def test_api_rejects_ssrf_source_creation(client):
    r = client.post(
        "/api/sources",
        json={
            "slug": "ssrf-attempt",
            "name": "Metadata Leak",
            "source_type": "rss",
            "url": "http://169.254.169.254/latest/meta-data/",
        },
    )
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_safe_http_get_blocks_redirect_to_private_ip_and_oversize(monkeypatch):
    # Patch DNS validation to allow example.com while still rejecting 169.254.169.254
    orig_validate = validate_public_http_url

    def _mock_validate(raw_url: str, *, allow_private=None, resolve_dns=True):
        return orig_validate(raw_url, allow_private=False, resolve_dns=False)

    monkeypatch.setattr("app.crawler.security.validate_public_http_url", _mock_validate)

    def _redirect_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://example.com/redirect-ssrf":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, content=b"x" * 2048)

    async with httpx.AsyncClient(transport=httpx.MockTransport(_redirect_handler)) as client:
        with pytest.raises(UnsafeUrlError):
            await safe_http_get(client, "https://example.com/redirect-ssrf", allow_private=False)

        with pytest.raises(UnsafeUrlError):
            await safe_http_get(client, "https://example.com/big-body", max_bytes=512, allow_private=False)


def test_zero_ai_mode_never_invokes_llm(client, db_session, monkeypatch):
    async def _forbid_llm(*args, **kwargs):
        raise AssertionError("LLM must never be called when AI is disabled!")

    monkeypatch.setattr(ai_analyzer, "chat_completion", _forbid_llm)

    src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    url = "https://openai.com/news/zero-ai-verify"
    ri = RawItem(
        source_id=src.id,
        canonical_url=url,
        title="OpenAI releases zero-AI test benchmark",
        excerpt="Verified deterministic ingestion with no LLM calls.",
        language="en",
        category="model_release",
        entities_json=["OpenAI"],
        content_hash=compute_content_hash("OpenAI releases zero-AI test benchmark", url),
        published_at=utc_now(),
        first_seen_at=utc_now(),
    )
    db_session.add(ri)
    db_session.flush()
    cluster_item_into_event(db_session, ri, src)
    db_session.commit()

    assert client.get("/api/events?realtime_only=true").status_code == 200
    assert client.post("/api/digests/generate", json={"window_hours": 24, "limit": 5, "use_ai": True}).status_code == 200
    assert client.get("/api/sources/metrics").status_code == 200
    assert client.get("/api/sources/export").status_code == 200
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_today_brief", "arguments": {}}}).status_code == 200


@pytest.mark.asyncio
async def test_ai_daily_budget_guardrail_and_prompt_version(db_session, monkeypatch):
    save_ai_config(
        db_session,
        enabled=True,
        provider_preset="deepseek",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
        api_key="sk-test-budget-key",
        daily_request_limit=1,
    )

    calls = 0

    async def _fake_completion(*args, **kwargs):
        nonlocal calls
        calls += 1
        return json.dumps({
            "title_zh": "测试模型发布",
            "summary_zh": "这是一条严格基于事实的测试摘要。",
            "core_change": "核心变化测试。",
            "industry_impact": "行业影响测试。",
            "developer_impact": "开发者影响测试。",
            "watch_next": "后续观察测试。",
        })

    monkeypatch.setattr(ai_analyzer, "chat_completion", _fake_completion)

    src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    ev_ids = []
    for idx in (1, 2):
        url = f"https://openai.com/news/budget-test-{idx}"
        ri = RawItem(
            source_id=src.id,
            canonical_url=url,
            title=f"OpenAI announces totally separate project alpha-{idx} milestone {idx * 100}",
            excerpt=f"Unique announcement number {idx}.",
            language="en",
            category="model_release",
            entities_json=["OpenAI"],
            content_hash=compute_content_hash(f"OpenAI budget {idx}", url),
            published_at=utc_now(),
            first_seen_at=utc_now(),
        )
        db_session.add(ri)
        db_session.flush()
        ev = cluster_item_into_event(db_session, ri, src)
        ev_ids.append(ev.id)
    db_session.commit()

    # First call succeeds within daily_request_limit=1
    analyzed = await ai_analyzer.analyze_event_with_ai(db_session, ev_ids[0])
    assert analyzed.title_zh == "测试模型发布"
    assert analyzed.ai_analysis_json["prompt_version"] == ai_analyzer.PROMPT_VERSION
    assert analyzed.ai_analysis_json["provider"] == "deepseek"
    assert calls == 1

    # Second call hits daily budget cap and is blocked BEFORE making an HTTP call
    with pytest.raises(RuntimeError, match="每日预算上限"):
        await ai_analyzer.analyze_event_with_ai(db_session, ev_ids[1])
    assert calls == 1


def test_github_distinct_releases_do_not_merge_and_manual_merge_split(client, db_session):
    gh_src = db_session.scalar(select(Source).where(Source.slug == "gh-anthropic-python"))
    assert gh_src is not None

    evs = []
    raw_ids = []
    for tag in ("v2.20.0", "v2.19.0"):
        url = f"https://github.com/anthropics/anthropic-sdk-python/releases/tag/{tag}"
        ri = RawItem(
            source_id=gh_src.id,
            canonical_url=url,
            title=f"anthropics/anthropic-sdk-python {tag}",
            excerpt=f"Release notes for {tag}.",
            language="en",
            category="product",
            entities_json=["Anthropic"],
            raw_metrics_json={"repo": "anthropics/anthropic-sdk-python", "tag": tag},
            content_hash=compute_content_hash(f"sdk {tag}", url),
            published_at=utc_now(),
            first_seen_at=utc_now(),
        )
        db_session.add(ri)
        db_session.flush()
        raw_ids.append(ri.id)
        evs.append(cluster_item_into_event(db_session, ri, gh_src))
    db_session.commit()

    # Distinct release tags MUST remain distinct events
    assert evs[0].id != evs[1].id

    # Manual merge via API
    r_merge = client.post("/api/events/merge", json={"target_event_id": evs[0].id, "source_event_id": evs[1].id})
    assert r_merge.status_code == 200
    assert r_merge.json()["item_count"] == 2

    # Entity profile endpoint
    r_ent = client.get("/api/events/entities/Anthropic")
    assert r_ent.status_code == 200
    assert r_ent.json()["total_events"] >= 1

    # Manual split back out via API
    r_split = client.post(f"/api/events/{evs[0].id}/split/{raw_ids[1]}")
    assert r_split.status_code == 200
    assert r_split.json()["ok"] is True
    assert r_split.json()["new_event_id"] != evs[0].id


def test_source_packs_discourse_matching_and_triage_state(client, db_session):
    # Source packs list & toggle
    r_packs = client.get("/api/sources/packs")
    assert r_packs.status_code == 200
    packs = r_packs.json()
    assert len(packs) == 8
    assert any(p["slug"] == "community-discourse" for p in packs)
    assert any(p["slug"] == "social-video" for p in packs)
    assert any(p["slug"] == "cn-ai-ecosystem" for p in packs)
    assert any(p["slug"] == "optional-bridges" for p in packs)

    r_toggle = client.post("/api/sources/packs/community-discourse/toggle?enabled=false")
    assert r_toggle.status_code == 200
    assert r_toggle.json()["enabled"] is False
    assert client.post("/api/sources/packs/community-discourse/toggle?enabled=true").status_code == 200

    # Seed one news event + one related HN discourse item with top comments
    news_src = db_session.scalar(select(Source).where(Source.slug == "anthropic-news"))
    hn_src = db_session.scalar(select(Source).where(Source.slug == "hackernews-ai"))
    assert news_src is not None and hn_src is not None

    ri_news = RawItem(
        source_id=news_src.id,
        canonical_url="https://www.anthropic.com/news/claude-mcp-update",
        title="Anthropic expands Claude MCP tool ecosystem",
        excerpt="Official announcement on Claude MCP support.",
        language="en",
        content_kind="news",
        category="agent",
        entities_json=["Anthropic", "Claude", "MCP"],
        content_hash=compute_content_hash("Anthropic MCP", "https://www.anthropic.com/news/claude-mcp-update"),
        published_at=utc_now(),
        first_seen_at=utc_now(),
    )
    db_session.add(ri_news)
    db_session.flush()
    ev_news = cluster_item_into_event(db_session, ri_news, news_src)

    ri_disc = RawItem(
        source_id=hn_src.id,
        canonical_url="https://news.ycombinator.com/item?id=999999",
        discussion_url="https://news.ycombinator.com/item?id=999999",
        title="Show HN: Practical experience migrating to Claude MCP servers",
        excerpt="Developer hands-on review of Claude MCP.",
        language="en",
        content_kind="discourse",
        category="agent",
        entities_json=["Anthropic", "Claude", "MCP"],
        raw_metrics_json={
            "points": 180,
            "num_comments": 75,
            "top_comments": [{"author": "dev1", "text": "MCP streamable HTTP made integration way cleaner."}],
        },
        content_hash=compute_content_hash("Show HN MCP", "https://news.ycombinator.com/item?id=999999"),
        published_at=utc_now(),
        first_seen_at=utc_now(),
    )
    db_session.add(ri_disc)
    db_session.commit()

    # Event detail automatically surfaces related community discussion
    r_detail = client.get(f"/api/events/{ev_news.id}")
    assert r_detail.status_code == 200
    assert len(r_detail.json()["related_discussions"]) >= 1

    # Bookmark & Read triage state
    r_state = client.patch(f"/api/events/{ev_news.id}/state", json={"bookmarked": True, "is_read": True})
    assert r_state.status_code == 200
    assert r_state.json()["bookmarked"] is True
    assert r_state.json()["is_read"] is True

    r_bm = client.get("/api/events?bookmarked_only=true")
    assert r_bm.status_code == 200
    assert any(e["id"] == ev_news.id for e in r_bm.json())

    # Discourse feed endpoint
    r_disc = client.get("/api/discourse")
    assert r_disc.status_code == 200
    assert r_disc.json()["total"] >= 1
    assert len(r_disc.json()["posts"][0]["top_comments"]) == 1

    # MCP get_community_discourse tool
    r_mcp = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "get_community_discourse", "arguments": {"query": "MCP"}}},
    )
    assert r_mcp.status_code == 200
    assert r_mcp.json()["result"]["structuredContent"]["count"] >= 1



def test_personal_ai_relay_blocks_ssrf_and_invalid_targets(client, monkeypatch):
    from app.config import settings as app_settings

    monkeypatch.setattr(app_settings, "aihot_public_mode", True)
    monkeypatch.setattr(app_settings, "aihot_public_origin", "https://aihot.toolscc.xyz")

    bad_urls = [
        "ftp://8.8.8.8/v1",
        "http://127.0.0.1:11434/v1",
        "https://127.0.0.1/v1",
        "http://192.168.1.10:3000/v1",
        "http://10.0.0.5:3000/v1",
        "http://172.22.0.2:8000/v1",
        "http://100.100.174.15:3000/v1",
        "https://169.254.169.254/v1",
        "https://localhost/v1",
        "http://8.8.8.8:22/v1",
        "https://user:pass@api.example.com/v1",
        "https://api.example.com/v1?foo=bar",
        "https://aihot.toolscc.xyz/v1",
    ]
    for bad in bad_urls:
        r = client.post(
            "/api/studio/relay",
            json={
                "base_url": bad,
                "api_key": "sk-secret-do-not-echo",
                "model": "gpt-4o-mini",
                "messages": [{"role": "user", "content": "ping"}],
            },
        )
        assert r.status_code == 400, (bad, r.status_code, r.text)
        assert "sk-secret-do-not-echo" not in r.text

    # Validation error must never echo api_key
    r_bad = client.post(
        "/api/studio/relay",
        json={"base_url": "https://api.example.com/v1", "api_key": "sk-super-secret-key", "model": "", "messages": []},
    )
    assert r_bad.status_code == 422
    assert "sk-super-secret-key" not in r_bad.text

    # Oversized payload rejected with 413
    r_big = client.post(
        "/api/studio/relay",
        json={
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-ok",
            "model": "m",
            "messages": [{"role": "user", "content": "a" * 70000}],
        },
    )
    assert r_big.status_code == 413


def test_personal_ai_relay_forwards_and_masks_upstream_errors(client, monkeypatch):
    from app.config import settings as app_settings
    from app.routers import studio as studio_router

    monkeypatch.setattr(app_settings, "aihot_public_mode", True)

    seen: list[tuple[str, dict]] = []

    async def fake_post(target_url: str, *, api_key: str, body: dict):
        seen.append((target_url, body))
        if body["model"] == "bad-key":
            return 401, b'{"error":"invalid key sk-leaked-upstream"}'
        if body["model"] == "html-page":
            return 200, b"<html>not json</html>"
        return 200, json.dumps({"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]}).encode("utf-8")

    monkeypatch.setattr(studio_router, "_post_relay_upstream", fake_post)

    # Normalizes base URL, full /chat/completions URL, and public http://IP:port
    for base in (
        "https://relay.example.com/v1",
        "https://relay.example.com/v1/chat/completions",
        "http://8.8.8.8:3000/v1",
    ):
        r = client.post(
            "/api/studio/relay",
            json={
                "base_url": base,
                "api_key": "sk-user-key",
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": "ping"}],
                "json_mode": False,
            },
        )
        assert r.status_code == 200, r.text
        assert r.headers.get("cache-control") == "no-store"
        assert r.json() == {"content": "OK", "finish_reason": "stop"}

    assert [u for u, _ in seen] == [
        "https://relay.example.com/v1/chat/completions",
        "https://relay.example.com/v1/chat/completions",
        "http://8.8.8.8:3000/v1/chat/completions",
    ]

    # Upstream 401 never leaks upstream error body
    r_unauth = client.post(
        "/api/studio/relay",
        json={
            "base_url": "https://relay.example.com/v1",
            "api_key": "sk-wrong",
            "model": "bad-key",
            "messages": [{"role": "user", "content": "ping"}],
        },
    )
    assert r_unauth.status_code == 401
    assert "sk-leaked-upstream" not in r_unauth.text

    # Non-JSON 200 from wrong base URL returns clean 502 guidance
    r_html = client.post(
        "/api/studio/relay",
        json={
            "base_url": "https://relay.example.com/v1",
            "api_key": "sk-ok",
            "model": "html-page",
            "messages": [{"role": "user", "content": "ping"}],
        },
    )
    assert r_html.status_code == 502
    assert "非 JSON" in r_html.json()["detail"]
