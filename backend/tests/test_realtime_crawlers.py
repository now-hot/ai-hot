from __future__ import annotations

import json
from datetime import timedelta

import httpx
import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app import scheduler
from app.config import Settings, settings
from app.crawler import cn_community, manager, openrouter, reddit, rsshub_bridge, social
from app.crawler.base import CrawledEntry, CrawlResult
from app.database import utc_now
from app.models import Source
from app.seed_sources import INITIAL_SOURCES, SOURCE_PACKS


def _json_response(payload, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )


def _router(routes: dict[str, httpx.Response]):
    async def _fake_get(_client, url, **_kwargs):
        for prefix, resp in routes.items():
            if url.startswith(prefix):
                return resp
        return httpx.Response(404, content=b"not found")

    return _fake_get


def _src(**kw) -> Source:
    base = {
        "slug": "test-src",
        "name": "Test Source",
        "source_type": "rss",
        "url": "https://example.com/feed",
        "config_json": {},
        "language": "en",
    }
    base.update(kw)
    return Source(**base)


def test_bridge_base_url_config_validation():
    assert Settings.validate_bridge_base_url("") == ""
    assert Settings.validate_bridge_base_url("  https://rsshub.example.com/  ") == "https://rsshub.example.com"
    assert Settings.validate_bridge_base_url("http://127.0.0.1:1200/") == "http://127.0.0.1:1200"
    assert Settings.validate_bridge_base_url("https://rss.example.com/subpath/") == "https://rss.example.com/subpath"

    for bad in (
        "ftp://rsshub.example.com",
        "https://user:pass@rsshub.example.com",
        "https://rsshub.example.com?token=1",
        "https://rsshub.example.com#section",
        "http://rsshub.example.com:0",
    ):
        with pytest.raises(ValueError):
            Settings.validate_bridge_base_url(bad)


def test_select_due_sources_fast_and_normal_lanes(db_session):
    fast_sources = manager.select_due_sources(db_session, min_priority=90)
    normal_sources = manager.select_due_sources(db_session, max_priority=89)

    assert fast_sources and normal_sources
    assert all(s.priority >= 90 for s in fast_sources)
    assert all(s.priority <= 89 for s in normal_sources)

    fast_ids = {s.id for s in fast_sources}
    normal_ids = {s.id for s in normal_sources}
    assert fast_ids.isdisjoint(normal_ids)

    all_due = {s.id for s in manager.select_due_sources(db_session)}
    assert fast_ids | normal_ids == all_due


def test_scheduler_registers_dual_lanes_and_enrichment_jobs(monkeypatch):
    jobs = AsyncIOScheduler(timezone="UTC")
    monkeypatch.setattr(scheduler, "scheduler", jobs)
    monkeypatch.setattr(jobs, "start", lambda: None)

    scheduler.start_scheduler()

    fast_job = jobs.get_job("poll_due_sources")
    normal_job = jobs.get_job("poll_normal_sources")
    enrich_job = jobs.get_job("enrich_and_translate_job")
    edition_job = jobs.get_job("publish_daily_edition")

    assert fast_job is not None
    assert fast_job.kwargs["min_priority"] == 90
    assert fast_job.kwargs["max_concurrency"] == settings.crawler_fast_concurrency
    assert fast_job.trigger.interval == timedelta(minutes=1)

    assert normal_job is not None
    assert normal_job.kwargs["max_priority"] == 89
    assert normal_job.kwargs["max_concurrency"] == settings.crawler_normal_concurrency
    assert normal_job.trigger.interval == timedelta(minutes=4)

    assert enrich_job is not None
    assert enrich_job.max_instances == 1
    assert enrich_job.trigger.interval == timedelta(minutes=1)

    assert edition_job is not None


@pytest.mark.asyncio
async def test_fetch_sources_batch_decoupled_skips_post_ingest(db_session, monkeypatch):
    src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    assert src is not None
    monkeypatch.setattr(manager.settings, "enable_free_translation", True)

    calls = {"translate": 0, "enrich": 0}

    async def _fake_translate(db, **kwargs):
        calls["translate"] += 1
        return {"events_translated": 1, "items_translated": 1}

    async def _fake_enrich(db, **kwargs):
        calls["enrich"] += 1
        return {"enriched": 1, "full_text_hits": 0, "repo_hits": 0}

    counter = {"n": 0}

    async def _fake_dispatch(source: Source, known_urls: set[str]) -> CrawlResult:
        counter["n"] += 1
        return CrawlResult(
            status="ok",
            entries=[
                CrawledEntry(
                    external_id=f"decouple-{counter['n']}",
                    url=f"https://openai.com/news/decouple-test-{counter['n']}",
                    title=f"OpenAI releases decoupled pipeline benchmark {counter['n']}",
                    excerpt="Verification entry for decoupled ingestion.",
                    published_at=utc_now(),
                )
            ],
        )

    monkeypatch.setattr(manager, "_dispatch_crawler", _fake_dispatch)
    monkeypatch.setattr(manager, "translate_untranslated_records", _fake_translate)
    monkeypatch.setattr(manager, "enrich_top_recent_events", _fake_enrich)

    # 1. Decoupled scheduled mode: run_post_ingest=False MUST NOT invoke translation or enrichment
    res_fast = await manager.fetch_sources_batch(db_session, [src], max_concurrency=2, run_post_ingest=False)
    assert res_fast["new_items"] == 1
    assert calls == {"translate": 0, "enrich": 0}

    # 2. Separate post-ingest enrichment helper runs cleanly
    enrich_out = await manager.run_post_ingest_enrichment(db_session, event_limit=10, discourse_limit=10, enrich_limit=4)
    assert enrich_out["events_translated"] == 1
    assert enrich_out["enriched"] == 1
    assert calls == {"translate": 1, "enrich": 1}

    # 3. Default run_post_ingest=True remains backwards-compatible for worker --once
    res_default = await manager.fetch_sources_batch(db_session, [src], max_concurrency=2)
    assert res_default["new_items"] == 1
    assert calls == {"translate": 2, "enrich": 2}


@pytest.mark.asyncio
async def test_openrouter_models_parsing_pricing_and_lookback(monkeypatch):
    now = utc_now()
    recent_new = int((now - timedelta(hours=3)).timestamp())
    recent_older = int((now - timedelta(days=2)).timestamp())
    stale_ts = int((now - timedelta(days=30)).timestamp())

    payload = {
        "data": [
            {
                "id": "openai/gpt-old-stale",
                "name": "OpenAI: Stale Legacy",
                "created": stale_ts,
                "context_length": 64000,
                "pricing": {"prompt": "0.00001", "completion": "0.00003"},
                "description": "Too old to appear.",
            },
            {
                "id": "deepseek/deepseek-r2-free",
                "name": "DeepSeek: R2 Free",
                "created": recent_older,
                "context_length": 128000,
                "pricing": {"prompt": "0", "completion": "0"},
                "description": "Open-weight reasoning model.",
            },
            {
                "id": "anthropic/claude-sonnet-4.5",
                "name": "Anthropic: Claude Sonnet 4.5",
                "created": recent_new,
                "context_length": 200000,
                "pricing": {"prompt": "0.000003", "completion": "0.000015"},
                "description": "<p>Frontier coding and reasoning model with <b>extended thinking</b>.</p>",
            },
            {
                "id": "undated/model",
                "name": "Undated Model",
                "context_length": 32000,
            },
        ]
    }

    monkeypatch.setattr(
        openrouter,
        "safe_http_get",
        _router({openrouter.OPENROUTER_MODELS_URL: _json_response(payload)}),
    )

    source = _src(
        slug="openrouter-new-models",
        source_type="openrouter_models",
        url=openrouter.OPENROUTER_MODELS_URL,
        config_json={"lookback_days": 14, "max_items": 10},
    )
    result = await manager._dispatch_crawler(source, set())
    assert result.status == "ok"
    assert [e.external_id for e in result.entries] == [
        "openrouter:anthropic/claude-sonnet-4.5",
        "openrouter:deepseek/deepseek-r2-free",
    ]

    first = result.entries[0]
    assert first.url == "https://openrouter.ai/anthropic/claude-sonnet-4.5"
    assert "Anthropic: Claude Sonnet 4.5" in first.title
    assert "200K" in first.excerpt
    assert "$3/1M" in first.excerpt and "$15/1M" in first.excerpt
    assert "<b>" not in first.excerpt
    assert first.raw_metrics == {
        "platform": "OpenRouter",
        "model_id": "anthropic/claude-sonnet-4.5",
        "context_length": 200000,
        "prompt_price_per_m": 3.0,
        "completion_price_per_m": 15.0,
    }

    second = result.entries[1]
    assert "免费" in second.excerpt
    assert second.raw_metrics["prompt_price_per_m"] == 0.0
    assert second.raw_metrics["completion_price_per_m"] == 0.0


@pytest.mark.asyncio
async def test_rsshub_bridge_unconfigured_silent_and_configured_fetch(monkeypatch):
    # 1. Unconfigured -> silent not_modified with zero HTTP requests
    monkeypatch.setattr(rsshub_bridge.settings, "rsshub_base_url", "")

    async def _forbid_network(*_args, **_kwargs):
        raise AssertionError("Bridge must not call network when base URL is empty")

    monkeypatch.setattr(rsshub_bridge, "safe_http_get", _forbid_network)
    x_source = _src(
        slug="bridge-x-openai",
        source_type="rsshub_bridge",
        url="https://x.com/OpenAI",
        content_kind="discourse",
        config_json={"bridge_kind": "rsshub", "route_path": "/twitter/user/OpenAI", "max_items": 5},
    )
    res_empty = await manager._dispatch_crawler(x_source, set())
    assert res_empty.status == "not_modified"
    assert res_empty.entries == []

    # 2. Invalid route_path rejected before network call
    monkeypatch.setattr(rsshub_bridge.settings, "rsshub_base_url", "https://rsshub.example.com")
    bad_source = _src(
        source_type="rsshub_bridge",
        config_json={"bridge_kind": "rsshub", "route_path": "//evil.example/feed"},
    )
    res_bad = await rsshub_bridge.fetch_rsshub_bridge(bad_source)
    assert res_bad.status == "error"

    # 3. Configured RSSHub -> fetches joined URL with SSRF allow_private setting and parses RSS
    pub = utc_now().strftime("%a, %d %b %Y %H:%M:%S +0000")
    rss_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>OpenAI on X</title>
      <item>
        <title>Introducing GPT-5 API realtime audio</title>
        <link>https://x.com/OpenAI/status/12345</link>
        <guid>12345</guid>
        <pubDate>{pub}</pubDate>
        <description><![CDATA[<p>Lower latency voice model now available.</p>]]></description>
      </item>
    </channel></rss>"""

    captured: dict = {}

    async def _fake_get(_client, url, **kwargs):
        captured["url"] = url
        captured["allow_private"] = kwargs.get("allow_private")
        return httpx.Response(200, content=rss_xml.encode("utf-8"), headers={"ETag": '"b1"'})

    monkeypatch.setattr(rsshub_bridge, "safe_http_get", _fake_get)
    res_ok = await rsshub_bridge.fetch_rsshub_bridge(x_source)
    assert res_ok.status == "ok"
    assert captured["url"] == "https://rsshub.example.com/twitter/user/OpenAI"
    assert captured["allow_private"] == settings.allow_private_source_urls
    assert len(res_ok.entries) == 1
    assert res_ok.entries[0].raw_metrics["platform"] == "X"
    assert res_ok.entries[0].discussion_url == "https://x.com/OpenAI/status/12345"

    # 4. Configured WeWe-RSS with ai_filter_only
    monkeypatch.setattr(rsshub_bridge.settings, "wewe_rss_base_url", "https://wewe.example.com")
    atom_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom"><title>WeWe-RSS</title>
      <entry>
        <id>wx-1</id>
        <title>DeepSeek 推理框架深度剖析</title>
        <link href="https://mp.weixin.qq.com/s/abc"/>
        <updated>{utc_now().isoformat()}</updated>
        <summary>详细拆解开源大模型推理优化细节。</summary>
      </entry>
      <entry>
        <id>wx-2</id>
        <title>周末美食探店指南</title>
        <link href="https://mp.weixin.qq.com/s/def"/>
        <updated>{utc_now().isoformat()}</updated>
        <summary>火锅与甜品推荐。</summary>
      </entry>
    </feed>"""
    monkeypatch.setattr(
        rsshub_bridge,
        "safe_http_get",
        _router({"https://wewe.example.com/feeds/all.atom": httpx.Response(200, content=atom_xml.encode("utf-8"))}),
    )
    wx_source = _src(
        slug="bridge-wechat-all",
        source_type="rsshub_bridge",
        url="https://mp.weixin.qq.com/",
        language="zh",
        config_json={"bridge_kind": "wewe_rss", "route_path": "/feeds/all.atom", "ai_filter_only": True},
    )
    res_wx = await rsshub_bridge.fetch_rsshub_bridge(wx_source)
    assert res_wx.status == "ok"
    assert len(res_wx.entries) == 1
    assert res_wx.entries[0].raw_metrics["platform"] == "微信公众号"
    assert res_wx.entries[0].title == "DeepSeek 推理框架深度剖析"


@pytest.mark.asyncio
async def test_reddit_top_comments_extraction_and_bot_filtering(monkeypatch):
    listing = {
        "data": {
            "children": [
                {
                    "data": {
                        "id": "p1",
                        "title": "DeepSeek local quantization benchmark on RTX 4090",
                        "permalink": "/r/LocalLLaMA/comments/p1/deepseek_bench/",
                        "is_self": True,
                        "score": 420,
                        "num_comments": 45,
                        "created_utc": utc_now().timestamp(),
                    }
                }
            ]
        }
    }
    thread_payload = [
        {"data": {"children": []}},
        {
            "data": {
                "children": [
                    {
                        "kind": "t1",
                        "data": {
                            "author": "AutoModerator",
                            "stickied": True,
                            "score": 999,
                            "body": "Please remember to follow subreddit rules and include your hardware specs.",
                        },
                    },
                    {
                        "kind": "t1",
                        "data": {
                            "author": "[deleted]",
                            "score": 500,
                            "body": "Deleted comment that was originally long enough to exceed threshold.",
                        },
                    },
                    {
                        "kind": "t1",
                        "data": {
                            "author": "shorty",
                            "score": 400,
                            "body": "Nice benchmark!",
                        },
                    },
                    {
                        "kind": "t1",
                        "data": {
                            "author": "gpu_builder",
                            "score": 180,
                            "body": "I tested this Q4_K_M quantization in production on my dual 3090 rig and got 52 tok/s.",
                            "replies": {"data": {"children": [{}, {}]}},
                        },
                    },
                    {
                        "kind": "t1",
                        "data": {
                            "author": "skeptic_dev",
                            "score": 120,
                            "body": "However the main problem is accuracy degradation on long context coding tasks above 32k.",
                            "replies": "",
                        },
                    },
                    {
                        "kind": "t1",
                        "data": {
                            "author": "ml_analyst",
                            "score": 95,
                            "body": "Because of KV cache memory bandwidth, inference latency scales linearly with context window.",
                            "replies": {"data": {"children": [{}]}},
                        },
                    },
                    {
                        "kind": "t1",
                        "data": {
                            "author": "fourth_user",
                            "score": 10,
                            "body": "Really excited to follow how local models evolve over the next few months for everyone.",
                            "replies": "",
                        },
                    },
                ]
            }
        },
    ]

    monkeypatch.setattr(
        reddit,
        "safe_http_get",
        _router({
            "https://www.reddit.com/r/LocalLLaMA/top.json": _json_response(listing),
            "https://www.reddit.com/r/LocalLLaMA/comments/p1/deepseek_bench.json": _json_response(thread_payload),
        }),
    )

    res = await reddit.fetch_reddit(_src(source_type="reddit", config_json={"subreddits": ["LocalLLaMA"]}))
    assert res.status == "ok"
    assert len(res.entries) == 1
    top_comments = res.entries[0].raw_metrics.get("top_comments")
    assert isinstance(top_comments, list) and len(top_comments) == 3
    assert [c["author"] for c in top_comments] == ["gpu_builder", "skeptic_dev", "ml_analyst"]
    assert top_comments[0]["stance"] == "一线实测"
    assert top_comments[0]["replies"] == 2
    assert top_comments[0]["likes"] == 180
    assert top_comments[0]["platform"] == "Reddit"
    assert top_comments[1]["stance"] == "批判质疑"
    assert top_comments[2]["stance"] == "理性分析"


@pytest.mark.asyncio
async def test_v2ex_top_comments_extraction(monkeypatch):
    ts = int(utc_now().timestamp())
    topic = {
        "id": 10086,
        "title": "Claude Code 与 Codex 深度对比体验",
        "url": "https://www.v2ex.com/t/10086",
        "replies": 18,
        "created": ts,
        "node": {"title": "Claude"},
        "member": {"username": "op_user"},
        "content": "最近两个工具都在用，大家体验如何？",
    }
    replies = [
        {"member": {"username": "short_u"}, "content": "顶一下", "thanks": 10},
        {
            "member": {"username": "tester_cn"},
            "content": "我这边实测了两周 Claude Code，处理多文件重构和单测修复比之前稳很多。",
            "thanks": 8,
        },
        {
            "member": {"username": "critic_cn"},
            "content": "但是它的 Token 消耗太贵了，复杂仓库跑几轮上下文就容易触及额度上限。",
            "thanks": 5,
        },
        {
            "member": {"username": "arch_cn"},
            "content": "核心在于上下文缓存和工具调用稳定性对比，不同代码库规模的性价比权衡完全不同。",
            "thanks": 3,
        },
        {
            "member": {"username": "extra_cn"},
            "content": "感觉两者结合起来日常写代码已经足够顺手了，期待后续继续迭代升级。",
            "thanks": 0,
        },
    ]

    monkeypatch.setattr(
        cn_community,
        "safe_http_get",
        _router({
            f"{cn_community.V2EX_API}/topics/show.json": _json_response([topic]),
            f"{cn_community.V2EX_API}/topics/hot.json": _json_response([]),
            f"{cn_community.V2EX_API}/replies/show.json?topic_id=10086": _json_response(replies),
        }),
    )

    res = await cn_community.fetch_v2ex(_src(source_type="v2ex", config_json={"nodes": ["claude"]}))
    assert res.status == "ok"
    assert len(res.entries) == 1
    top_comments = res.entries[0].raw_metrics.get("top_comments")
    assert isinstance(top_comments, list) and len(top_comments) == 3
    assert [c["author"] for c in top_comments] == ["tester_cn", "critic_cn", "arch_cn"]
    assert all(c["platform"] == "V2EX" and c["text_zh"] == c["text"] for c in top_comments)
    assert top_comments[0]["stance"] == "一线实测"
    assert top_comments[1]["stance"] == "批判质疑"
    assert top_comments[2]["stance"] == "理性分析"


@pytest.mark.asyncio
async def test_bluesky_top_comments_extraction(monkeypatch):
    now = utc_now().isoformat()
    post_uri = "at://did:plc:abc/app.bsky.feed.post/xyz123"
    posts = [
        {
            "uri": post_uri,
            "author": {"handle": "researcher.bsky.social", "displayName": "AI Researcher"},
            "record": {"text": "New open-weight LLM drops inference cost by 4x on single GPU.", "createdAt": now},
            "likeCount": 240,
            "repostCount": 35,
            "replyCount": 6,
            "quoteCount": 4,
        }
    ]
    thread_resp = {
        "thread": {
            "replies": [
                {
                    "post": {
                        "author": {"handle": "tiny.bsky.social", "displayName": "Tiny"},
                        "record": {"text": "Awesome!"},
                        "likeCount": 99,
                        "replyCount": 0,
                    }
                },
                {
                    "post": {
                        "author": {"handle": "eng.bsky.social", "displayName": "ML Engineer"},
                        "record": {"text": "I tested this checkpoint in production yesterday and latency dropped significantly."},
                        "likeCount": 42,
                        "replyCount": 3,
                    }
                },
                {
                    "post": {
                        "author": {"handle": "skeptic.bsky.social", "displayName": "Skeptic"},
                        "record": {"text": "However the benchmark comparison omits long-context degradation and license caveats."},
                        "likeCount": 27,
                        "replyCount": 1,
                    }
                },
                {
                    "post": {
                        "author": {"handle": "infra.bsky.social", "displayName": "Infra Dev"},
                        "record": {"text": "Because the architecture uses sparse attention, VRAM usage scales much better."},
                        "likeCount": 15,
                        "replyCount": 0,
                    }
                },
                {
                    "post": {
                        "author": {"handle": "fan.bsky.social", "displayName": "Fan"},
                        "record": {"text": "Looking forward to trying this release out with our team next week."},
                        "likeCount": 2,
                        "replyCount": 0,
                    }
                },
            ]
        }
    }

    monkeypatch.setattr(
        social,
        "safe_http_get",
        _router({
            f"{social.BSKY_SEARCH_HOST}/xrpc/app.bsky.feed.searchPosts": _json_response({"posts": posts}),
            f"{social.BSKY_PUBLIC_HOST}/xrpc/app.bsky.feed.getPostThread": _json_response(thread_resp),
        }),
    )

    res = await social.fetch_bluesky(_src(source_type="bluesky", config_json={"queries": ["LLM"], "min_likes": 20}))
    assert res.status == "ok"
    assert len(res.entries) == 1
    top_comments = res.entries[0].raw_metrics.get("top_comments")
    assert isinstance(top_comments, list) and len(top_comments) == 3
    assert [c["author"] for c in top_comments] == ["ML Engineer", "Skeptic", "Infra Dev"]
    assert top_comments[0]["platform"] == "Bluesky"
    assert top_comments[0]["likes"] == 42
    assert top_comments[0]["replies"] == 3
    assert top_comments[0]["stance"] == "一线实测"
    assert top_comments[1]["stance"] == "批判质疑"
    assert top_comments[2]["stance"] == "理性分析"


def test_seed_sources_integrity_and_new_packs():
    pack_slugs = {p["slug"] for p in SOURCE_PACKS}
    assert "cn-ai-ecosystem" in pack_slugs
    assert "optional-bridges" in pack_slugs

    seen_slugs: set[str] = set()
    for spec in INITIAL_SOURCES:
        slug = spec["slug"]
        assert slug not in seen_slugs, f"Duplicate source slug: {slug}"
        seen_slugs.add(slug)
        assert spec["pack_slug"] in pack_slugs, f"Unknown pack_slug for {slug}: {spec['pack_slug']}"

    by_slug = {spec["slug"]: spec for spec in INITIAL_SOURCES}
    assert by_slug["openrouter-new-models"]["source_type"] == "openrouter_models"
    assert by_slug["openrouter-new-models"]["priority"] >= 90

    bridge_slugs = [
        "bridge-x-openai",
        "bridge-x-anthropic",
        "bridge-x-deepmind",
        "bridge-x-karpathy",
        "bridge-wechat-all",
    ]
    for slug in bridge_slugs:
        assert by_slug[slug]["source_type"] == "rsshub_bridge"
        assert by_slug[slug]["enabled"] is False
        assert by_slug[slug]["pack_slug"] == "optional-bridges"


@pytest.mark.asyncio
async def test_discourse_forum_counts_links_dates_and_filter_before_limit(monkeypatch):
    from app.crawler import rss

    base = "https://example.com/tidbcommunity/forum"
    source = _src(
        url=f"{base}/latest.rss",
        config_json={"discourse_forum": True, "title_ai_filter_only": True, "max_items": 2},
    )

    def topic(
        url, counts="9 posts - 6 participants", title="OpenAI API",
        body="ChatGPT", date="Thu, 12 Dec 2024 18:30:00 +0800",
    ):
        read = "阅读完整话题" if "帖子" in counts else "Read full topic"
        return f"""<item><title>{title}</title><link>{url}</link><pubDate>{date}</pubDate>
            <description><![CDATA[<p>{body}</p><p><small>{counts}</small></p>
            <p><a href="{url}">{read}</a></p>]]></description></item>"""

    items = "".join([
        topic(f"{base}/t/topic/1", "1 post - 3 participants"),
        topic(f"{base}/t/topic/2", "4 posts - 1 participant"),
        topic(f"{base}/t/topic/3", title="周末郊游"),
        topic(f"{base}/t/topic/4", date=""),
        topic(f"{base}/t/topic/5", date="Wed, 31 Feb 2021 10:00:00 +0000"),
        topic(f"{base}/t/topic/6", date="Fri, 01 Jan 2100 00:00:00 +0000"),
        topic("https://other.example.com/tidbcommunity/forum/t/topic/7"),
        topic("http://example.com/tidbcommunity/forum/t/topic/8"),
        topic("https://user@example.com/tidbcommunity/forum/t/topic/9"),
        topic("https://example.com/t/topic/10"),
        topic(f"{base}/u/member/11"),
        topic(f"{base}/t/11/3"),
        topic(f"{base}/t/../11"),
        topic(f"{base}/t/topic/11", date="Thu, 12 Dec 2024 10:30:00"),
        topic(f"{base}/t/topic/12?ref=news#last", "4 个帖子 - 3 位参与者", body="这是正文。"),
        topic(f"{base}/t/renamed/12"),
        topic(f"{base}/t/model/13", body="x" * 800),
        topic(f"{base}/t/model/14"),
    ])
    xml = f'<rss version="2.0"><channel>{items}</channel></rss>'
    monkeypatch.setattr(rss, "safe_http_get", _router({source.url: httpx.Response(200, content=xml.encode())}))

    result = await rss.fetch_rss_source(source)
    assert result.status == "ok"
    first, second = result.entries
    assert first.external_id == "example.com-topic-12"
    assert first.url == first.discussion_url == f"{base}/t/topic/12"
    assert first.excerpt == "这是正文。"
    assert first.raw_metrics == {"platform": "Discourse", "post_count": 4, "participants": 3}
    assert first.published_at.isoformat() == "2024-12-12T10:30:00+00:00"
    assert second.external_id == "example.com-topic-13"
    assert second.excerpt == "x" * 559 + "…"
    assert second.raw_metrics == {"platform": "Discourse", "post_count": 9, "participants": 6}


@pytest.mark.asyncio
async def test_discourse_forum_distinguishes_quiet_feed_from_changed_footer(monkeypatch):
    from app.crawler import rss

    source = _src(config_json={"discourse_forum": True})
    xml = """<rss version="2.0"><channel><item><title>OpenAI API</title>
        <link>https://example.com/t/chat/42</link><pubDate>Thu, 12 Dec 2024 10:30:00 GMT</pubDate>
        <description><![CDATA[<small>99 posts - 20 participants</small><p>Quoted in body</p>
        <small>1 post - 1 participant</small>]]></description></item></channel></rss>"""
    monkeypatch.setattr(rss, "safe_http_get", _router({source.url: httpx.Response(200, content=xml.encode())}))
    quiet = await rss.fetch_rss_source(source)
    assert quiet.status == "ok" and not quiet.entries

    minimum = xml.replace("1 post - 1 participant", "2 posts - 2 participants")
    monkeypatch.setattr(rss, "safe_http_get", _router({source.url: httpx.Response(200, content=minimum.encode())}))
    active = await rss.fetch_rss_source(source)
    assert active.entries[0].raw_metrics == {"platform": "Discourse", "post_count": 2, "participants": 2}

    changed = xml.replace("1 post - 1 participant", "new format")
    monkeypatch.setattr(rss, "safe_http_get", _router({source.url: httpx.Response(200, content=changed.encode())}))
    broken = await rss.fetch_rss_source(source)
    assert broken.status == "error" and "Discourse" in broken.error

    source.config_json = {"discourse_forum": "false"}
    ordinary = await rss.fetch_rss_source(source)
    assert ordinary.status == "ok" and ordinary.entries[0].raw_metrics == {}
    assert "new format" in ordinary.entries[0].excerpt


@pytest.mark.asyncio
async def test_discourse_forum_conditional_request(monkeypatch):
    from app.crawler import rss

    source = _src(config_json={"discourse_forum": True}, etag='"topic"', last_modified="Thu, 12 Dec 2024 10:30:00 GMT")

    async def respond(client, url, **kwargs):
        assert client.headers["If-None-Match"] == source.etag
        assert client.headers["If-Modified-Since"] == source.last_modified
        return httpx.Response(304)

    monkeypatch.setattr(rss, "safe_http_get", respond)
    result = await rss.fetch_rss_source(source)
    assert result.status == "not_modified"
    assert result.etag == source.etag and result.last_modified == source.last_modified
