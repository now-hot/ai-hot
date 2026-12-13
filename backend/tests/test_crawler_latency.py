from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.crawler import manager
from app.crawler.base import CrawledEntry, CrawlResult
from app.database import utc_now
from app.models import FetchRun, RawItem, Source


def _add_source(db: Session, slug: str, host: str) -> Source:
    source = Source(
        slug=slug,
        name=slug,
        source_type="rss",
        url=f"https://{host}/{slug}",
        etag='"previous"',
    )
    db.add(source)
    db.flush()
    return source


def _success(source: Source) -> CrawlResult:
    return CrawlResult(
        status="ok",
        etag='"current"',
        entries=[
            CrawledEntry(
                external_id=source.slug,
                title=f"Test entry {source.slug}",
                url=f"{source.url}/entry",
                published_at=utc_now(),
            )
        ],
    )


@pytest.mark.asyncio
async def test_fast_source_commits_while_another_host_is_still_fetching(db_session, monkeypatch):
    slow = _add_source(db_session, "slow-example", "feeds.example.com")
    same_host = _add_source(db_session, "same-host-example", "feeds.example.com")
    fast = _add_source(db_session, "fast-example", "other.example.net")
    fast_id = fast.id
    db_session.commit()
    db_session.expire_on_commit = True
    monkeypatch.setattr(manager.settings, "enable_free_translation", False)

    slow_started = asyncio.Event()
    release_slow = asyncio.Event()
    fast_committed = asyncio.Event()
    same_host_started = asyncio.Event()

    async def fetch(source: Source, known_urls: set[str]) -> CrawlResult:
        assert object_session(source) is None
        if source.slug == "slow-example":
            slow_started.set()
            await release_slow.wait()
        elif source.slug == "same-host-example":
            same_host_started.set()
        else:
            await slow_started.wait()
        return _success(source)

    ingest = manager._ingest_crawl_result

    def ingest_and_signal(db, source, result, duration_ms):
        outcome = ingest(db, source, result, duration_ms)
        if source.id == fast_id:
            fast_committed.set()
        return outcome

    monkeypatch.setattr(manager, "_dispatch_crawler", fetch)
    monkeypatch.setattr(manager, "_ingest_crawl_result", ingest_and_signal)

    batch = asyncio.create_task(manager.fetch_sources_batch(db_session, [slow, same_host, fast], max_concurrency=2))
    try:
        await asyncio.wait_for(fast_committed.wait(), timeout=5)
        with Session(db_session.bind) as observer:
            assert observer.scalars(select(RawItem.external_id)).all() == ["fast-example"]
        assert not same_host_started.is_set()
        assert not batch.done()
    finally:
        release_slow.set()
        result = await asyncio.wait_for(batch, timeout=5)

    assert same_host_started.is_set()
    assert result["new_items"] == 3
    assert result["errors"] == []


@pytest.mark.asyncio
async def test_batch_rolls_back_failed_source_and_persists_other_results(db_session, monkeypatch):
    fetch_error = _add_source(db_session, "fetch-error", "feeds.example.com")
    write_error = _add_source(db_session, "write-error", "feeds.example.com")
    good = _add_source(db_session, "good-source", "feeds.example.com")
    db_session.commit()
    monkeypatch.setattr(manager.settings, "enable_free_translation", False)

    async def fetch(source: Source, known_urls: set[str]) -> CrawlResult:
        if source.slug == "fetch-error":
            raise TimeoutError("simulated source timeout")
        return _success(source)

    cluster = manager.cluster_item_into_event

    def cluster_or_fail(db, raw_item, source):
        if source.slug == "write-error":
            raise ValueError("simulated event processing failure after raw insert")
        return cluster(db, raw_item, source)

    monkeypatch.setattr(manager, "_dispatch_crawler", fetch)
    monkeypatch.setattr(manager, "cluster_item_into_event", cluster_or_fail)
    result = await manager.fetch_sources_batch(db_session, [fetch_error, write_error, good])

    assert result["sources_processed"] == 3
    assert result["new_items"] == 1
    assert {error["slug"] for error in result["errors"]} == {"fetch-error", "write-error"}
    assert db_session.scalars(select(RawItem.external_id)).all() == ["good-source"]
    assert db_session.scalar(select(FetchRun.status).where(FetchRun.source_id == fetch_error.id)) == "error"
    assert fetch_error.consecutive_failures == 1
    assert write_error.last_success_at is None
    assert write_error.etag == '"previous"'
    assert good.etag == '"current"'
