from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.crawler import cn_community, media, reddit, security, social, x_rankings
from app.crawler.base import CrawledEntry, CrawlResult
from app.crawler.manager import _ingest_crawl_result, effective_poll_interval_minutes, fetch_single_source, select_due_sources
from app.database import utc_now
from app.models import RawItem, Source
from app.pipeline.classifier import classify_category, extract_entities
from app.routers.stream import _sse, collect_updates
from app.seed_sources import seed_initial_sources


def _json_response(payload, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(payload).encode(), headers={"content-type": "application/json"})


def _router(routes: dict[str, httpx.Response]):
    async def _fake_get(_client, url, **_kwargs):
        for prefix, resp in routes.items():
            if url.startswith(prefix):
                return resp
        return httpx.Response(404, content=b"not found")

    return _fake_get


def _src(**kw) -> Source:
    base = {"slug": "t", "name": "T", "source_type": "rss", "url": "https://example.com/", "config_json": {}, "language": "en"}
    base.update(kw)
    return Source(**base)


@pytest.mark.asyncio
async def test_x_rankings_ingest_merge_and_refresh(db_session, client, monkeypatch):
    sources = {s.slug: s for s in select_due_sources(db_session, source_type="x_rankings")}
    assert set(sources) == {"xbangdan-topics", "xbangdan-posts", "xpaiming-posts"}
    assert all(s.content_kind == "discourse" and s.poll_interval_minutes == 30 for s in sources.values())
    post_id = (int((utc_now() - timedelta(hours=2)).timestamp() * 1000) - 1288834974657) << 22
    rows = f"""
        <article class="prow-card"><a class="prow-link" href="https://x.com/dev/status/{post_id}">开源大模型实测</a>
        <span class="prow-lk">1,030赞</span><span class="prow-stat"><b>1.2万</b><i>曝光/时</i></span></article>
        <article class="prow-card"><a class="prow-link" href="https://x.com/dev/status/{post_id}">开源大模型实测</a>
        <span class="prow-stat"><b>25万</b><i>曝光</i></span></article>
        <article class="prow-card"><a class="prow-link" href="https://x.com/sport/status/{post_id+1}">足球决赛</a></article>
        <article class="prow-card"><a class="prow-link" href="https://evil.example/status/{post_id}">AI 新闻</a></article>
    """
    global_rows = f"""
        <a class="hot-row tweet-link" href="https://x.com/Dev/status/{post_id}?utm_source=xpaiming.com">
          <div class="t">OpenAI update</div><div class="m">@Dev · Dev · 赞 <!-- -->1.3万 · 曝光/时 4万</div>
          <div class="imp">53.6万<small>曝光</small></div></a>
    """
    routes = {
        x_rankings.POSTS: httpx.Response(200, text=rows),
        x_rankings.GLOBAL_POSTS: httpx.Response(200, text=global_rows),
    }
    monkeypatch.setattr(x_rankings, "safe_http_get", _router(routes))
    first = await fetch_single_source(db_session, sources["xbangdan-posts"])
    assert first["fetched"] == first["new_items"] == 1
    item = db_session.query(RawItem).one()
    assert item.canonical_url == f"https://x.com/i/status/{post_id}"
    assert item.author == "dev" and item.raw_metrics_json["points"] == 1030
    assert item.raw_metrics_json["impressions_per_hour"] == 12000
    assert item.raw_metrics_json["impressions"] == 250000
    published = item.published_at
    for _ in range(2):
        result = await fetch_single_source(db_session, sources["xpaiming-posts"])
        assert result["status"] == "ok" and result["new_items"] == 0
    assert db_session.query(RawItem).count() == 1 and item.published_at == published
    assert len(item.event_links) == 1
    assert select_due_sources(db_session, source_type="x_rankings") == [sources["xbangdan-topics"]]
    sources["xbangdan-topics"].enabled = False
    db_session.flush()
    assert len(select_due_sources(db_session, source_type="x_rankings", force_all=True)) == 2
    posts = client.get("/api/discourse?source_slug=xbangdan-posts").json()["posts"]
    assert len(posts) == 1 and posts[0]["points"] == 13000
    assert posts[0]["impressions"] == 536000 and posts[0]["impressions_per_hour"] == 40000
    merged = client.get("/api/discourse?channel=x&source_slug=xpaiming-posts").json()
    assert merged["total"] == merged["channel_counts"]["x"] == 1
    assert {s["slug"]: s["total_items"] for s in merged["boards"]} == {
        "xbangdan-posts": 1, "xbangdan-topics": 0, "xpaiming-posts": 1,
    }
    snapshots = {s["slug"]: s for s in merged["posts"][0]["board_snapshots"]}
    assert snapshots["xbangdan-posts"]["impressions"] == 250000
    assert snapshots["xpaiming-posts"]["impressions_delta"] == 0
    routes[x_rankings.GLOBAL_POSTS] = httpx.Response(200, text=global_rows.replace("53.6万", "53.5万"))
    await fetch_single_source(db_session, sources["xpaiming-posts"])
    assert item.raw_metrics_json["boards"]["xpaiming-posts"]["impressions_delta"] == -1000
    assert item.published_at == published


@pytest.mark.asyncio
async def test_x_restrictions_are_visible_without_exposing_errors(db_session, client, monkeypatch):
    src = db_session.query(Source).filter_by(slug="xbangdan-posts").one()
    routes = {src.url: httpx.Response(200, headers={"cf-mitigated": "challenge"}, text="<html>Gate</html>")}
    monkeypatch.setattr(x_rankings, "safe_http_get", _router(routes))
    for _ in range(3):
        assert (await fetch_single_source(db_session, src))["status"] == "error"
    assert effective_poll_interval_minutes(src) >= 1440
    src.last_error += " operator-only"
    db_session.commit()
    result = client.get("/api/discourse?channel=x")
    assert "operator-only" not in result.text
    board = next(s for s in result.json()["boards"] if s["slug"] == src.slug)
    assert board["status"] == "restricted" and board["last_success_at"] is None
    assert client.get("/api/discourse?channel=forum").json()["boards"] == []


@pytest.mark.asyncio
async def test_x_ignore_mentions_and_domains_as_ai_evidence(monkeypatch):
    now = utc_now()
    n = (int(now.timestamp() * 1000) - 1288834974657) << 22
    rows = "".join(
        f'<a class="hot-row tweet-link" href="https://x.com/i/status/{n+i}"><div class="t">{text}</div></a>'
        for i, text in enumerate(["今天下雨 https://example.ai/test", "@grok 下雨了吗", "@grok 请比较两种大模型的推理成本"])
    )
    src = _src(url=x_rankings.GLOBAL_POSTS)
    src.etag = '"cache-key"'

    async def respond(http, url, **kwargs):
        assert http.headers["if-none-match"] == src.etag
        assert kwargs["max_retries"] == 0
        return httpx.Response(200, text=rows, headers={"etag": '"next"'})

    monkeypatch.setattr(x_rankings, "safe_http_get", respond)
    result = await x_rankings.fetch_x_rankings(src)
    assert result.status == "ok" and result.etag == '"next"'
    assert [e.external_id for e in result.entries] == [f"x:{n+2}"]


def test_forum_metrics_and_discourse_windows(db_session, client):
    source = db_session.query(Source).filter_by(slug="hf-forum").one()
    now = utc_now()
    for title, count in (("first", 4), ("changed", 9)):
        entry = CrawledEntry(
            url=f"https://discuss.huggingface.co/t/{title}/1", title="用DeepSeek做模型推理",
            external_id="discuss.huggingface.co-topic-1", published_at=now - timedelta(hours=36),
            raw_metrics={"platform": "Discourse", "post_count": count, "participants": 3},
        )
        outcome = _ingest_crawl_result(db_session, source, CrawlResult(status="ok", entries=[entry]), 1)
        assert outcome["new_items"] == (1 if count == 4 else 0)
    assert db_session.query(RawItem).count() == source.total_items == 1
    assert client.get("/api/discourse?days=1").json()["posts"] == []
    assert client.get("/api/discourse?channel=x").json()["posts"] == []
    result = client.get("/api/discourse?channel=forum&days=3&category=opensource&q=DeepSeek").json()
    assert result["total"] == result["channel_counts"]["forum"] == 1
    assert result["posts"][0]["post_count"] == 9 and result["posts"][0]["num_comments"] is None
    assert client.get("/api/discourse?channel=invalid").status_code == 422


def test_discourse_fresh_sample_and_translations_survive_refresh(db_session, client):
    source = db_session.query(Source).filter_by(slug="hackernews-ai").one()
    now = utc_now()
    comment = {"text": "Thread", "author": "visitor", "text_zh": "已有翻译"}
    entry = CrawledEntry(
        url="https://example.com/story", title="OpenAI AI news", external_id="hn:42",
        published_at=now - timedelta(hours=5),
        raw_metrics={"top_comments": [comment], "points": 8, "recent_comments_1h": 12,
                     "recent_comments_15m": 3, "activity_sampled_at": now.isoformat()},
    )
    for metrics in (entry.raw_metrics, {"top_comments": [], "points": 25}):
        entry.raw_metrics = metrics
        _ingest_crawl_result(db_session, source, CrawlResult(status="ok", entries=[entry]), 1)
    result = client.get("/api/discourse?channel=forum").json()["posts"][0]
    assert result["points"] == 25 and result["recent_comments_1h"] == 12
    assert result["top_comments"][0]["text_zh"] == "已有翻译"
    entry.raw_metrics = {"activity_sampled_at": (now - timedelta(hours=1)).isoformat()}
    _ingest_crawl_result(db_session, source, CrawlResult(status="ok", entries=[entry]), 1)
    assert client.get("/api/discourse").json()["posts"][0]["recent_comments_1h"] is None


def test_community_defaults_do_not_override_custom_schedule(db_session):
    hn = db_session.query(Source).filter_by(slug="hackernews-ai").one()
    hn.enabled = False
    hn.poll_interval_minutes = 47
    hn.config_json = {"recent_activity": False}
    db_session.commit()
    assert seed_initial_sources(db_session) == 0
    assert hn.poll_interval_minutes == 47 and hn.enabled is False
    assert hn.config_json == {"recent_activity": False}


def test_chinese_product_boundaries_and_versioned_releases():
    assert {"NVIDIA", "DeepSeek", "GPT"} <= set(extract_entities("英伟达用DeepSeek与GPT-6.3做对照", ""))
    assert "DeepSeek" not in extract_entities("MyDeepSeekKit", "")
    assert classify_category("正式发布 DeepSeek V4.1") == "model_release"
    assert classify_category("DeepSeek V4.1 对比实测") != "model_release"
    assert classify_category("processed 2 billion tokens") != "funding"
    assert classify_category("company raised $2 billion in funding") == "funding"


@pytest.mark.asyncio
async def test_x_topics_and_blocked_pages(monkeypatch):
    html = """
        <details class="hwe-row" data-c="ai" data-hwk="模型 推理">
          <span class="hwe-t">新模型发布</span><span class="hwe-s">首次提供本地推理</span>
          <span class="hwe-r"><b>1.2亿</b></span><span class="hwe-m">AI 科技 · 75 帖 · 42 人在说 · 23:41 首发</span>
          <div class="hwe-trail">最早 12-31 23:41 由 @dev 发出</div>
          <a class="hwe-sam" href="https://x.com/i/status/2131470192236515461"></a>
        </details>
        <details class="hwe-row" data-c="other"><span class="hwe-t">周末出行</span></details>
    """
    routes = {x_rankings.TOPICS: httpx.Response(200, text=html)}
    monkeypatch.setattr(x_rankings, "safe_http_get", _router(routes))
    monkeypatch.setattr(x_rankings, "utc_now", lambda: datetime(2027, 1, 1, tzinfo=timezone.utc))
    source = _src(url=x_rankings.TOPICS)
    result = await x_rankings.fetch_x_rankings(source)
    assert result.status == "ok" and len(result.entries) == 1
    entry = result.entries[0]
    assert entry.discussion_url == "https://x.com/i/status/2131470192236515461"
    assert entry.published_at == datetime(2026, 12, 31, 15, 41, tzinfo=timezone.utc)
    assert entry.raw_metrics == {"platform": "X", "impressions": 120000000, "post_count": 75, "participants": 42}
    for status in (200, 403, 429):
        routes[x_rankings.TOPICS] = httpx.Response(status, text="<html>Blocked</html>")
        assert (await x_rankings.fetch_x_rankings(source)).status == "error"


@pytest.mark.asyncio
async def test_bluesky_filters_replies_low_engagement_and_non_ai(monkeypatch):
    now = utc_now().isoformat()
    posts = [
        {
            "uri": "at://did:plc:x/app.bsky.feed.post/abc",
            "author": {"handle": "dev.bsky.social", "displayName": "Dev"},
            "record": {"text": "New open-weight LLM beats GPT on coding benchmarks", "createdAt": now},
            "likeCount": 120, "repostCount": 10, "replyCount": 7, "quoteCount": 2,
        },
        {  # reply -> dropped
            "uri": "at://did:plc:x/app.bsky.feed.post/r1",
            "author": {"handle": "a.bsky.social"},
            "record": {"text": "LLM reply", "createdAt": now, "reply": {"parent": {}}},
            "likeCount": 500,
        },
        {  # not AI -> dropped
            "uri": "at://did:plc:x/app.bsky.feed.post/n1",
            "author": {"handle": "b.bsky.social"},
            "record": {"text": "Lovely sunset at the beach today", "createdAt": now},
            "likeCount": 900,
        },
        {  # too few likes -> dropped
            "uri": "at://did:plc:x/app.bsky.feed.post/l1",
            "author": {"handle": "c.bsky.social"},
            "record": {"text": "My LLM agent setup", "createdAt": now},
            "likeCount": 2,
        },
    ]
    monkeypatch.setattr(social, "safe_http_get", _router({social.BSKY_SEARCH_HOST: _json_response({"posts": posts})}))
    res = await social.fetch_bluesky(_src(source_type="bluesky", config_json={"queries": ["LLM"], "min_likes": 20}))
    assert res.status == "ok"
    assert len(res.entries) == 1
    e = res.entries[0]
    assert e.url == "https://bsky.app/profile/dev.bsky.social/post/abc"
    assert e.raw_metrics["platform"] == "Bluesky"
    assert e.raw_metrics["num_comments"] == 7


@pytest.mark.asyncio
async def test_mastodon_tag_timeline_and_trends(monkeypatch):
    now = utc_now().isoformat()
    tag_status = {
        "url": "https://mastodon.social/@a/1", "content": "<p>Running a local LLM with Ollama</p>",
        "favourites_count": 5, "reblogs_count": 1, "replies_count": 2, "created_at": now,
        "account": {"acct": "a", "display_name": "A"}, "language": "en", "tags": [{"name": "LLM"}],
    }
    boosted = dict(tag_status, url="https://mastodon.social/@b/2", reblog={"id": "x"})
    trend_off_topic = dict(tag_status, url="https://mastodon.social/@c/3", content="<p>Cats!</p>", favourites_count=900)
    monkeypatch.setattr(
        social,
        "safe_http_get",
        _router({
            "https://mastodon.social/api/v1/timelines/tag/": _json_response([tag_status, boosted]),
            "https://mastodon.social/api/v1/trends/statuses": _json_response([trend_off_topic]),
        }),
    )
    res = await social.fetch_mastodon(_src(source_type="mastodon", url="https://mastodon.social/", config_json={"tags": ["LLM"]}))
    assert res.status == "ok"
    assert [e.url for e in res.entries] == ["https://mastodon.social/@a/1"]


@pytest.mark.asyncio
async def test_v2ex_nodes_kept_hot_list_ai_filtered(monkeypatch):
    ts = int(utc_now().timestamp())
    node_topic = {"id": 1, "title": "订阅续费问题", "url": "https://www.v2ex.com/t/1", "replies": 12, "created": ts,
                  "node": {"title": "OpenAI"}, "member": {"username": "u1"}, "content": "求助"}
    hot_ai = {"id": 2, "title": "DeepSeek 新模型实测", "url": "https://www.v2ex.com/t/2", "replies": 40, "created": ts,
              "node": {"title": "分享"}, "member": {"username": "u2"}}
    hot_other = {"id": 3, "title": "周末去哪儿玩", "url": "https://www.v2ex.com/t/3", "replies": 90, "created": ts,
                 "node": {"title": "生活"}, "member": {"username": "u3"}}
    monkeypatch.setattr(
        cn_community,
        "safe_http_get",
        _router({
            f"{cn_community.V2EX_API}/topics/show.json": _json_response([node_topic]),
            f"{cn_community.V2EX_API}/topics/hot.json": _json_response([hot_ai, hot_other]),
        }),
    )
    res = await cn_community.fetch_v2ex(_src(source_type="v2ex", config_json={"nodes": ["openai"]}))
    assert res.status == "ok"
    assert [e.external_id for e in res.entries] == ["v2ex:2", "v2ex:1"]
    assert all(e.language == "zh" for e in res.entries)


@pytest.mark.asyncio
async def test_juejin_rank_and_api_error(monkeypatch):
    payload = {"err_no": 0, "data": [{
        "content": {"content_id": "771", "title": "Qwen 本地部署调优", "brief": "", "ctime": 0},
        "content_counter": {"view": 100, "like": 9, "collect": 2, "comment_count": 5, "hot_rank": 800},
        "author": {"name": "作者"},
    }]}
    monkeypatch.setattr(cn_community, "safe_http_get", _router({"https://api.juejin.cn/": _json_response(payload)}))
    res = await cn_community.fetch_juejin(_src(source_type="juejin"))
    assert res.status == "ok"
    assert res.entries[0].url == "https://juejin.cn/post/771"
    assert res.entries[0].raw_metrics["points"] == 11

    monkeypatch.setattr(cn_community, "safe_http_get", _router({"https://api.juejin.cn/": _json_response({"err_no": 2, "err_msg": "bad"})}))
    res = await cn_community.fetch_juejin(_src(source_type="juejin"))
    assert res.status == "error"


@pytest.mark.asyncio
async def test_reddit_json_then_rss_fallback(monkeypatch):
    listing = {"data": {"children": [
        {"data": {"id": "p1", "title": "Llama fine-tune results", "permalink": "/r/LocalLLaMA/comments/p1/x/",
                  "is_self": True, "score": 300, "num_comments": 50, "created_utc": utc_now().timestamp()}},
        {"data": {"id": "p2", "title": "Low score", "permalink": "/r/LocalLLaMA/comments/p2/y/", "score": 3}},
    ]}}
    monkeypatch.setattr(reddit, "safe_http_get", _router({"https://www.reddit.com/r/LocalLLaMA/top.json": _json_response(listing)}))
    res = await reddit.fetch_reddit(_src(source_type="reddit", config_json={"subreddits": ["LocalLLaMA"]}))
    assert res.status == "ok"
    assert len(res.entries) == 1
    assert res.entries[0].url == "https://www.reddit.com/r/LocalLLaMA/comments/p1/x/"

    atom = (
        '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">'
        '<entry><id>t3_p9</id><title>GPU benchmark thread</title>'
        '<link href="https://www.reddit.com/r/LocalLLaMA/comments/p9/z/"/>'
        f'<updated>{utc_now().isoformat()}</updated></entry></feed>'
    )
    monkeypatch.setattr(
        reddit,
        "safe_http_get",
        _router({
            "https://www.reddit.com/r/LocalLLaMA/top.json": httpx.Response(403, content=b"blocked"),
            "https://www.reddit.com/r/LocalLLaMA/top/.rss": httpx.Response(200, content=atom.encode()),
        }),
    )
    res = await reddit.fetch_reddit(_src(source_type="reddit", config_json={"subreddits": ["LocalLLaMA"]}))
    assert res.status == "ok"
    assert res.entries[0].raw_metrics["via"] == "rss"

    monkeypatch.setattr(reddit, "safe_http_get", _router({}))
    res = await reddit.fetch_reddit(_src(source_type="reddit", config_json={"subreddits": ["LocalLLaMA"]}))
    assert res.status == "error"


@pytest.mark.asyncio
async def test_youtube_and_podcast_feeds(monkeypatch):
    now = utc_now().isoformat()
    yt = (
        '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" '
        'xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/">'
        '<title>Two Minute Papers</title><entry><id>yt:video:abc</id><yt:videoId>abc</yt:videoId>'
        '<title>NVIDIA AI makes physics fast</title><link rel="alternate" href="https://www.youtube.com/watch?v=abc"/>'
        f'<published>{now}</published><media:group><media:description>Paper ❤️ review</media:description>'
        '<media:community><media:statistics views="1234"/></media:community></media:group></entry></feed>'
    )
    async def _yt(_client, url, **_kw):
        return httpx.Response(200, content=yt.encode("utf-8"))
    monkeypatch.setattr(media, "safe_http_get", _yt)
    res = await media.fetch_youtube_channel(_src(source_type="youtube", url="https://www.youtube.com/feeds/videos.xml?channel_id=X"))
    assert res.status == "ok"
    e = res.entries[0]
    assert e.url == "https://www.youtube.com/watch?v=abc"
    assert e.raw_metrics["video_id"] == "abc"
    assert e.author == "Two Minute Papers"

    pod = (
        '<?xml version="1.0"?><rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">'
        '<channel><title>Practical AI</title><item><title>Agents in the enterprise</title>'
        '<link>https://example.com/ep1</link><guid>ep1</guid><itunes:duration>3:48:01</itunes:duration>'
        '<enclosure url="https://cdn.example.com/ep1.mp3" type="audio/mpeg" length="1"/>'
        f'<pubDate>{utc_now().strftime("%a, %d %b %Y %H:%M:%S +0000")}</pubDate></item></channel></rss>'
    )
    captured: dict = {}
    async def _pod(_client, url, **kw):
        captured.update(kw)
        return httpx.Response(200, content=pod.encode())
    monkeypatch.setattr(media, "safe_http_get", _pod)
    res = await media.fetch_podcast(_src(source_type="podcast", url="https://example.com/feed"))
    assert res.status == "ok"
    assert res.entries[0].raw_metrics["duration_seconds"] == 3 * 3600 + 48 * 60 + 1
    assert res.entries[0].raw_metrics["audio_url"] == "https://cdn.example.com/ep1.mp3"
    assert captured["max_bytes"] == media.PODCAST_MAX_BYTES


@pytest.mark.asyncio
async def test_safe_http_get_retries_transient_but_not_ssrf(monkeypatch):
    monkeypatch.setattr(security.asyncio, "sleep", _no_sleep)
    calls = {"n": 0}

    async def _flaky(*_a, **_kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom")
        if calls["n"] == 2:
            return httpx.Response(503)
        return httpx.Response(200, content=b"ok")

    monkeypatch.setattr(security, "_safe_http_get_once", _flaky)
    resp = await security.safe_http_get(None, "https://example.com/", max_retries=2)
    assert resp.status_code == 200 and calls["n"] == 3

    calls["n"] = 0
    async def _always_503(*_a, **_kw):
        calls["n"] += 1
        return httpx.Response(503)
    monkeypatch.setattr(security, "_safe_http_get_once", _always_503)
    resp = await security.safe_http_get(None, "https://example.com/", max_retries=1)
    assert resp.status_code == 503 and calls["n"] == 2

    calls["n"] = 0
    async def _unsafe(*_a, **_kw):
        calls["n"] += 1
        raise security.UnsafeUrlError("blocked")
    monkeypatch.setattr(security, "_safe_http_get_once", _unsafe)
    with pytest.raises(security.UnsafeUrlError):
        await security.safe_http_get(None, "https://example.com/", max_retries=3)
    assert calls["n"] == 1


async def _no_sleep(_s):
    return None


def test_failing_sources_back_off(db_session):
    src = _src(slug="backoff-probe", poll_interval_minutes=20, enabled=True)
    assert effective_poll_interval_minutes(src) == 20
    src.consecutive_failures = 2
    assert effective_poll_interval_minutes(src) == 80
    src.consecutive_failures = 20
    assert effective_poll_interval_minutes(src) == 360

    db_session.add(src)
    db_session.commit()
    src.last_fetched_at = utc_now() - timedelta(minutes=30)
    db_session.commit()
    due_slugs = {s.slug for s in select_due_sources(db_session)}
    assert "backoff-probe" not in due_slugs  # 30 min < 360 min backoff
    src.consecutive_failures = 0
    db_session.commit()
    assert "backoff-probe" in {s.slug for s in select_due_sources(db_session)}


def test_stream_collect_updates_and_sse_format(db_session):
    since = utc_now() - timedelta(seconds=1)
    assert collect_updates(db_session, since) is None

    src = db_session.query(Source).first()
    db_session.add(RawItem(
        source_id=src.id, canonical_url="https://example.com/live-1", title="Live item",
        excerpt="", content_hash="h1", published_at=utc_now(), first_seen_at=utc_now(),
    ))
    db_session.commit()
    upd = collect_updates(db_session, since)
    assert upd and upd["new_items"] == 1
    assert upd["samples"][0]["source"] == src.name

    frame = _sse("update", {"new_items": 1, "t": "中文"})
    assert frame.startswith("event: update\ndata: ") and frame.endswith("\n\n")
    assert "中文" in frame
