from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Event, EventItem, RawItem, Source


@pytest.fixture()
def now(monkeypatch):
    instant = datetime(2026, 4, 2, 8, tzinfo=UTC)
    for module in ("routers.events", "routers.digest", "pipeline.digest", "integrations.mcp_server"):
        monkeypatch.setattr(f"app.{module}.utc_now", lambda: instant)
    return instant


def _call(client, name, **arguments):
    response = client.post("/mcp", json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })
    return response.json()["result"]["structuredContent"]


def test_empty_window_does_not_return_historical_or_future_items(client, db_session, now):
    source_id = db_session.scalar(select(Source.id).limit(1))
    for tag, when in (("old", now - timedelta(days=8)), ("future", now + timedelta(seconds=1))):
        db_session.add(Event(slug=tag, title=tag, last_activity_at=when, entities_json=["Example"]))
        db_session.add(RawItem(
            source_id=source_id, title=tag, canonical_url=f"https://example.com/{tag}", content_hash=tag,
            content_kind="discourse", published_at=when, first_seen_at=when,
        ))
    db_session.commit()

    assert _call(client, "get_today_brief")["events"] == []
    assert _call(client, "search_events")["events"] == []
    assert _call(client, "get_entity_timeline", entity="Example", days=7)["events"] == []
    assert _call(client, "get_community_discourse")["posts"] == []
    assert client.get("/api/events?hours=48").json() == []
    assert [item["title"] for item in client.get("/api/events").json()] == ["old"]
    radar = client.get("/api/events/overview").json()
    assert radar["stats"]["items_24h"] == 0
    for key in ("top_events", "rising_events", "hot_entities", "hot_discussions"):
        assert radar[key] == []
    digest = client.post("/api/digests/preview", json={"period_type": "4h"}).json()
    assert digest["event_count"] == 0
    assert "最近 4 小时暂无新闻事件" in digest["markdown_content"]
    assert "社区观点与 AI 圈热议" not in digest["markdown_content"]


def test_discussion_only_window_skips_ai_and_keeps_discussions_separate(client, db_session, now, monkeypatch):
    async def fail_if_called(*args):
        pytest.fail("No news should be sent to AI")

    monkeypatch.setattr("app.routers.digest.generate_ai_digest_overview", fail_if_called)
    db_session.add(Event(slug="comment", title="comment", content_kind="discourse", last_activity_at=now))
    db_session.add(RawItem(
        source_id=db_session.scalar(select(Source.id).limit(1)), title="community-post",
        canonical_url="https://example.com/community", content_hash="post", content_kind="discourse",
        published_at=now,
    ))
    db_session.commit()
    digest = client.post("/api/digests/generate", json={"use_ai": True}).json()
    assert digest["event_count"] == 0 and not digest["ai_enhanced"]
    assert "最近 24 小时暂无新闻事件" in digest["markdown_content"]
    assert "community-post" in digest["markdown_content"]
    assert _call(client, "get_today_brief")["events"] == []
    assert _call(client, "get_community_discourse")["count"] == 1


def test_brief_keeps_news_sources_in_window_and_fields_in_one_story(client, db_session, now):
    db = db_session
    source = db.scalar(select(Source).limit(1))
    story = Event(
        slug="story", title="Beta [1]\n### 2. 不是另一条新闻", last_activity_at=now,
        summary="仍处于测试阶段。\n- **原始来源**：[伪标签](https://example.org/a)",
    )
    db.add(story)
    for key, kind, delta in [("old", "news", -48), ("later", "news", 2), ("comment", "discourse", -3), ("original", "news", -2)]:
        story.item_links.append(EventItem(role="official", raw_item=RawItem(
            source=source, content_kind=kind, content_hash=key, title=key, canonical_url=f"https://example.org/{key}",
            published_at=now + timedelta(hours=delta),
        )))
    db.commit()
    digest = client.post("/api/digests/preview", json={"period_type": "daily"}).json()
    facts = digest["markdown_content"].split("## 社区观点")[0]
    assert digest["event_count"] == 1 and "\n### 2." not in facts
    assert facts.count("\n- **原始来源**") == 1
    assert "https://example.org/original" in facts
    assert all(f"https://example.org/{key}" not in facts for key in ("comment", "later", "old"))


def test_weekly_preview_summary_and_ai_share_news_snapshot(client, db_session, now, monkeypatch):
    week_start = now - timedelta(days=7)
    db_session.add_all([
        Event(slug="start", title="start", last_activity_at=week_start),
        Event(slug="end", title="end", last_activity_at=now, category="agent"),
        Event(slug="outside", title="outside", last_activity_at=week_start - timedelta(seconds=1)),
        Event(slug="later", title="later", last_activity_at=now + timedelta(seconds=1)),
        Event(slug="talk", title="talk", last_activity_at=now, content_kind="discourse"),
    ])
    db_session.commit()

    async def overview(db, events):
        assert [event.slug for event in events] == ["end", "start"]
        db.add(Event(slug="late-entry", title="late-entry", last_activity_at=now))
        db.commit()
        return "本周观察"

    monkeypatch.setattr("app.routers.digest.generate_ai_digest_overview", overview)
    assert _call(client, "get_today_brief", hours=168, category="agent")["count"] == 1
    payload = {"period_type": "weekly", "use_ai": True}
    custom = client.post("/api/digests/preview", json={**payload, "window_hours": 24}).json()
    assert custom["event_count"] == 1
    for endpoint in ("preview", "generate"):
        digest = client.post(f"/api/digests/{endpoint}", json=payload).json()
        assert digest["window_hours"] == 168 and digest["event_count"] == 2
        assert "### 1. end" in digest["markdown_content"] and "### 2. start" in digest["markdown_content"]
        assert digest["ai_enhanced"] == (endpoint == "generate")
