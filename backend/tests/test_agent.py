from datetime import timedelta
from io import BytesIO
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import feedparser
import pytest
from sqlalchemy import select

from app.config import Settings, settings
from app.database import utc_now
from app.models import Event, EventItem, RawItem, Source
from app.routers import agent

API = "/api/v1/agent"
ORIGIN = "https://news.example.com"


def test_skill_origin_is_explicit_and_validated():
    assert Settings.validate_public_origin(ORIGIN + "/") == ORIGIN
    assert Settings.validate_public_origin("http://127.0.0.1:3002") == "http://127.0.0.1:3002"
    for invalid in ["http://news.example.com", ORIGIN + "/admin", ORIGIN + "?key=abc", "https://name@news.example.com"]:
        with pytest.raises(ValueError):
            Settings.validate_public_origin(invalid)


@pytest.fixture()
def public_news(db_session, monkeypatch):
    now = utc_now()
    monkeypatch.setattr(agent, "utc_now", lambda: now)
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "aihot_public_origin", ORIGIN)
    sources = db_session.scalars(select(Source).limit(3)).all()

    def add(title, ages, kind="news", category="product", score=0):
        event = Event(
            title=title, slug=str(uuid4()), summary="中文 <摘要> & 证据\x03", category=category,
            entities_json=["OpenAI"], content_kind=kind, importance_score=score,
            bookmarked=True, is_read=True, ai_analysis_json={"secret": "private analysis"},
            last_activity_at=now - timedelta(hours=min(age for _, age in ages)),
        )
        db_session.add(event)
        for i, (source, age) in enumerate(ages):
            item = RawItem(
                source_id=sources[source].id, content_kind=kind, content_hash=str(uuid4()),
                title=f"报道 {i}", canonical_url=f"https://example.org/{uuid4()}",
                published_at=now - timedelta(hours=age), raw_metrics_json={"secret": "private data"},
            )
            event.item_links.append(EventItem(raw_item=item))
        db_session.commit()
        return event.id

    return add


def test_hot_counts_sources_once_and_decays(client, public_news):
    public_news("重复转载", [(0, 1), (0, 2), (0, 3)], score=95)
    multi = public_news("交叉报道", [(1, 8), (2, 6)])
    public_news("过往热点", [(0, 64), (1, 65), (2, 66)])
    hot = client.get(API + "/hot?window=7d")
    assert hot.status_code == 200
    assert hot.headers["content-type"].startswith("text/markdown")
    assert hot.text.index("交叉报道") < hot.text.index("重复转载") < hot.text.index("过往热点")
    assert "2 个信源" in hot.text and "private" not in hot.text
    assert ORIGIN + API + "/events/" + multi in hot.text
    detail = client.get(API + "/events/" + multi)
    assert detail.text.index("报道 0") < detail.text.index("报道 1")
    assert "https://example.org/" in detail.text and "private" not in detail.text
    latest = client.get(API + "/latest?limit=1").text
    assert "重复转载" in latest and "交叉报道" not in latest


def test_public_periods_exclude_other_content_and_empty(client, public_news):
    public_news("过往新闻", [(0, 25)])
    public_news("更早新闻", [(0, 169)])
    public_news("尚未发布", [(0, -1)])
    discussion = public_news("讨论区内容", [(0, 1)], kind="discourse")
    assert client.get(API + "/events/" + discussion).status_code == 404
    for path in ["/latest", "/daily", "/hot"]:
        assert agent.EMPTY in client.get(API + path).text
    weekly = client.get(API + "/weekly").text
    assert "过往新闻" in weekly and "更早新闻" not in weekly
    monthly = client.get(API + "/monthly").text
    assert "更早新闻" in monthly and "尚未发布" not in monthly and "讨论区内容" not in monthly
    assert not ET.fromstring(client.get(API + "/rss.xml").content).findall("channel/item")


def test_search_rss_and_validation(client, public_news):
    key = public_news("开发者 A&B · 100% 新品", [(0, 5)])
    public_news("无关新闻", [(0, 1)], category="industry")
    assert "开发者" in client.get(API + "/search?q=openai").text
    results = client.get(API + "/search", params={"q": "%"}).text
    assert "开发者" in results and "无关新闻" not in results
    for path in ["/search", "/search?q=%20", "/search?q=" + "a" * 81, "/latest?limit=31",
                 "/hot?window=9d", "/rss.xml?category=bogus", "/latest?bookmarked_only=true"]:
        assert client.get(API + path).status_code == 422
    rss = client.get(API + "/rss.xml", params={"q": "开发者", "category": "product"})
    assert rss.headers["content-type"].startswith("application/rss+xml")
    parsed = feedparser.parse(rss.content)
    assert not parsed.bozo and len(parsed.entries) == 1
    entry = parsed.entries[0]
    assert entry.id == entry.link == f"{ORIGIN}/events/{key}"
    assert "A&B" in entry.title and entry.published_parsed
    assert "private" not in rss.text


def test_public_capabilities_and_skill_bound_to_site(client, public_news):
    assert client.get("/api/editions").json() == []
    assert "暂无已发布" in client.get(API + "/edition").text
    assert agent.EMPTY in client.get(API + "/featured").text
    assert client.get("/api/events?featured=true").json() == []
    instructions = client.get(API)
    assert instructions.status_code == 200 and ORIGIN + API + "/search" in instructions.text
    result = client.get(API + "/skill.zip", headers={"Host": "localhost:8000"})
    assert result.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(result.content)) as archive:
        assert archive.namelist() == ["now-aihot/SKILL.md"]
        skill = archive.read(archive.namelist()[0]).decode()
    assert "name: now-aihot" in skill and ORIGIN + API in skill and "localhost" not in skill
    assert client.get("/api/settings").status_code in (401, 404)
    assert client.post("/mcp", json={}).status_code == 401
    assert client.post(API + "/hot").status_code == 405


def test_agent_express_viral_filter_and_metrics(client, db_session, monkeypatch):
    from app.models import ExpressPost

    now = utc_now()
    monkeypatch.setattr(agent, "utc_now", lambda: now)
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "aihot_public_origin", ORIGIN)

    viral_post = ExpressPost(
        platform="x",
        external_post_id="2138000000000000901",
        canonical_url="https://x.com/OpenAI/status/2138000000000000901",
        author_handle="OpenAI",
        author_name="OpenAI",
        author_role="company",
        is_official=True,
        original_text="Introducing GPT-Ada with 92% benchmark score.",
        translated_text="发布 GPT-Ada，基准测试达到 92%。",
        language="en",
        translation_status="free_translated",
        is_ai_relevant=True,
        express_category="new_model",
        metrics_json={"likes": 1800, "views": 250000, "reposts": 420, "thread_count": 4},
        importance_score=92.0,
        published_at=now - timedelta(hours=2),
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=2),
    )
    quiet_post = ExpressPost(
        platform="x",
        external_post_id="2138000000000000902",
        canonical_url="https://x.com/blogger_x/status/2138000000000000902",
        author_handle="blogger_x",
        author_name="Blogger X",
        author_role="blogger",
        is_official=False,
        original_text="Casual thought about AI tools today.",
        translated_text="今天随手聊聊 AI 工具。",
        language="en",
        translation_status="free_translated",
        is_ai_relevant=True,
        express_category="opinion",
        metrics_json={"likes": 5, "views": 200},
        importance_score=40.0,
        published_at=now - timedelta(hours=1),
        first_seen_at=now - timedelta(hours=1),
        last_activity_at=now - timedelta(hours=1),
    )
    db_session.add_all([viral_post, quiet_post])
    db_session.commit()

    all_resp = client.get(API + "/express?window=24h&sort=latest")
    assert all_resp.status_code == 200
    assert "Blogger X" in all_resp.text and "OpenAI" in all_resp.text
    assert all_resp.text.index("Blogger X") < all_resp.text.index("OpenAI")

    viral_resp = client.get(API + "/express?window=24h&viral_only=true&sort=hot")
    assert viral_resp.status_code == 200
    assert "爆款精选" in viral_resp.text
    assert "OpenAI" in viral_resp.text and "Blogger X" not in viral_resp.text
    assert "1,800 赞" in viral_resp.text and "4 条串推" in viral_resp.text
