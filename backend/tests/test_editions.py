from datetime import datetime, timedelta, timezone
from uuid import uuid4

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import scheduler
from app.models import DailyEdition, Digest, Event, EventItem, RawItem, Source
from app.pipeline.editions import ensure_daily_edition

CUTOFF = datetime(2026, 12, 14, tzinfo=timezone.utc)


def report(db, when, title="OpenAI 发布 Nova 模型", *, event=None, excerpt=None):
    source = db.scalar(select(Source).where(Source.credibility_tier == "official").limit(1))
    if event is None:
        event = Event(
            slug=str(uuid4()), title=title, last_activity_at=when, first_seen_at=when,
            importance_score=80, credibility_status="official_confirmed", category="model_release",
            summary="官方介绍了新一代多模态大模型的能力和性能数据，附有开发者测试示例。",
        )
        db.add(event)
    item = RawItem(
        source=source, content_hash=str(uuid4()), canonical_url=f"https://example.org/{uuid4()}",
        title=title, published_at=when, excerpt=excerpt or event.summary,
    )
    event.last_activity_at = when
    event.item_links.append(EventItem(raw_item=item, role="official"))
    db.commit()
    return event


def test_daily_cutoff_missing_window_and_snapshot(db_session):
    db = db_session
    assert ensure_daily_edition(db, CUTOFF) is None
    previous = report(db, CUTOFF - timedelta(days=1))
    following = report(db, CUTOFF, "Google 发布 Orion 多模态模型")
    assert ensure_daily_edition(db, CUTOFF - timedelta(seconds=1)) is None
    edition = ensure_daily_edition(db, CUTOFF + timedelta(hours=23))
    assert edition.edition_date == CUTOFF.date()
    assert edition.event_ids == [previous.id]
    assert f"(/events/{previous.id})" in edition.markdown and "Orion" not in edition.markdown
    assert "2026-12-13 08:00 至 2026-12-14 08:00" in edition.markdown
    report(db, CUTOFF - timedelta(hours=3), "其他模型发布")
    assert ensure_daily_edition(db, CUTOFF).event_ids == [previous.id]
    assert ensure_daily_edition(db, CUTOFF + timedelta(days=1)).event_ids == [following.id]
    assert db.scalar(select(func.count()).select_from(Digest)) == 0


def test_daily_suppresses_reprints_but_keeps_real_updates(db_session):
    db = db_session
    event = report(db, CUTOFF - timedelta(hours=1))
    assert ensure_daily_edition(db, CUTOFF).event_ids == [event.id]
    report(db, CUTOFF + timedelta(hours=4), event=event)
    second = ensure_daily_edition(db, CUTOFF + timedelta(days=1))
    assert second.event_ids == [] and "暂无" in second.markdown
    report(db, CUTOFF + timedelta(hours=30), "OpenAI 正式开放 Nova API", event=event,
           excerpt="企业和个人开发者现在均可通过官方平台调用新接口，官方还公布了完整的计费标准。")
    third = ensure_daily_edition(db, CUTOFF + timedelta(days=2))
    assert third.event_ids == [event.id]
    assert "新进展" in third.markdown and "正式开放 Nova API" in third.markdown


def test_issue_keeps_report_text_and_original_link_together(db_session):
    db = db_session
    event = report(db, CUTOFF - timedelta(hours=1), excerpt="第一批开发者可以在控制台提交申请，目前仅支持测试账号使用。")
    event.item_links[0].raw_item.canonical_url = "https://example.org/test(a)?v=1&source=demo"
    report(db, CUTOFF + timedelta(hours=2), "OpenAI 正式开放 Nova API", event=event, excerpt="现已全量开放。")
    event.summary = "这是发布后的更新，不应覆盖快照。"
    db.commit()
    issue = ensure_daily_edition(db, CUTOFF)
    assert issue.event_ids == [event.id]
    assert "test%28a%29?v=1&source=demo" in issue.markdown
    assert "目前仅支持测试账号使用。" in issue.markdown
    assert "全量开放" not in issue.markdown and "发布后的更新" not in issue.markdown
    assert event.item_links[1].raw_item.canonical_url not in issue.markdown


def test_daily_concurrent_publisher_returns_winning_snapshot(db_session, monkeypatch):
    db = db_session
    report(db, CUTOFF - timedelta(hours=1))
    commit = db.commit

    def other_worker_finishes_first():
        with Session(db.get_bind()) as other:
            ensure_daily_edition(other, CUTOFF)
        commit()

    monkeypatch.setattr(db, "commit", other_worker_finishes_first)
    edition = ensure_daily_edition(db, CUTOFF + timedelta(minutes=1))
    assert edition.created_at.replace(tzinfo=timezone.utc) == CUTOFF
    assert db.scalar(select(func.count()).select_from(DailyEdition)) == 1


def test_daily_scheduler_runs_on_startup_and_at_cutoff(monkeypatch):
    jobs = AsyncIOScheduler(timezone="UTC")
    startup = CUTOFF - timedelta(minutes=5)
    monkeypatch.setattr(scheduler, "scheduler", jobs)
    monkeypatch.setattr(jobs, "start", lambda: None)
    monkeypatch.setattr(scheduler, "utc_now", lambda: startup)
    scheduler.start_scheduler()
    job = jobs.get_job("publish_daily_edition")
    assert job.next_run_time == startup
    assert job.trigger.get_next_fire_time(None, startup) == CUTOFF
    assert job.trigger.get_next_fire_time(CUTOFF, CUTOFF) == CUTOFF + timedelta(minutes=30)
