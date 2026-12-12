from sqlalchemy import select

from app.config import settings
from app.database import utc_now
from app.models import ContentSkill, Digest, Event, GeneratedPost, GleanArchive
from app.pipeline.content_skills import seed_builtin_content_skills


def test_public_studio_uses_only_original_enabled_templates(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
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
    monkeypatch.setattr(settings, "aihot_public_mode", True)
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


def test_guest_reads_exclude_private_state_and_never_trigger_enrichment(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    ev = Event(slug="demo", title="Public headline", bookmarked=True, is_read=True, entities_json=["Demo"])
    db_session.add(ev)
    db_session.flush()
    db_session.add(GleanArchive(target_type="event", target_key=ev.id, title="private-doc", request_id="test"))
    db_session.commit()

    detail = client.get(f"/api/events/{ev.id}").json()
    assert detail["glean_archive"] is None
    overview = client.get("/api/events/overview").json()
    assert overview["stats"]["bookmarked_events"] == 0
    results = client.get("/api/events?unread_only=true&bookmarked_only=true").json()
    entity = client.get("/api/events/entities/Demo").json()
    for card in (detail, results[0], entity["events"][0]):
        assert card["id"] == ev.id
        assert not card["bookmarked"] and not card["is_read"]
    for action in ("public-analysis", "public-enrich"):
        assert client.post(f"/api/events/{ev.id}/{action}").status_code == 404
    db_session.refresh(ev)
    assert ev.bookmarked and ev.is_read
    assert ev.ai_analysis_json is None and ev.deep_brief_json is None
