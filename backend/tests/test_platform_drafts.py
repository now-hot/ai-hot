import pytest
from sqlalchemy import select

from app.config import settings
from app.models import ContentSkill, Event, GeneratedPost
from app.pipeline.content_skills import parse_skill_markdown, seed_builtin_content_skills
from app.pipeline.content_studio import _x_single, _x_weight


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
        assert (event.primary_url in text) == platform.startswith("x_")
        assert "这段话" not in text and not text.startswith("# ")
        assert "个人用户可以离线使用。" in text
        assert text.count("模型现已开放下载。") == 1
        result[platform] = text

    assert len(set(result.values())) == 4
    assert result["wechat"] == "模型现已开放下载。个人用户可以离线使用。"
    assert result["toutiao"] == "模型现已开放下载。\n\n个人用户可以离线使用。"
    assert "\n---\n" in result["x_thread"] and "1/" not in result["x_thread"]
    assert "\n---\n" not in result["x_post"]
    assert not db_session.scalars(select(GeneratedPost)).all()


def test_single_post_reserves_link_and_cjk_space():
    source = "https://example.org/" + "a" * 200
    body, url = _x_single("中" * 128, source).splitlines()
    assert url == source and _x_weight(body + "\n" + url) == 280
    for text in ("中" * 129, "一句完整的话。" + "很长" * 100):
        with pytest.raises(ValueError, match="改用 X 串帖"):
            _x_single(text, source)
    assert _x_weight("中👩🏽‍💻🇨🇳1️⃣e\u0301") == 9
    assert _x_weight(source + "。问") == 27
    assert _x_single("a" * 280, "") == "a" * 280
    assert _x_single("内容 " + source, source).count(source) == 1


def test_story_selection_excludes_republication_noise_and_keeps_limits(client, db_session):
    seed_builtin_content_skills(db_session)
    lines = [
        "新版本可以直接导出表格。", "支持保留行和列标签。", "新增只读预览。",
        "文章 新版本的表格功能首先出现在 Example News 上。",
        "我们正在分享新的案例研究。", "欢迎订阅这份推送。", "现在可以导出 12 份文件。",
        "本轮仅限桌面端，移动端暂不支持。",
    ]
    event = Event(slug="brief-report", title="表格工具更新", primary_url="https://example.org/table",
                  deep_brief_json={"detailed_paragraphs_zh": lines})
    db_session.add(event)
    db_session.commit()
    body = {"skill_id": "wechat-deep-article", "event_ids": [event.id]}
    text = client.post("/api/studio/preview", json=body).json()["content_md"]
    assert lines[0] in text and lines[-1] in text and lines[-2] in text
    assert all(item not in text for item in lines[3:6])
    # A writer can still choose to quote the call to action explicitly.
    explicit = client.post("/api/studio/preview", json={
        **body, "selected_facts": [lines[5]], "selected_fact_event_ids": [event.id],
    }).json()["content_md"]
    assert lines[5] in explicit and lines[0] not in explicit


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


def test_excerpt_scope_tracks_each_event_and_rejects_unmatched_selections(client, db_session):
    seed_builtin_content_skills(db_session)
    first = Event(
        slug="a", title="甲产品更新", summary="不应带入的背景资料", primary_url="https://sample.org/a",
        ai_analysis_json={"omissions": ["不应带入的分析"]}, credibility_status="official_confirmed",
        deep_brief_json={"opinion_synthesis": [{"author": "unselected", "quote_zh": "不应带入的评论"}]},
    )
    second = Event(
        slug="b", title="乙产品更新", summary="乙产品将于下月测试，暂未开放。",
        primary_url="https://sample.org/b", credibility_status="community_buzz",
    )
    db_session.add_all([first, second])
    db_session.commit()
    body = {
        "skill_id": "wechat-weekly", "event_ids": [first.id, second.id],
        "selected_facts": ["甲产品价格不变。"], "selected_fact_event_ids": [first.id],
    }
    preview = client.post("/api/studio/preview", json=body)
    assert preview.status_code == 200
    post = preview.json()
    text = post["content_md"]
    assert text.index("甲产品更新") < text.index("甲产品价格不变。") < text.index("乙产品更新") < text.index(second.summary)
    assert "不应带入" not in text
    assert post["metadata_json"]["source_urls"] == [first.primary_url, second.primary_url]
    assert post["metadata_json"]["unverified_event_ids"] == [second.id]
    for wrong in ([first.id, second.id], ["not-selected"]):
        assert client.post("/api/studio/preview", json={**body, "selected_fact_event_ids": wrong}).status_code == 400
    older = client.post("/api/studio/preview", json={**body, "selected_fact_event_ids": []}).json()
    assert older["content_md"] == "甲产品价格不变。"
    assert client.post("/api/studio/preview", json={**body, "skill_id": "x-single-post"}).status_code == 400
    assert client.post("/api/studio/preview", json={"skill_id": "wechat-weekly"}).status_code == 400


def test_snapshot_keeps_its_body_and_sources_separate(client, db_session):
    seed_builtin_content_skills(db_session)
    urls = ["https://example.org/first", "https://example.org/second?v=2"]
    material = "项目甲\n仅桌面版开放测试，尚未支持移动端。\n\n项目乙\n我试过两个版本，旧版还能导入。\n来源是作者访谈。"
    for slug in ("wechat-deep-article", "toutiao-article", "video-news", "short-video-script", "xiaohongshu-card"):
        response = client.post("/api/studio/preview", json={
            "skill_id": slug, "custom_topic": "两份版本记录\n" + material,
            "material_urls": [*urls, urls[0], "not-a-link", "javascript:inert", "https://user@example.org/"],
        })
        assert response.status_code == 200
        post = response.json()
        assert post["title"] == "两份版本记录"
        assert post["content_md"] == material
        assert post["metadata_json"]["source_urls"] == urls
        assert post["metadata_json"]["needs_material"] is False
        assert post["source_event_ids_json"] == []
    topic = client.post("/api/studio/preview", json={"skill_id": "video-news", "custom_topic": "版本记录"}).json()
    assert topic["metadata_json"]["needs_material"] is True
    assert topic["content_md"] == "版本记录"
    long_body = "保留原文及其条件。\n" * 350
    long_post = client.post("/api/studio/preview", json={
        "skill_id": "wechat-deep-article", "custom_topic": "已写好的长文\n" + long_body,
    }).json()
    assert long_post["content_md"] == long_body.strip()
    assert not db_session.scalars(select(GeneratedPost)).all()


def test_full_quotations_preserve_author_and_do_not_invent_missing_credits(client, db_session):
    seed_builtin_content_skills(db_session)
    quote = "保留两个  空格和中间的换行。\n" + "相同前文" * 92
    response = client.post("/api/studio/preview", json={
        "skill_id": "wechat-deep-article", "custom_topic": "不同的声音\n原稿材料。",
        "selected_quotes": [
            {"author": "@writer", "source": "论坛", "quote_zh": quote + "甲。"},
            {"author": "@writer", "source": "论坛", "quote_zh": quote + "乙。"},
            {"quote_zh": "未附署名的意见。"},
        ],
    }).json()
    assert response["metadata_json"]["used_quotes_count"] == 3
    for suffix in ("甲。", "乙。"):
        assert f"论坛 @writer：「{quote}{suffix}」" in response["content_md"]
    assert "未署名：「未附署名的意见。」" in response["content_md"]
    assert "社区开发者" not in response["content_md"]


def test_external_experiences_cannot_become_authors_and_navigation_is_omitted(client, db_session):
    seed_builtin_content_skills(db_session)
    event = Event(
        slug="source-experience", title="我试用了图片模型",
        primary_url="https://example.org/image", credibility_status="official_confirmed",
        summary="编辑器 \u2060（在新窗口中打开）只在桌面测试。导出 \u2060 (opens in a new window) 仍需 12 秒。"
                "我试用后尚未见到移动版。支持的型号包括 [...]。",
    )
    db_session.add(event)
    db_session.commit()
    for slug in ("wechat-deep-article", "video-news", "x-single-post", "x-hot-thread"):
        payload = {"skill_id": slug, "event_ids": [event.id]}
        res = client.post("/api/studio/preview", json=payload)
        assert res.status_code == 200
        post = res.json()
        assert post["title"] == f"原作者自述「{event.title}」"
        assert post["metadata_json"]["source_titles"] == [event.title]
        output = post["content_md"]
        assert "只在桌面测试。" in output and "仍需 12 秒。" in output
        assert "原文作者写道，「我试用后尚未见到移动版。」" in output
        assert not any(noise in output for noise in ("新窗口", "opens in", "\u2060", "[...]"))
        if event.title in output:
            assert post["title"] in output


def test_selected_experience_keeps_its_speaker_and_authors_own_note(client, db_session):
    seed_builtin_content_skills(db_session)
    event = Event(slug="quoted", title="存储费用调整", summary="未摘选段落")
    db_session.add(event)
    db_session.commit()
    excerpt = "升级后，我们试用了两种配置。仅在 8 GB 机器上复现。"
    own = "我试用了本地版（在新窗口中打开），暂未复现。"
    for ids in ([event.id], []):
        post = client.post("/api/studio/preview", json={
            "event_ids": [event.id], "skill_id": "toutiao-article", "selected_facts": [excerpt],
            "selected_fact_event_ids": ids, "my_reflection": own,
        }).json()
        assert post["content_md"] == f"原文作者写道，「{excerpt}」\n\n{own}"
    post = client.post("/api/studio/preview", json={
        "skill_id": "video-news", "selected_facts": ["We tested 3 devices."],
    }).json()
    assert post["content_md"] == "原文作者写道，「We tested 3 devices.」"


def test_truncated_feed_headline_and_automatic_card_footer(client, db_session):
    seed_builtin_content_skills(db_session)
    event = Event(
        slug="link-tags", title="桌面版已开放测试。服务将...",
        primary_url="https://example.org/beta",
        deep_brief_json={"detailed_paragraphs_zh": [
            "桌面版已开放测试。测试为期 16 天。", "看看有什么新内容。",
            "#AI #Beta https://example.org/beta",
        ]},
    )
    db_session.add(event)
    db_session.commit()
    post = client.post("/api/studio/preview", json={"skill_id": "video-news", "event_ids": [event.id]}).json()
    assert post["title"] == "桌面版已开放测试。"
    assert post["content_md"] == "桌面版已开放测试。测试为期 16 天。"
    assert post["metadata_json"]["source_titles"] == [event.title]
    assert post["metadata_json"]["source_urls"] == [event.primary_url]
