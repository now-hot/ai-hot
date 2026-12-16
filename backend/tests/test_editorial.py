from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.models import Event, EventItem, RawItem, Source
from app.pipeline.editorial import classify_progress, select_highlights, selection_reason


START = datetime(2026, 12, 10, tzinfo=timezone.utc)
END = START + timedelta(days=1)
SUMMARY = "新模型支持图文输入和分段推理，在开发者控制台提供了参数、调用方法与公开评测数据。"


def test_highlight_selection_benchmark(db_session):
    db = db_session
    first, second = db.scalars(select(Source).filter_by(credibility_tier="official").limit(2)).all()

    def add(title, score, *, source=first, published=START, excerpt=SUMMARY, kind="news", entity="OpenAI"):
        event = Event(
            slug=str(uuid4()), title=title, importance_score=score, credibility_status="official_confirmed",
            content_kind=kind, last_activity_at=published, category="model_release", entities_json=[entity],
        )
        item = RawItem(
            title=title, source=source, content_kind=kind, published_at=published, excerpt=excerpt,
            content_hash=str(uuid4()), canonical_url=f"https://example.com/news/{uuid4()}",
        )
        event.item_links.append(EventItem(raw_item=item, role="official"))
        db.add(event)
        return event

    # Fixed positives, including a lower-ranked second source and the start boundary.
    a = add("Nova 1.0 正式发布", 80)
    b = add("Nova 2.0 正式发布", 78)
    c = add("Nova 3.0 正式发布", 76)
    d = add("Orion 多语言模型发布", 72, source=second, entity="Google")
    add("Nova 1.0 正式发布！", 75, source=second)
    add("赠送优惠券！", 98)
    add("仅有标题", 98, excerpt="仅有标题")
    add("低价值报道", 12)
    add("社区讨论", 99, kind="discourse")
    add("历史报道", 99, published=START - timedelta(seconds=1))
    add("下一期", 99, published=END)
    db.commit()
    assert select_highlights(db, START, END) == [a, b, d, c]
    assert select_highlights(db, START, END, limit=3) == [a, b, d]
    assert select_highlights(db, START, END, entity="Google") == [d]
    assert select_highlights(db, START, END, entity="Goog") == []
    assert select_highlights(db, START, END, q="nova", category="model_release") == [a, b, c]
    assert select_highlights(db, START, END, q="%") == []
    assert selection_reason(a) == "官方一手发布"
    a.last_activity_at = END + timedelta(hours=1)
    d.entities_json = ["谷歌"]
    db.commit()
    assert select_highlights(db, START, END, entity="谷歌") == [d]
    assert a not in select_highlights(db, START, END)
    assert a in select_highlights(db, START, END, historical=True)


def test_progress_benchmark_with_reprints_and_uncertainty(db_session):
    official = db_session.scalar(select(Source).filter_by(credibility_tier="official"))
    media, other = db_session.scalars(select(Source).filter_by(credibility_tier="media").limit(2)).all()
    cases = [
        ("Nova 发布模型", official, "first"),
        ("Nova 或将开放 API", official, "coverage"),
        ("Nova 正式开放 API", official, "update"),
        ("开发者已可使用 Nova API", media, "coverage"),
        ("Nova 再次宣布开放 API", official, "coverage"),
        ("Nova 全线降价", media, "coverage"),
        ("Nova 全线降价", other, "coverage"),
        ("Nova 下调开发者价格", other, "update"),
        ("Nova 已修复连接异常", official, "update"),
        ("Nova will resume service", official, "coverage"),
        ("Nova service restored", official, "update"),
    ]
    items = [
        RawItem(id=str(i), title=title, source=source, source_id=source.id,
                content_kind="news", published_at=START + timedelta(hours=i))
        for i, (title, source, _) in enumerate(cases)
    ]
    items.append(RawItem(id="discussion", content_kind="discourse", title="社区讨论"))
    labels = classify_progress(reversed(items))
    assert {key: value.kind for key, value in labels.items()} == {
        str(i): label for i, (_, _, label) in enumerate(cases)
    }
    assert "开放 API" in labels["2"].reason and "不同信源" in labels["7"].reason
