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


def test_ai_only_action_never_persists_a_template_if_unavailable(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: SimpleNamespace(is_ready=False))
    data = {"skill_id": "wechat-deep-article", "custom_topic": "给设计师写一个选工具的指南", "require_ai": True}
    response = client.post("/api/studio/generate", json=data)
    assert response.status_code == 400 and "平台 AI" in response.json()["detail"]
    assert client.post("/api/studio/generate", json={**data, "template_only": True}).status_code == 400
    assert client.post("/api/studio/preview", json=data).status_code == 400
    assert not db_session.scalars(select(GeneratedPost)).all()


def test_ai_picks_one_eligible_story_and_retains_only_its_provenance(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    news = [
        Event(slug="only-title", title="只有标题"),
        Event(slug="report-1", title="项目甲上线", summary="项目甲推出移动应用，目前仅开放给受邀用户。", primary_url="https://example.org/a"),
        Event(slug="report-2", title="项目乙试用", summary="项目乙面向所有学校开放七天试用。", primary_url="https://example.org/b", credibility_status="unverified"),
    ]
    db_session.add_all(news)
    db_session.commit()
    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock", daily_request_limit=10)
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    calls = []
    result = {"source_index": 2, "title": "项目乙试用", "content_md": "据报道，项目乙向学校开放七天试用，尚待核实。"}

    async def reply(_cfg, messages, **kwargs):
        assert kwargs["json_mode"] is True
        calls.append(messages)
        return json.dumps(result)

    monkeypatch.setattr(content_studio, "chat_completion", reply)
    payload = {"event_ids": [e.id for e in news], "skill_id": "x-single-post", "auto_select": True, "require_ai": True}
    for extra in ({"custom_topic": "指定材料"}, {"template_only": True}, {"my_reflection": "个人观点"}):
        assert client.post("/api/studio/generate", json={**payload, **extra}).status_code == 400
    assert not calls
    response = client.post("/api/studio/generate", json=payload)
    assert response.status_code == 200, response.text
    draft = response.json()
    assert len(calls) == 1
    assert "source_index" in calls[0][0]["content"]
    user_data = json.loads(calls[0][1]["content"])
    assert [m["source_index"] for m in user_data["事件"]] == [1, 2]
    assert user_data["来源"] == [] and "只有标题" not in calls[0][1]["content"]
    assert draft["source_event_ids_json"] == [news[2].id]
    assert draft["content_md"].endswith(news[2].primary_url)
    meta = draft["metadata_json"]
    assert meta["ai_enhanced"] and meta["auto_selected"]
    assert meta["source_titles"] == [news[2].title] and meta["source_urls"] == [news[2].primary_url]
    assert meta["unverified_event_ids"] == [news[2].id]
    for invalid in (0, True, "1", None, 3):
        result["source_index"] = invalid
        assert client.post("/api/studio/generate", json=payload).status_code == 400
    result.update(source_index=1, content_md="混入其他报道。https://example.org/b")
    assert client.post("/api/studio/generate", json=payload).status_code == 400
    assert len(db_session.scalars(select(GeneratedPost)).all()) == 1


def test_revision_updates_publication_fields_without_overwriting_original(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "wechat-deep-article"))
    original = GeneratedPost(skill_id=skill.id, platform=skill.platform, title="原题", content_md="手稿中包含七天试用的条件。",
                             extra_instruction="其他选题的私密笔记", metadata_json={"source_urls": ["https://example.org/plan"]})
    db_session.add(original)
    db_session.commit()
    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock", daily_request_limit=10)
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)

    async def reply(_cfg, messages, **kwargs):
        assert "其他选题" not in messages[1]["content"]
        assert json.loads(messages[1]["content"])["写作要求"] == "标题直接说试用天数"
        return json.dumps({"title": "试用期为七天", "content_md": "试用为期七天。", "summary": "可试用七天。", "hooks": ["试用能持续多久？"]})

    monkeypatch.setattr(content_studio, "chat_completion", reply)
    response = client.post(f"/api/studio/posts/{original.id}/polish", json={
        "skill_id": skill.id, "updated_at": original.updated_at.isoformat(), "extra_instruction": "标题直接说试用天数",
    })
    assert response.status_code == 201
    updated = response.json()
    assert updated["title"] == "试用期为七天" and updated["id"] != original.id
    assert updated["metadata_json"]["parent_post_id"] == original.id
    assert updated["metadata_json"]["summary"] == "可试用七天。"
    assert updated["metadata_json"]["hooks"] == ["试用能持续多久？"]
    edited = client.patch("/api/studio/posts/" + updated["id"], json={"content_md": "试用已结束。"}).json()
    assert not edited["metadata_json"].get("summary")
    db_session.refresh(original)
    assert original.title == "原题" and original.content_md == "手稿中包含七天试用的条件。"


def test_voice_and_cross_platform_rewrite_use_only_the_selected_draft(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock", daily_request_limit=10)
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    calls = []

    async def reply(_cfg, messages, **kwargs):
        calls.append((messages[0]["content"], json.loads(messages[1]["content"])))
        return json.dumps({"title": "一个新标题" if len(calls) > 1 else "原题",
                           "content_md": "受邀教师可以申请。学生暂未开放。"})

    monkeypatch.setattr(content_studio, "chat_completion", reply)
    preference = "用短句，先讲条件。"
    data = {"skill_id": "wechat-deep-article", "custom_topic": "受邀教师可以申请，学生暂未开放。",
            "writing_style": preference, "require_ai": True, "material_urls": ["https://example.org/notice"]}
    assert client.post("/api/studio/generate", json={**data, "writing_style": "长" * 601}).status_code == 422
    first = client.post("/api/studio/generate", json=data)
    assert first.status_code == 200
    original = first.json()
    assert calls[0][1]["写作偏好"] == preference and preference not in str(original)
    path = "/api/studio/posts/" + original["id"] + "/polish"
    params = {"skill_id": "x-single-post", "updated_at": original["updated_at"], "writing_style": preference}
    assert client.post(path, json=params).status_code == 400
    assert len(calls) == 1
    changed = client.post(path, json={**params, "adapt_platform": True})
    assert changed.status_code == 201
    result = changed.json()
    assert result["platform"] == "x_post" and result["title"] == "一个新标题"
    assert result["content_md"].count("https://example.org/notice") == 1
    assert result["metadata_json"]["parent_post_id"] == original["id"]
    assert calls[-1][1]["写作偏好"] == preference and preference not in str(result)
    assert "目标平台" in calls[-1][0] and calls[-1][1]["已保存的原稿"]["正文"] == original["content_md"]
    branch = client.post(path, json={"skill_id": "short-video-script",
                                     "updated_at": original["updated_at"], "adapt_platform": True})
    assert branch.status_code == 201
    assert "写作偏好" not in calls[-1][1]
    assert branch.json()["metadata_json"]["parent_post_id"] == original["id"]
    assert "https://" not in branch.json()["content_md"]
    assert branch.json()["metadata_json"]["source_urls"] == data["material_urls"]
    assert db_session.get(GeneratedPost, original["id"]).title == "原题"


def test_default_editor_respects_custom_prompts_and_private_edits(client, db_session):
    seed_builtin_content_skills(db_session)
    item = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "wechat-deep-article"))
    assert content_studio.default_editor(item)
    item.system_prompt = "只供个人使用的自定义规则"
    db_session.commit()
    assert not content_studio.default_editor(item)
    assert item.system_prompt in content_studio._model_instructions(item, False)
    catalog = client.get("/api/studio/public-skills").json()
    public = next(s for s in catalog if s["id"] == item.id)
    assert item.system_prompt not in str(public)
    assert "读者" in public["editorial_guide"]
    assert "口播" in next(s for s in catalog if s["slug"] == "short-video-script")["editorial_guide"]


def test_polish_selection_preserves_surrounding_text_and_limits_shared_context(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "x-hot-thread"))
    selected = "重复出现的句子。"
    before = "私密开头\n" + "甲" * 170 + "\r\n\r\n" + selected + "\n\n---\n\n  🎙️ "
    after = "  \r\n\n---\n\n" + "乙" * 170 + "私密结尾"
    original = GeneratedPost(
        skill_id=skill.id, platform=skill.platform, title="测试标题", content_md=before + selected + after,
        source_event_ids_json=["story"], status="published", extra_instruction="前次私人要求",
        metadata_json={"summary": "临时摘要", "source_titles": ["来源标题"], "unverified_event_ids": ["story"],
                       "source_urls": ["https://example.org/source"], "hashtags": ["#测试"]},
    )
    db_session.add(original)
    db_session.commit()
    calls = []
    cfg = SimpleNamespace(is_ready=True, provider_preset="test", model="mock", daily_request_limit=1)
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: cfg)

    async def reply(_cfg, messages, **kwargs):
        assert kwargs["json_mode"] and "replacement" in messages[0]["content"]
        calls.append(json.loads(messages[1]["content"]))
        return '{"replacement":"只换第二处。"}'

    monkeypatch.setattr(content_studio, "chat_completion", reply)
    path = f"/api/studio/posts/{original.id}/polish"
    data = {"skill_id": skill.id, "updated_at": original.updated_at.isoformat(),
            "selection": {"start": len(before), "text": selected}, "extra_instruction": "缩短",
            "writing_style": "用短句。"}
    assert client.post(path, json={**data, "updated_at": "2024-01-01T00:00:00Z"}).status_code == 409
    assert client.post(path, json={**data, "skill_id": "x-single-post", "adapt_platform": True}).status_code == 400
    for wrong in ({"start": len(before) + 1, "text": selected}, {"start": len(before), "text": "已变更"}):
        assert client.post(path, json={**data, "selection": wrong}).status_code == 409
    for invalid in ({"start": -1, "text": selected}, {"start": True, "text": selected},
                    {"start": 0, "text": ""}, {"start": 0, "text": "长" * 12001}):
        assert client.post(path, json={**data, "selection": invalid}).status_code == 422
    assert not calls
    out = client.post(path, json=data)
    assert out.status_code == 201
    assert calls == [{"标题": original.title, "前文": before[-160:], "选中文字": selected,
                      "后文": after[:160], "写作偏好": "用短句。", "写作要求": "缩短"}]
    result = out.json()
    assert result["id"] != original.id and result["status"] == "draft"
    assert result["title"] == original.title and result["content_md"] == before + "只换第二处。" + after
    assert result["source_event_ids_json"] == ["story"]
    meta = result["metadata_json"]
    assert meta["ai_enhanced"] and meta["selection_only"] and meta["parent_post_id"] == original.id
    assert meta["word_count"] == len(result["content_md"]) and not meta.get("summary")
    for field in ("source_urls", "source_titles", "unverified_event_ids", "hashtags"):
        assert meta[field] == original.metadata_json[field]
    assert client.post(path, json=data).status_code == 400
    assert len(calls) == 1
    db_session.refresh(original)
    assert original.status == "published" and original.content_md == before + selected + after
    assert original.metadata_json["summary"] == "临时摘要"


def test_selection_rejects_unusable_replacements_without_saving(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "wechat-deep-article"))
    original = GeneratedPost(skill_id=skill.id, platform=skill.platform, title="不改标题",
                             content_md="保留第一段。\n\n需要修改。\n\n保留最后一段。")
    db_session.add(original)
    db_session.commit()
    replies = ["{", '{"content_md":"整篇文章"}', '{"replacement":"  "}', '{"replacement":42}',
               '{"replacement":"需要修改。"}', '{"replacement":"<think>模型思考</think>"}',
               json.dumps({"replacement": original.content_md}),
               '{"replacement":"我实测了一个月。"}', '{"replacement":"新段落","title":"越界"}',
               json.dumps({"replacement": "保留第一段。\n\n新段落。\n\n保留最后一段。"})]
    cfg = SimpleNamespace(is_ready=True, provider_preset="test", model="mock", daily_request_limit=len(replies))
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: cfg)

    async def reply(_cfg, messages, **kwargs):
        assert "写作偏好" not in json.loads(messages[1]["content"])
        return replies.pop(0)

    monkeypatch.setattr(content_studio, "chat_completion", reply)
    path = f"/api/studio/posts/{original.id}/polish"
    data = {"skill_id": skill.id, "updated_at": original.updated_at.isoformat(),
            "selection": {"start": len("保留第一段。\n\n"), "text": "需要修改。"}}
    for _ in range(len(replies)):
        assert client.post(path, json=data).status_code == 400
    assert not replies
    assert "预算" in client.post(path, json=data).json()["detail"]
    assert db_session.scalars(select(GeneratedPost)).all() == [original]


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
    assert all("@Q" not in draft and "我关心大文件" not in draft for draft in drafts.values())
    assert "\n---\n" in drafts["x-thread-debate"]
    quoted = client.post("/api/studio/preview", json={
        "skill_id": "x-thread-debate", "event_ids": [event.id],
        "selected_quotes": event.deep_brief_json["opinion_synthesis"],
    }).json()["content_md"]
    assert quoted.count("社区 @Q：「我关心大文件的处理。」") == 1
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
        material_urls=["https://example.org/source"],
        selected_quotes=[{"author": "未选中的发言人", "quote_zh": "第三方评论"}],
    )
    assert result.content_md == "模拟正文。"
    system = captured[0]["content"]
    for term in ("用提问开场", "测试读者", "问题、证据、结论", "这意味着什么？", "禁用样例", "#测试", "450", "不在正文添加链接"):
        assert term in system
    assert "已核对的材料" in captured[1]["content"] and "未选中的发言人" not in captured[1]["content"]
    assert "https://example.org/source" not in captured[1]["content"]
    assert result.metadata_json["source_urls"] == ["https://example.org/source"]


@pytest.mark.parametrize("invalid", [
    '{"title":"丢失的正文","content_md":"尾部被截断',
    '{"title":"只有标题"}',
    '{"content_md":{"正文":"错误类型"}}',
    '模型服务暂不可用。',
    '{"title":"生成结果","content_md":"我亲测这款应用连续使用三天不卡。"}',
    '{"title":"生成结果","content_md":"## 配图方案\\n插入封面。"}',
])
def test_malformed_or_unsubstantiated_model_copy_is_not_saved(
    client, db_session, monkeypatch, invalid
):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "wechat-deep-article"))
    before = skill.usage_count
    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock")
    results = []

    async def fake_call(*args, **kwargs):
        return invalid

    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    monkeypatch.setattr(content_studio, "assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr(content_studio, "record_ai_usage", lambda db, succeeded: results.append(succeeded))
    monkeypatch.setattr(content_studio, "chat_completion", fake_call)
    response = client.post("/api/studio/generate", json={
        "skill_id": skill.id, "custom_topic": "离线版\n客户端昨天新增了本地导入。",
    })
    assert response.status_code == 400 and response.json()["detail"]
    assert results == [False] and skill.usage_count == before
    assert not db_session.scalars(select(GeneratedPost)).all()


def test_model_input_preserves_individual_event_scope_and_omits_unselected_comments(
    client, db_session, monkeypatch
):
    seed_builtin_content_skills(db_session)
    one = Event(slug="first-release", title="甲产品更新", summary="不应泄漏的背景",
                deep_brief_json={"opinion_synthesis": [{"author": "A", "quote_zh": "不应泄漏的评论"}]})
    two = Event(slug="second-release", title="乙产品更新", summary="第二项价格尚未公布。")
    db_session.add_all([one, two])
    db_session.commit()
    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock")
    calls = []

    async def fake_call(_cfg, messages, **kwargs):
        calls.append(messages)
        return '```json\n{"title":"两项更新","content_md":"甲限桌面版。乙的价格尚未公布。"}\n```'

    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    monkeypatch.setattr(content_studio, "assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr(content_studio, "record_ai_usage", lambda db, succeeded: None)
    monkeypatch.setattr(content_studio, "chat_completion", fake_call)
    result = client.post("/api/studio/generate", json={
        "skill_id": "video-news", "event_ids": [one.id, two.id],
        "selected_facts": ["限桌面版。"], "selected_fact_event_ids": [one.id],
    })
    assert result.status_code == 200
    assert result.json()["content_md"] == "甲限桌面版。乙的价格尚未公布。"
    assert "口播" in calls[0][0]["content"]
    user = calls[0][1]["content"]
    assert "不应泄漏" not in user and "限桌面版。" in user and two.summary in user
    assert [m["标题"] for m in json.loads(user)["事件"]] == [one.title, two.title]


def test_admin_skills_include_editorial_guide_only_for_untouched_builtins(client, db_session):
    seed_builtin_content_skills(db_session)
    skills = client.get("/api/studio/skills").json()
    wechat = next(s for s in skills if s["slug"] == "wechat-deep-article")
    assert "读者" in wechat["editorial_guide"]

    row = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "wechat-deep-article"))
    row.system_prompt = "管理员私密定制提示词"
    db_session.commit()

    skills_after = client.get("/api/studio/skills").json()
    wechat_after = next(s for s in skills_after if s["slug"] == "wechat-deep-article")
    assert wechat_after["editorial_guide"] == ""


def test_chinese_skill_markdown_generates_distinct_slug_and_infers_single_post():
    md_single = """---
name: 犀利单条推文快评
description: 在 280 字符内用一句话讲清 AI 模型核心变化与硬数据
---
直接输出一条 100 字以内的单条推文，不加编号。
"""
    parsed_single = parse_skill_markdown(md_single)
    assert parsed_single["platform"] == "x_post"
    assert parsed_single["slug"].startswith("x-post-skill-")

    md_zhihu = """---
name: 知乎硬核开源项目拆解
description: 面向工程师深度测评 GitHub 热门仓库架构
---
先给结论，再拆解架构与部署边界。
"""
    parsed_zhihu = parse_skill_markdown(md_zhihu)
    assert parsed_zhihu["platform"] == "newsletter"
    assert parsed_zhihu["slug"].startswith("newsletter-skill-")
    assert parsed_zhihu["slug"] != parsed_single["slug"]


def test_llm_markdown_fence_stripped_and_x_post_trailing_hashtags_trimmed(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    ev = Event(
        slug="x-tag-trim",
        title="New Inference Engine",
        title_zh="新一代推理引擎发布",
        summary="新引擎将首字延迟降低 45%，支持单卡离线部署。",
        primary_url="https://example.org/inference-engine",
    )
    db_session.add(ev)
    db_session.commit()

    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock")
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    monkeypatch.setattr(content_studio, "assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr(content_studio, "record_ai_usage", lambda db, succeeded: None)

    # 126 Chinese chars = 252 weight; + newline (1) + URL (23) = 276 <= 280,
    # whereas adding trailing " #AI #推理引擎 #大模型" (+24 weight = 300 > 280) overflows without trailing-tag trim.
    body_core = (
        "新推理引擎把首字延迟压低了四成五，单张消费级显卡就能在本地跑满吞吐。对需要私有化部署的团队来说，"
        "最直接的变化是省去了跨机通信配置与复杂的集群运维步骤，但目前官方仅开放了桌面端测试版本，"
        "企业级高并发批处理的速率限额与多机扩展方案仍待后续文档进一步公布。"
    )
    fenced_md = f"```markdown\n{body_core} #AI #推理引擎 #大模型\n```"

    async def fake_call(_cfg, _messages, **_kwargs):
        return json.dumps(
            {
                "title": "新推理引擎简评",
                "content_md": fenced_md,
                "hashtags": ["#AI", "#推理引擎"],
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr(content_studio, "chat_completion", fake_call)
    res = client.post("/api/studio/generate", json={"skill_id": "x-single-post", "event_ids": [ev.id]})
    assert res.status_code == 200, res.text
    out = res.json()
    assert "```" not in out["content_md"]
    assert "#推理引擎" not in out["content_md"]
    assert ev.primary_url in out["content_md"]
    assert out["metadata_json"]["hashtags"] == ["#AI", "#推理引擎"]



def test_x_post_overflow_asks_model_once_to_shorten(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    ev = Event(
        slug="x-overflow-retry",
        title="Long Release",
        title_zh="长发布说明",
        summary="新模型上下文扩展到一百万 token。",
        primary_url="https://example.org/long-release",
    )
    db_session.add(ev)
    db_session.commit()

    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock")
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    monkeypatch.setattr(content_studio, "assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr(content_studio, "record_ai_usage", lambda db, succeeded: None)

    calls: list[list[dict[str, str]]] = []
    replies = ["新模型把上下文扩展到一百万 token。" * 12, "新模型把上下文扩展到一百万 token。"]

    async def fake_call(_cfg, messages, **_kwargs):
        calls.append(messages)
        return json.dumps({"title": "上下文扩展", "content_md": replies[len(calls) - 1]}, ensure_ascii=False)

    monkeypatch.setattr(content_studio, "chat_completion", fake_call)
    res = client.post("/api/studio/generate", json={"skill_id": "x-single-post", "event_ids": [ev.id]})
    assert res.status_code == 200, res.text
    assert len(calls) == 2
    assert "加权字符" in calls[1][-1]["content"] and calls[1][-2]["role"] == "assistant"
    out = res.json()["content_md"]
    assert out.startswith("新模型把上下文扩展到一百万 token。") and ev.primary_url in out


def test_x_post_overflow_still_errors_after_one_retry(client, db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    ev = Event(slug="x-overflow-fail", title="Long", title_zh="长", summary="很长的说明。",
               primary_url="https://example.org/long")
    db_session.add(ev)
    db_session.commit()

    config = SimpleNamespace(is_ready=True, provider_preset="test", model="mock")
    monkeypatch.setattr(content_studio, "load_ai_config", lambda db: config)
    monkeypatch.setattr(content_studio, "assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr(content_studio, "record_ai_usage", lambda db, succeeded: None)
    calls = []

    async def fake_call(_cfg, messages, **_kwargs):
        calls.append(messages)
        return json.dumps({"title": "长", "content_md": "很长的说明。" * 40}, ensure_ascii=False)

    monkeypatch.setattr(content_studio, "chat_completion", fake_call)
    res = client.post("/api/studio/generate", json={"skill_id": "x-single-post", "event_ids": [ev.id]})
    assert res.status_code == 400
    assert "280" in res.json()["detail"] and len(calls) == 2
