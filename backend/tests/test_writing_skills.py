from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import settings
from app.database import utc_now
from app.models import ContentSkill, Event, EventItem, GeneratedPost, RawItem, Source
from app.pipeline import content_studio
from app.pipeline.content_skills import (
    BUILTIN_CONTENT_SKILLS,
    export_skill_to_markdown,
    parse_skill_markdown,
    seed_builtin_content_skills,
)


def test_studio_manual_and_template_drafts_are_private_and_skip_ai(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.platform == "x_post"))
    original_count = skill.usage_count

    def no_ai(*_args):
        pytest.fail("Manual and template-only drafts should not initialize AI")

    monkeypatch.setattr(content_studio, "load_ai_config", no_ai)
    response = client.post("/api/studio/posts", json={"skill_id": skill.id})
    assert response.status_code == 201
    draft = response.json()
    assert draft["metadata_json"]["handwritten"] is True
    assert draft["platform"] == skill.platform and draft["skill_id"] == skill.id
    assert draft["status"] == "draft" and not draft["title"] and not draft["content_md"]
    assert draft["source_event_ids_json"] == [] and skill.usage_count == original_count
    edited = client.patch(f"/api/studio/posts/{draft['id']}", json={"content_md": "手写的 X 短帖"})
    assert edited.status_code == 200 and edited.json()["metadata_json"]["handwritten"]
    assert client.get("/api/studio/posts").json()[0]["content_md"] == "手写的 X 短帖"
    path = f"/api/studio/posts/{draft['id']}"
    assert client.patch(path, json={"title": "暂定标题"}).json()["title"] == "暂定标题"
    cleared = client.patch(path, json={"title": ""})
    assert cleared.status_code == 200 and cleared.json()["title"] == ""
    assert cleared.json()["content_md"] == "手写的 X 短帖"
    assert client.patch(path, json={"title": "字" * 301}).status_code == 422

    payload = {"skill_id": skill.slug, "custom_topic": "这是自带的素材。", "template_only": True}
    result = client.post("/api/studio/generate", json=payload)
    assert result.status_code == 200
    assert not result.json()["metadata_json"]["ai_enhanced"]
    assert db_session.get(GeneratedPost, result.json()["id"]) is not None
    assert skill.usage_count == original_count + 1

    assert client.post("/api/studio/posts", json={"skill_id": "missing"}).status_code == 404
    skill.enabled = False
    db_session.commit()
    assert client.post("/api/studio/posts", json={"skill_id": skill.id}).status_code == 400
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    assert client.post("/api/studio/posts", json={"skill_id": skill.id}).status_code == 401
    assert len(db_session.scalars(select(GeneratedPost)).all()) == 2


def test_studio_polish_uses_saved_revision_and_preserves_original(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "wechat-deep-article"))
    original = GeneratedPost(
        skill_id=skill.id, platform=skill.platform, title="保留原题", content_md="已经保存的原稿",
        status="ready", source_event_ids_json=["source-id"],
        metadata_json={"source_titles": ["原始来源"], "source_urls": ["https://example.org/source"]},
    )
    db_session.add(original)
    db_session.commit()
    path = f"/api/studio/posts/{original.id}/polish"
    payload = {"skill_id": skill.id, "updated_at": original.updated_at.isoformat(), "selected_facts": ["已选段落"]}
    calls = []
    config = SimpleNamespace(is_ready=False, provider_preset="test", model="mock", daily_request_limit=2)
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)

    async def reply(_cfg, messages, **kwargs):
        calls.append(messages[1]["content"])
        return json.dumps({"title": "改动的标题", "content_md": "润色正文" if len(calls) == 1 else ""})

    monkeypatch.setattr(content_studio, "chat_completion", reply)
    assert client.post(path, json=payload).status_code == 400
    config.is_ready = True
    assert client.post(path, json={**payload, "updated_at": "2020-01-01T00:00:00Z"}).status_code == 409
    assert client.post(path, json={**payload, "skill_id": "x-single-post"}).status_code == 400
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    assert client.post(path, json=payload).status_code == 401
    monkeypatch.setattr(settings, "aihot_public_mode", False)
    assert not calls
    response = client.post(path, json=payload)
    assert response.status_code == 201
    result = response.json()
    assert result["id"] != original.id and result["status"] == "draft"
    assert result["title"] == "保留原题" and result["content_md"] == "润色正文"
    assert result["source_event_ids_json"] == original.source_event_ids_json
    assert result["metadata_json"]["source_urls"] == original.metadata_json["source_urls"]
    assert result["metadata_json"]["source_titles"] == ["原始来源"]
    assert "已经保存的原稿" in calls[0] and "已选段落" in calls[0]
    assert client.post(path, json=payload).status_code == 400  # Empty output
    assert client.post(path, json=payload).status_code == 400  # Daily budget exhausted
    assert len(calls) == 2 and len(db_session.scalars(select(GeneratedPost)).all()) == 2
    db_session.refresh(original)
    assert original.content_md == "已经保存的原稿" and original.status == "ready"


def test_catalog_upgrade_and_public_projection(client, db_session, monkeypatch):
    # Existing edits survive a catalog upgrade. Only availability and IDs are shared.
    old = ContentSkill(slug="wechat-release", platform="wechat", name="个人版本",
                       system_prompt="私人规则", is_builtin=True)
    private = ContentSkill(slug="private-news", platform="wechat", name="个人模板")
    disabled = ContentSkill(slug="video-news", platform="short_video", name="暂时停用",
                            is_builtin=True, enabled=False)
    db_session.add_all([old, private, disabled])
    db_session.commit()
    assert seed_builtin_content_skills(db_session) == len(BUILTIN_CONTENT_SKILLS) - 2
    assert seed_builtin_content_skills(db_session) == 0
    db_session.refresh(old)
    assert old.name == "个人版本" and old.system_prompt == "私人规则"
    admin = client.get("/api/studio/skills").json()
    assert next(s for s in admin if s["id"] == old.id)["example_output"]
    db_session.refresh(old)
    assert not old.example_output
    old.example_output = "自用示例"
    db_session.commit()
    assert next(s for s in client.get("/api/studio/skills").json() if s["id"] == old.id)["example_output"] == "自用示例"
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    public = client.get("/api/studio/public-skills").json()
    assert not any(s["example_output"] == "自用示例" for s in public)
    assert len(public) == len(BUILTIN_CONTENT_SKILLS) - 1
    assert not any(row["slug"] in {"private-news", "video-news"} for row in public)
    official = next(row for row in public if row["id"] == old.id)
    assert official["name"] == "产品更新解读"
    assert "私人规则" not in official["system_prompt"]
    for skill in (private, disabled):
        assert client.post("/api/studio/preview", json={
            "skill_id": skill.id, "custom_topic": "测试选题",
        }).status_code == 404


def test_every_skill_has_a_grounded_public_draft(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: pytest.fail("public preview used shared AI"))
    seed_builtin_content_skills(db_session)
    event = Event(
        title="开放导出功能", slug="export-update", summary="本次更新可导出离线文件。",
        primary_url="https://example.org/release",
        ai_analysis_json={
            "verified_facts": ["新增离线处理。"], "core_change": "支持文档导出。",
            "developer_impact": "现在可批量处理。", "omissions": ["兼容性尚未确认。"],
            "watch_next": "等待兼容性测试。",
        },
        deep_brief_json={
            "hard_signals": ["文件上限 40MB"], "repo_intel": {"repo": "demo/repo", "stars": 12},
            "opinion_synthesis": [{"author": "Q", "platform": "社区", "quote_zh": "我关心大文件的处理。"}],
        },
    )
    db_session.add(event)
    db_session.flush()
    source_id = db_session.scalar(select(Source.id))
    now = utc_now()
    for i, (title, hours) in enumerate([("第二次报道", -2), ("首次报道", -5), ("未来报道", 1)]):
        raw = RawItem(title=title, source_id=source_id, published_at=now + timedelta(hours=hours),
                      canonical_url=f"https://example.org/news/{i}", content_hash=f"report-{i}")
        db_session.add(EventItem(event=event, raw_item=raw))
    db_session.commit()
    catalog = client.get("/api/studio/public-skills").json()
    assert len({s["slug"] for s in catalog}) == len(catalog) >= 28
    assert len({s["example_output"] for s in catalog}) == len(catalog)
    for entry in catalog:
        sample = entry["example_output"].strip()
        assert sample
        if entry["platform"] == "x_thread":
            assert len(sample.split("\n---\n")) >= 2
        if entry["platform"] == "x_post":
            assert len(sample) <= entry["rules_json"]["max_length"]
    drafts = {}
    refs = set()
    for skill in catalog:
        slug = skill["slug"]
        assert skill["enabled"] and skill["is_builtin"] and skill["system_prompt"].strip()
        response = client.post("/api/studio/preview", json={"skill_id": slug, "event_ids": [event.id]})
        assert response.status_code == 200, (slug, response.text)
        draft = response.json()
        assert draft["skill_id"] == skill["id"] and draft["platform"] == skill["platform"]
        assert draft["content_md"].strip() and not draft["metadata_json"]["ai_enhanced"]
        drafts[slug] = draft["content_md"]
        rules = skill["rules_json"]
        if "outline" in rules:
            assert " → ".join(heading for _, heading in rules["outline"]) == skill["output_structure"]
            assert rules["reference_url"].startswith("https://github.com/") and rules["reference_url"].endswith("SKILL.md")
            refs.add(rules["reference_url"])
        notes = client.post("/api/studio/preview", json={
            "skill_id": skill["id"], "custom_topic": "自带主题\n手动提供的真实材料。", "extra_instruction": "这不是正文",
        }).json()["content_md"]
        assert "手动提供的真实材料" in notes and "这不是正文" not in notes, slug
    assert len(refs) >= 9
    assert drafts["wechat-compare"] != drafts["wechat-release"] != drafts["wechat-explainer"]
    assert drafts["toutiao-timeline"].index("首次报道") < drafts["toutiao-timeline"].index("第二次报道")
    assert "未来报道" not in drafts["toutiao-timeline"]
    assert drafts["x-data"].startswith("文件上限 40MB")
    assert "demo/repo" in drafts["x-launch"] and "demo/repo" not in drafts["x-data"]
    assert "社区 @Q" in drafts["x-thread-debate"] and "\n---\n" in drafts["x-thread-debate"]
    assert "## " not in drafts["video-story"] and "• " in drafts["xhs-checklist"]
    assert not db_session.scalars(select(GeneratedPost)).all()


def test_markdown_roundtrip_preserves_short_posts_and_section_headings():
    skill = ContentSkill(
        slug="my-own", name="我的技能: #1", description="一句话: 观点", platform="x_post",
        system_prompt="先说结论\n## 证据\n保留原始数字", output_structure="第一句\n## 我的判断\n结尾",
        tone="直接", target_audience="开发者", example_output="一段示例",
        rules_json={"max_length": 115, "hashtags": ["#AI", "#模型"], "banned_words": ["震惊"],
                    "include_sources": False, "include_repo_metrics": False, "include_opinions": False, "language": "en"},
    )
    parsed = parse_skill_markdown(export_skill_to_markdown(skill))
    for key in ("name", "description", "platform", "system_prompt", "output_structure", "example_output", "rules_json"):
        assert parsed[key] == getattr(skill, key)


@pytest.mark.asyncio
async def test_selected_instructions_reach_model(db_session, monkeypatch):
    captured = []
    skill = ContentSkill(
        slug="my-column", name="我的专栏", system_prompt="用提问开场", platform="wechat", tone="简明",
        target_audience="测试读者", output_structure="问题、证据、结论", example_output="这意味着什么？",
        rules_json={"include_sources": False, "include_opinions": False, "max_length": 450,
                    "banned_words": ["禁用样例"], "hashtags": ["#测试"]},
    )
    db_session.add(skill)
    db_session.commit()

    async def reply(config, messages, **kwargs):
        captured.extend(messages)
        return json.dumps({"title": "结论", "content_md": "模拟正文。"}, ensure_ascii=False)

    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock")
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    monkeypatch.setattr(content_studio, "assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr(content_studio, "record_ai_usage", lambda db, succeeded: None)
    monkeypatch.setattr(content_studio, "chat_completion", reply)
    result = await content_studio.generate_post_with_skill(
        db_session, skill=skill, event_ids=[], custom_topic="已核对的材料",
        selected_quotes=[{"author": "未选中的发言人", "quote_zh": "第三方评论"}],
    )
    assert result.content_md == "模拟正文。"
    system = captured[0]["content"]
    for term in ("用提问开场", "测试读者", "问题、证据、结论", "这意味着什么？", "禁用样例", "#测试", "450", "不在正文添加链接"):
        assert term in system
    assert "已核对的材料" in captured[1]["content"] and "未选中的发言人" not in captured[1]["content"]
