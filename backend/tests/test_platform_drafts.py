from sqlalchemy import select

from app.config import settings
from app.models import ContentSkill, Event, GeneratedPost
from app.pipeline.content_skills import parse_skill_markdown, seed_builtin_content_skills
from app.pipeline.content_studio import _x_single


def test_platform_drafts_do_not_leak_editor_notes_or_call_shared_ai(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr("app.pipeline.content_studio.load_ai_config", lambda db: 1 / 0)
    seed_builtin_content_skills(db_session)
    event = Event(
        slug="test-model", title="模型开放下载", primary_url="https://example.org/model?v=2",
        summary="模型现已开放下载。个人用户可以离线使用。",
        deep_brief_json={"detailed_paragraphs_zh": ["模型现已开放下载。", "个人用户可以离线使用。"]},
    )
    db_session.add(event)
    db_session.commit()
    result = {}
    for platform, slug in [
        ("wechat", "wechat-deep-article"), ("toutiao", "toutiao-article"),
        ("x_post", "x-single-post"), ("x_thread", "x-hot-thread"),
    ]:
        res = client.post("/api/studio/preview", json={
            "skill_id": slug, "event_ids": [event.id], "extra_instruction": "这段话不能放进正文",
        })
        assert res.status_code == 200
        post = res.json()
        assert post["platform"] == platform
        meta = post["metadata_json"]
        assert meta["source_urls"] == [event.primary_url] and meta["hooks"] and meta["summary"]
        text = post["content_md"]
        assert event.primary_url in text and "这段话" not in text and not text.startswith("# ")
        assert text.count("模型现已开放下载。") == 1
        result[platform] = text

    assert len(set(result.values())) == 4
    assert "## 参考来源" in result["wechat"]
    assert "来源 · " in result["toutiao"]
    assert "\n---\n" in result["x_thread"] and "1/" not in result["x_thread"]
    assert "\n---\n" not in result["x_post"]
    assert not db_session.scalars(select(GeneratedPost)).all()


def test_single_post_reserves_link_and_cjk_space():
    source = "https://example.org/" + "a" * 200
    body, url = _x_single("中" * 180, source).splitlines()
    assert url == source and len(body) * 2 + 24 <= 280
    assert _x_single("一句完整的话。" + "很长" * 100, source) == "一句完整的话。\n" + source
    assert _x_single("a" * 280, "") == "a" * 280
    assert _x_single("内容 " + source, source).count(source) == 1


def test_platform_templates_seed_without_overwriting_and_support_import(client, db_session):
    old = ContentSkill(slug="wechat-deep-article", name="我的个人风格", platform="wechat", is_builtin=True)
    db_session.add(old)
    db_session.commit()
    seed_builtin_content_skills(db_session)
    assert seed_builtin_content_skills(db_session) == 0
    db_session.refresh(old)
    assert old.name == "我的个人风格"
    for platform in ("x_post", "toutiao"):
        spec = db_session.scalar(select(ContentSkill).where(ContentSkill.platform == platform))
        md = client.get(f"/api/studio/skills/{spec.id}/export-md").json()["markdown"]
        assert parse_skill_markdown(md)["platform"] == platform
        post = client.post("/api/studio/preview", json={
            "skill_id": spec.id, "custom_topic": "我的自定义文章\n这里是用户带来的真实素材。",
        }).json()
        assert "真实素材" in post["content_md"]
