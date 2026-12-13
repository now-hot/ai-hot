from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, urlsplit

import httpx
import pytest
from sqlalchemy import select

from app.crawler import official, rss
from app.crawler.base import CrawledEntry, CrawlResult
from app.crawler.manager import _ingest_crawl_result
from app.database import utc_now
from app.models import Event, RawItem, Source
from app.seed_sources import seed_initial_sources


@pytest.fixture
def fetch(monkeypatch):
    monkeypatch.setattr(official, "utc_now", lambda: datetime(2026, 12, 13, tzinfo=timezone.utc))

    async def fetch(kind, url, body, status=200, **values):
        requests = []

        async def respond(client, request_url, **options):
            requests.append((request_url, options, dict(client.headers)))
            return httpx.Response(
                status, content=body.encode("utf-8"), headers={"ETag": '"new"', "Last-Modified": "new-date"},
            )

        monkeypatch.setattr(official, "safe_http_get", respond)
        source = Source(source_type="official", url=url, config_json={"format": kind}, **values)
        return await official.fetch_official_source(source), requests

    return fetch


def test_release_anchors_survive_ingestion_and_distinct_updates_keep_separate_events(db_session):
    source = db_session.scalar(select(Source).where(Source.slug == "openai-product-release-notes"))
    page = "https://openai.com/products/release-notes"
    published = utc_now() - timedelta(hours=1)
    result = CrawlResult(status="ok", entries=[
        CrawledEntry(url=page + "?utm_source=rss#feature-a", title="Product update", published_at=published, external_id="a"),
        CrawledEntry(url=page + "#feature-b", title="Product update", published_at=published, external_id="b"),
    ])
    outcome = _ingest_crawl_result(db_session, source, result, 10)
    assert outcome["new_items"] == 2
    assert len(outcome["event_ids"]) == 2
    assert set(db_session.scalars(select(Event.primary_url))) == {page + "#feature-a", page + "#feature-b"}
    result.entries[0].url = page + "#feature-a-renamed"
    assert _ingest_crawl_result(db_session, source, result, 10)["new_items"] == 0
    assert all(item.raw_metrics_json["metadata_only"] for item in db_session.scalars(select(RawItem)))


def test_newsroom_upgrade_invalidates_old_validators_and_preserves_admin_controls(db_session):
    source = db_session.scalar(select(Source).where(Source.slug == "xai-news"))
    source.url = "https://x.ai/news"
    source.source_type = "webpage"
    source.enabled = False
    source.poll_interval_minutes = 123
    source.last_success_at = utc_now()
    source.etag = '"old"'
    db_session.commit()

    seed_initial_sources(db_session)

    assert (source.source_type, source.url) == ("official", "https://spacexsi.com/news")
    assert not source.enabled and source.poll_interval_minutes == 123
    assert source.etag is None and source.last_success_at is None
    source.etag = '"valid-new"'
    db_session.commit()
    seed_initial_sources(db_session)
    assert source.etag == '"valid-new"'


@pytest.mark.asyncio
async def test_metadata_rss_rejects_undated_items_and_does_not_store_body(monkeypatch):
    source = Source(url="https://example.com/feed.xml", config_json={"metadata_only": True, "day_only": True})
    today = utc_now() - timedelta(days=1)
    xml = f"""<rss version="2.0"><channel><title>Example</title>
      <item><title>No date</title><link>https://example.com/undated</link></item>
      <item><title>Release</title><link>https://example.com/releases#new</link>
      <pubDate>{today:%a, %d %b %Y %H:%M:%S GMT}</pubDate><description>Full body</description></item>
    </channel></rss>"""

    async def respond(client, url, **options):
        return httpx.Response(200, content=xml.encode())

    monkeypatch.setattr(rss, "safe_http_get", respond)
    result = await rss.fetch_rss_source(source)
    assert result.status == "ok" and len(result.entries) == 1
    assert result.entries[0].url == "https://example.com/releases#new"
    assert result.entries[0].excerpt == ""
    assert result.entries[0].raw_metrics["published_precision"] == "day"
    assert result.entries[0].published_at == today.replace(hour=0, minute=0, second=0, microsecond=0)


@pytest.mark.asyncio
async def test_release_notes_one_entry_per_day_and_text_fragment(fetch):
    body = """
# Changelog
## December 2026
### December 11
- Added a new Responses API completion event in the streaming protocol.
### December 11
- Added a new audio model in Studio.
### December 10
- Added storage budgets for organizations.
~~~md
### December 9
- An example line in a code fence.
~~~
### December 14
- A future entry stays out of the feed.
"""
    result, _ = await fetch("openai_md", "https://developers.openai.com/api/docs/changelog.md", body)
    assert result.status == "ok"
    assert [item.external_id for item in result.entries] == ["2026-12-11", "2026-12-10"]
    first = result.entries[0]
    parts = urlsplit(first.url)
    assert parts.path == "/api/docs/changelog"
    assert unquote(parts.fragment).startswith(":~:text=Added a new Responses API completion")
    assert first.published_at == datetime(2026, 12, 11, tzinfo=timezone.utc)
    assert first.raw_metrics["published_precision"] == "day"
    assert not first.excerpt


@pytest.mark.asyncio
async def test_gemini_distinct_days_keep_explicit_anchors_and_validate_dates(fetch):
    body = """
## December 9, 2026 <a id="12-09-2026"></a>
- Added a new model.
## December 8, 2026 {#12-08-2026}
- Updated an SDK.
## February 31, 2026 <a id="impossible"></a>
- Invalid date.
"""
    result, _ = await fetch("gemini_md", "https://aistudio.google.com/docs/changelog.md", body)
    assert result.status == "ok"
    assert [urlsplit(item.url).fragment for item in result.entries] == ["12-09-2026", "12-08-2026"]


@pytest.mark.asyncio
async def test_anthropic_cards_include_root_model_and_research_links(fetch):
    body = """
<main>
  <article><time datetime="2026-12-04T10:00:00Z">Dec 4, 2026</time>
    <a href="/research/paper"><h3>A research update</h3></a>
  </article>
  <article><time>December 1, 2026</time>
    <a href="/claude-new"><h3>Introducing Claude</h3></a>
  </article>
  <article><time>December 11, 2026</time>
    <a href="https://example.com/news/external"><h3>External link</h3></a>
  </article>
  <article><time>December 12</time>
    <a href="/news/no-year"><h3>Article with no year</h3></a>
  </article>
</main>
"""
    url = "https://www.anthropic.com/news"
    result, requests = await fetch("anthropic_html", url, body)
    assert result.status == "ok"
    assert [urlsplit(item.url).path for item in result.entries] == ["/research/paper", "/claude-new"]
    assert [entry[0] for entry in requests] == [url]


@pytest.mark.asyncio
async def test_xai_featured_and_earlier_announcements(fetch):
    body = """
<main><div><time>October 22, 2026</time>
  <div><a href="/news/featured" data-track="news.featured">Read post: Grok launches</a></div>
</div>
<a href="/news/previous" data-track="news.previous">
  <div>Oct 10, 2026</div><div>Older update</div>
</a>
</main>
"""
    result, _ = await fetch("xai_html", "https://spacexsi.com/news", body)
    assert result.status == "ok"
    assert [item.title for item in result.entries] == ["Grok launches", "Older update"]
    assert result.entries[0].url == "https://spacexsi.com/news/featured"


@pytest.mark.asyncio
async def test_grok_months_keep_same_day_anchors_and_distinguish_inferred_dates(fetch):
    body = """
<h2 id="january">January</h2>
<div><time>January 10</time><div><div><h3 id="alpha">Alpha</h3></div></div></div>
<div><time>January 10</time><div><div><h3 id="beta">Beta</h3></div></div></div>
<h2 id="unrelated">Introduction</h2>
<div><time>January 11</time><div><div><h3 id="not-a-release">Site navigation</h3></div></div></div>
<h2 id="december-2025">December 2025</h2>
<div><time>December 22</time><div><div><h3 id="gamma">Gamma</h3></div></div></div>
<h2 id="november">November</h2>
<div><time>November 22</time><div><div><h3 id="no-year">No anchor year</h3></div></div></div>
"""
    result, _ = await fetch("grok_html", "https://docs.grok.com/developers/release-notes", body)
    assert result.status == "ok"
    assert [urlsplit(item.url).fragment for item in result.entries] == ["alpha", "beta", "gamma"]
    assert result.entries[0].published_at == datetime(2026, 1, 10, tzinfo=timezone.utc)
    assert [item.raw_metrics["published_precision"] for item in result.entries] == ["inferred_day", "inferred_day", "day"]


@pytest.mark.asyncio
async def test_official_source_checks_conditional_headers_and_keeps_invalid_payload_uncommitted(fetch):
    url = "https://docs.grok.com/build/agents-window/agent-sdk/changelog.md"
    result, calls = await fetch("agent_md", url, "", 304, etag='"old"', last_modified="earlier")
    assert result.status == "not_modified"
    assert result.etag == '"new"'
    assert calls[0][1] == {"allow_private": False, "max_redirects": 0, "max_retries": 0}
    assert calls[0][2]["if-none-match"] == '"old"'
    assert calls[0][2]["if-modified-since"] == "earlier"

    for body in ("<html><h2>Try later</h2></html>", "## 0.1.0 (2026-12-14)\n- Future SDK version."):
        result, _ = await fetch("agent_md", url, body)
        assert result.status == "error"
        assert result.etag is result.last_modified is None

    result, _ = await fetch("agent_md", url, "## 0.1.0 (2026-12-03)\n- New SDK version.")
    assert result.status == "ok"
    assert result.entries[0].external_id == "0.1.0"
