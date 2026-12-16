from datetime import timedelta
from xml.etree import ElementTree as ET

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import muse_bot
from app.config import settings
from app.crawler import muse
from app.database import ensure_utc, utc_now
from app.models import Event, MuseResource, MuseSubscriber
from app.pipeline.classifier import extract_entities, is_ai_relevant
from app.pipeline.muse import canonical_url, resource_view
from app.seed_muse import CATALOG, seed_muse

API = "/api/muse"


@pytest.fixture(autouse=True)
def initial_muse_catalog(db_session):
    seed_muse(db_session)


def test_initial_catalog_idempotent_source_bounds_and_news(client, db_session):
    seed_muse(db_session)
    assert db_session.scalar(select(func.count()).select_from(MuseResource)) == len(CATALOG)
    db_session.add_all([
        Event(slug="muse-tool", title="Meta Muse gets new tools"),
        Event(slug="other", title="Muse concert"),
        Event(slug="private-invite", title="Meta Muse invite"),
    ])
    db_session.commit()
    data = client.get(API).json()
    assert len(data["items"]) == len(CATALOG)
    assert [n["title"] for n in data["events"]] == ["Meta Muse gets new tools"]
    assert all("status" not in x and "report" not in x and "channel" not in x for x in data["items"])
    assert len({r["url"] for r in data["items"]}) == len(CATALOG)
    assert "Meta Muse" in extract_entities("体验 Meta 的 Muse 连接器")
    assert is_ai_relevant("Meta Muse 正式发布", title_only=True)
    assert not is_ai_relevant("Muse live concert", title_only=True)
    assert not any(x["kind"] == "invite" for x in data["items"])
    assert all(x["growth"] is None for x in data["items"])


def test_moderation_and_syndication_isolate_guests(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "aihot_public_origin", "https://aihot.example")
    payload = {"title": "Another bot", "summary": "New & reviewed", "kind": "bot",
               "url": "https://github.com/Another/Bridge.git?tracking=1#readme"}
    assert client.post(API + "/submissions", json=payload | {"status": "published"}).status_code == 422
    assert client.post(API + "/submissions", json=payload).status_code == 202
    assert client.post(API + "/submissions", json=payload | {"url": "https://github.com/another/bridge/"}).status_code == 409
    row = db_session.scalar(select(MuseResource).where(MuseResource.status == "pending"))
    assert row.url == "https://github.com/another/bridge"
    assert "Another bot" not in client.get(API).text
    assert "Another bot" not in client.get(API + "/rss.xml").text
    action = API + "/moderation/" + row.id
    approve = {"action": "publish", "version": 1, "title": "New bot"}
    assert client.post(action, json=approve).status_code == 401
    assert client.get(API + "/moderation").status_code == 401
    monkeypatch.setattr(settings, "aihot_public_mode", False)
    assert client.get(API + "/moderation").json()["items"][0]["title"] == "Another bot"
    assert client.post(action, json=approve).status_code == 200
    assert client.post(action, json=approve).status_code == 409
    feed = client.get(API + "/rss.xml?kind=bot&q=Another", headers={"Host": "untrusted.example"})
    assert "application/rss+xml" in feed.headers["content-type"]
    output = ET.fromstring(feed.content).findall("channel/item")
    assert len(output) == 1
    assert output[0].findtext("link") == f"https://aihot.example/muse?item={row.id}"
    assert output[0].findtext("description") == "New & reviewed"
    assert client.get(API + "/rss.xml?kind=unknown").status_code == 422
    for _ in range(2):
        assert client.post(API + "/reports", json={"id": row.id, "reason": "inaccurate"}).status_code == 202
    assert "inaccurate" not in client.get(API).text
    flagged = client.get(API + "/moderation?state=reported").json()["items"]
    assert len(flagged) == 1 and flagged[0]["version"] == 3
    assert client.post(action, json={"action": "hide", "version": 2}).status_code == 409
    assert client.post(action, json={"action": "dismiss", "version": 3}).status_code == 200
    assert client.post(action, json={"action": "hide", "version": 4}).status_code == 200
    assert "New bot" not in client.get(API).text
    assert client.post(action, json={"action": "publish", "version": 5}).status_code == 200


def test_invitation_redaction_and_expiry(client, db_session):
    path = API + "/submissions"
    payload = {"kind": "invite", "hours": 6, "url": "https://t.me/example_channel/678?ref=test",
               "title": "ignore this input", "summary": "never echo personal contact"}
    assert client.post(path, json=payload | {"hours": 96}).status_code == 422
    assert client.post(path, json=payload | {"kind": "tool", "title": "Muse 邀请分享"}).status_code == 422
    assert client.post(path, json=payload | {"url": "https://t.me/+private"}).status_code == 422
    assert client.post(path, json=payload).status_code == 202
    entry = db_session.scalar(select(MuseResource).where(MuseResource.kind == "invite"))
    assert entry.title != payload["title"] and entry.summary != payload["summary"]
    assert entry.url == "https://t.me/example_channel/678"
    assert ensure_utc(entry.expires_at) <= utc_now() + timedelta(hours=6)
    action = f"{API}/moderation/{entry.id}"
    assert client.post(action, json={"action": "publish", "version": 1}).status_code == 200
    assert entry.url in client.get(API).text
    assert entry.id in client.get(API + "/rss.xml?kind=invite").text
    entry.expires_at = utc_now() - timedelta(seconds=1)
    db_session.commit()
    assert entry.url not in client.get(API).text
    assert entry.id not in client.get(API + "/rss.xml?kind=invite").text
    assert client.post(API + "/reports", json={"id": entry.id, "reason": "expired"}).status_code == 404
    assert client.post(action, json={"action": "publish", "version": 2}).status_code == 409


def test_moderator_request_origin_and_guest_boundaries(client, db_session, monkeypatch):
    from app.routers import admin_auth

    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "aihot_admin_origin", "https://aihot.example")
    monkeypatch.setattr(admin_auth, "_valid_session", lambda request, db: True)
    path = API + "/moderation/muse-connect"
    decision = {"action": "hide", "version": 1}
    assert client.post(path, json=decision).status_code == 403
    assert client.post(path, json=decision, headers={"Origin": "https://aihot.example"}).status_code == 200
    assert db_session.get(MuseResource, "muse-connect").status == "hidden"


def test_repository_updates_preserve_dated_metadata(db_session):
    row = db_session.get(MuseResource, "muse-connect")
    last = row.pushed_at
    now = utc_now()
    muse._metadata(row, {"stargazers_count": 2, "pushed_at": "unknown", "archived": True}, now)
    assert row.archived and row.pushed_at == last
    assert not muse._discover_repo(db_session, {"full_name": "user/project", "description": "Meta Muse invites"}, now)


def test_readers_do_not_renew_or_import_expired_invitations(db_session):
    now = utc_now()
    assert not muse._social(db_session, "https://t.me/public_muse/123", "Meta Muse invites", now - timedelta(days=1), now)
    assert not muse._social(db_session, "https://example.org/invite", "Meta Muse invites", now, now)
    assert not db_session.scalar(select(MuseResource.id).where(MuseResource.kind == "invite"))


@pytest.mark.parametrize("link", [
    "http://muse.ai/", "https://guest@site.example/", "https://127.0.0.1/path", "https://localhost",
    "https://muse.ai:8000/", "https://example.com/../test", "https://muse.ai/join/personal",
    "https://t.me/joinchat/private", "javascript:alert(1)", "https://[::1]/",
])
def test_public_links(link):
    with pytest.raises(ValueError):
        canonical_url(link)


def test_seed_keeps_moderated_state(client, db_session):
    assert client.post(API + "/moderation/tg-bridge", json={"action": "hide", "version": 1}).status_code == 200
    seed_muse(db_session)
    assert all(r["id"] != "tg-bridge" for r in client.get(API).json()["items"])


@pytest.mark.asyncio
async def test_worker_provenance_bounds_and_growth(db_session, monkeypatch):
    now = utc_now()
    monkeypatch.setattr(muse, "utc_now", lambda: now)
    monkeypatch.setattr(settings, "muse_telegram_channels", "test_muse,invalid url")
    seen = []
    async def get(_client, url, *, params, **kwargs):
        seen.append(url)
        assert kwargs["allow_private"] is False and kwargs["max_redirects"] == 0
        req = httpx.Request("GET", url)
        if url == "https://muse.ai/blog":
            return httpx.Response(200, request=req, text=f"""
              <a href="/blog/feature"><h2>New feature</h2><p>Update</p><time datetime="{now.isoformat()}"></time></a>
              <a href="https://other.example/blog/fake"><h2>Unknown source</h2></a>""")
        if url == "https://t.me/s/test_muse":
            return httpx.Response(200, request=req, text=f"""
             <div data-post="test_muse/123">Meta Muse 邀请码 <time datetime="{now.isoformat()}"></time></div>""")
        if url.endswith("/search/repositories"):
            return httpx.Response(200, request=req, json={"items": [
                {"full_name": "test/demo", "description": "Meta Muse Telegram integration", "stargazers_count": 23},
                {"full_name": "test/music", "description": "Muse live recordings"},
            ]})
        if url.endswith("/znc15/museconnect"):
            return httpx.Response(200, request=req, json={"full_name": "znc15/MuseConnect",
                "stargazers_count": 100, "pushed_at": now.isoformat()})
        return httpx.Response(503, request=req)

    monkeypatch.setattr(muse, "safe_http_get", get)
    db_session.add(MuseResource(url="https://untrusted.example/test", title="Test", kind="tool", summary="Test"))
    db_session.commit()
    row = db_session.get(MuseResource, "muse-connect")
    row.star_history = {str(now.date() - timedelta(days=7)): 83, "2020-01-01": 1}
    db_session.commit()
    stats = await muse.refresh_muse(db_session)
    assert stats["social"] == stats["github"] == stats["blog"] == stats["checked"] == 1
    assert stats["errors"] > 0
    assert resource_view(row)["growth"] == 17 and "2020-01-01" not in row.star_history
    assert all("untrusted.example" not in url for url in seen)
    assert db_session.get(MuseResource, "tg-bridge").stars is not None
    new = db_session.scalars(select(MuseResource).where(MuseResource.channel != "catalog")).all()
    assert {(r.channel, r.status) for r in new} == {
        ("reader", "pending"), ("social", "pending"), ("github", "pending"), ("blog", "published"),
    }
    again = await muse.refresh_muse(db_session)
    assert again["social"] == again["github"] == again["blog"] == 0


@pytest.mark.asyncio
async def test_private_bot_opt_in_commands_and_delivery(db_session, monkeypatch):
    monkeypatch.setattr(muse_bot, "SessionLocal", sessionmaker(db_session.get_bind(), expire_on_commit=False))
    def run(text, kind="private"):
        return muse_bot.reply(db_session, {"text": text, "chat": {"type": kind, "id": 456}})
    assert run("/subscribe all", "group") is None
    assert "MuseConnect" in run("/search Telegram")
    assert "muse.ai/join" in run("/invite")
    assert "已订阅" in run("/subscribe bot")
    db_session.add(MuseResource(
        url="https://example.org/bot", title="Bot for tests", summary="A test bot", kind="bot",
        published_at=utc_now(), status="published",
    ))
    db_session.commit()
    calls = []
    async def fake_send(_client, chat, text):
        calls.append((chat, text))
        return True
    monkeypatch.setattr(muse_bot, "_send", fake_send)
    await muse_bot.notify(None)
    await muse_bot.notify(None)
    assert len(calls) == 1 and calls[0][0] == "456" and "Bot for tests" in calls[0][1]
    assert "已取消" in run("/unsubscribe")
    assert db_session.get(MuseSubscriber, "456") is None
