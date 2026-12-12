from sqlalchemy import select

from app.database import utc_now
from app.models import ContentSkill, Digest, Event, GeneratedPost, GleanArchive, Source
from app.pipeline.content_skills import seed_builtin_content_skills


def test_public_studio_uses_only_original_enabled_templates(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    edited, disabled = db_session.scalars(select(ContentSkill).limit(2)).all()
    edited.name = edited.system_prompt = "private-edits"
    edited.rules_json = {"hashtags": ["private-edits"]}
    edited.usage_count = 12
    disabled.enabled = False
    private = ContentSkill(slug="private", name="private-edits")
    saved = GeneratedPost(title="private-draft", content_md="private-content")
    event = Event(slug="demo", title="Public headline", summary="Summary")
    db_session.add_all([private, saved, event])
    db_session.commit()

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Preview must not load AI credentials")

    monkeypatch.setattr("app.pipeline.content_studio.load_ai_config", fail_if_called)
    skills = client.get("/api/studio/public-skills")
    assert skills.status_code == 200
    assert "private-edits" not in skills.text
    published = {s["slug"]: s for s in skills.json()}
    assert disabled.slug not in published and private.slug not in published
    assert published[edited.slug]["usage_count"] == 0

    for key in (edited.id, edited.slug):
        res = client.post("/api/studio/preview", json={"skill_id": key, "event_ids": [event.id]})
        assert res.status_code == 200
        assert "private-" not in res.text
        assert res.json()["skill_name"] == published[edited.slug]["name"]
        assert res.json()["metadata_json"]["ai_enhanced"] is False
        assert event.title in res.json()["content_md"]

    for key in (private.id, private.slug, disabled.id, disabled.slug):
        res = client.post("/api/studio/preview", json={"skill_id": key, "custom_topic": "Test"})
        assert res.status_code == 404
    res = client.post("/api/studio/preview", json={"skill_id": edited.id, "event_ids": [saved.id]})
    assert res.status_code == 400
    assert not db_session.new and not db_session.dirty
    db_session.expire_all()
    assert edited.usage_count == 12
    assert db_session.scalars(select(GeneratedPost)).all() == [saved]
    assert saved.content_md == "private-content"


def test_digest_preview_does_not_use_ai_or_saved_digest(client, db_session, monkeypatch):
    today = utc_now().date().isoformat()
    saved = Digest(digest_date=today, title="private-digest", markdown_content="private-content")
    archive = GleanArchive(target_type="digest", target_key=today, title="private-doc", request_id="req",
                           document_id="private-doc")
    db_session.add_all([saved, archive, Event(slug="demo", title="Public headline")])
    db_session.commit()

    async def fail_if_called(*args, **kwargs):
        raise AssertionError("Preview must not call AI")

    monkeypatch.setattr("app.routers.digest.generate_ai_digest_overview", fail_if_called)
    res = client.post("/api/digests/preview", json={"period_type": "4h", "window_hours": 4, "use_ai": True})
    assert res.status_code == 200
    assert "private-" not in res.text
    preview = res.json()
    assert preview["id"] != saved.id
    assert preview["glean_archive"] is None and preview["ai_enhanced"] is False
    assert preview["window_hours"] == 4 and preview["period_type"] == "4h"
    assert "Public headline" in preview["markdown_content"]
    assert not db_session.new and not db_session.dirty
    db_session.expire_all()
    assert db_session.scalars(select(Digest)).all() == [saved]
    assert saved.markdown_content == "private-content"


def test_public_source_status_uses_seed_metadata(client, db_session):
    source = db_session.scalar(select(Source).limit(1))
    source.url = "https://example.org/private-endpoint"
    source.config_json = {"token": "private-token"}
    source.last_error = "private-message"
    db_session.commit()
    res = client.get("/api/sources/public")
    assert res.status_code == 200
    assert "private-" not in res.text
    assert any(row["id"] == source.id for row in res.json())


def test_public_event_rules_and_enrichment_cache(client, db_session, monkeypatch):
    from app.ai.provider import AiProviderConfig
    from app.routers import events

    ev = Event(slug="demo", title="Public headline", summary="Public details")
    db_session.add(ev)
    db_session.commit()
    cfg = AiProviderConfig(True, "custom", "https://example.org", "paid", "private-key")
    monkeypatch.setattr(events, "load_ai_config", lambda db: cfg)
    calls = []

    async def analyze(*args, **kwargs):
        calls.append("paid")

    async def enrich(db, event, *, fetch_remote):
        calls.append(fetch_remote)
        event.deep_brief_json = {"mode": "deep_rule_v2"}
        return event.deep_brief_json

    monkeypatch.setattr(events, "analyze_event_with_ai", analyze)
    monkeypatch.setattr(events, "enrich_event_deep_brief", enrich)
    for action in ("public-analysis", "public-enrich", "public-enrich"):
        res = client.post(f"/api/events/{ev.id}/{action}")
        assert res.status_code == 200
        assert "glean_archive" not in res.json()
        assert res.json()["ai_analysis_json"] is None
    assert calls == [False, True]
