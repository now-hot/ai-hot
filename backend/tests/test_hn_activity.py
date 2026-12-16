from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.crawler import hackernews
from app.models import Source


NOW = datetime(2025, 4, 12, 15, tzinfo=timezone.utc)
TS = int(NOW.timestamp())
STORY = {
    "objectID": "10", "title": "OpenAI releases a new language model", "points": 90,
    "num_comments": 23, "created_at_i": TS - 7200,
}


@pytest.mark.asyncio
async def test_hn_sample_counts_unique_recent_comments_for_selected_stories(monkeypatch):
    monkeypatch.setattr(hackernews, "utc_now", lambda: NOW)
    stories = [STORY, {**STORY, "objectID": "20", "points": 70}, {**STORY, "objectID": "30"}]
    comments = [
        {"objectID": "100", "story_id": 10, "created_at_i": TS - 300},
        {"objectID": 100, "story_id": "10", "created_at_i": TS - 300},
        {"objectID": "101", "story_id": "10", "created_at_i": TS - 900},
        {"objectID": "102", "story_id": 10, "created_at_i": TS - 3599},
        {"objectID": "103", "story_id": 10, "created_at_i": TS - 3600},
        {"objectID": "104", "story_id": 20, "created_at_i": TS + 1},
        {"objectID": "105", "story_id": 30, "created_at_i": TS - 60},
        {"objectID": "106", "story_id": 10, "created_at_i": None},
        {"story_id": 10, "created_at_i": TS - 20},
        None,
    ]
    get = AsyncMock(side_effect=[
        httpx.Response(200, json={"hits": stories}),
        httpx.Response(200, json={"children": []}),
        httpx.Response(200, json={"hits": comments, "nbHits": 2000}),
    ])
    monkeypatch.setattr(hackernews, "safe_http_get", get)
    source = Source(config_json={"recent_activity": True, "max_items": 2, "max_comment_fetches": 1})
    result = await hackernews.fetch_hackernews_ai(source)

    assert result.status == "ok"
    assert [e.external_id for e in result.entries] == ["hn:10", "hn:20"]
    first, second = result.entries
    assert first.published_at == NOW - timedelta(hours=2)
    assert first.raw_metrics["num_comments"] == 23
    assert first.raw_metrics["recent_comments_1h"] == 3
    assert first.raw_metrics["recent_comments_15m"] == 1
    assert first.raw_metrics["last_comment_at"] == (NOW - timedelta(minutes=5)).isoformat()
    assert first.raw_metrics["activity_sampled_at"] == NOW.isoformat()
    assert second.raw_metrics["recent_comments_1h"] == second.raw_metrics["recent_comments_15m"] == 0
    assert second.raw_metrics["last_comment_at"] is None
    assert second.raw_metrics["activity_sampled_at"] == NOW.isoformat()
    assert get.await_count == 3
    assert get.await_args_list[1].args[1].endswith("/items/10")
    request = get.await_args_list[2]
    assert request.kwargs == {"max_retries": 0, "max_redirects": 0}
    assert parse_qs(urlsplit(request.args[1]).query) == {
        "tags": ["comment"], "numericFilters": [f"created_at_i>{TS - 3600}"], "hitsPerPage": ["500"],
        "attributesToRetrieve": ["objectID,story_id,story_title,created_at_i"], "attributesToHighlight": ["none"],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("sample", [
    None, httpx.ReadTimeout("timeout"), httpx.Response(429), httpx.Response(200, text="invalid"),
    httpx.Response(200, json={"hits": None}),
])
async def test_hn_disabled_or_failed_sample_preserves_story_metrics(monkeypatch, sample):
    get = AsyncMock(side_effect=[httpx.Response(200, json={"hits": [STORY]}), sample])
    monkeypatch.setattr(hackernews, "safe_http_get", get)
    config = {"max_comment_fetches": 0}
    if sample is not None:
        config["recent_activity"] = True
    result = await hackernews.fetch_hackernews_ai(Source(config_json=config))

    assert get.await_count == (1 if sample is None else 2)
    assert result.status == "ok"
    assert result.entries[0].raw_metrics == {
        "points": 90, "num_comments": 23, "platform": "Hacker News",
        "hn_url": "https://news.ycombinator.com/item?id=10", "top_comments": [],
    }
