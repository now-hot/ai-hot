from __future__ import annotations

import json
from datetime import timedelta

import httpx
import pytest

from app.crawler import cn_community, media, reddit, security, social
from app.crawler.manager import effective_poll_interval_minutes, select_due_sources
from app.database import utc_now
from app.models import RawItem, Source
from app.routers.stream import _sse, collect_updates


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
