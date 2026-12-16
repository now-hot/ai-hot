from __future__ import annotations

import asyncio
import json
import re
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select

from app.ai.provider import AiProviderConfig
from app.config import settings
from app.database import utc_now
from app.models import ContentSkill, Event, EventItem, EventNote, GeneratedPost, RawItem, Source
from app.pipeline.content_skills import seed_builtin_content_skills
from app.pipeline.content_studio import generate_post_with_skill
from app.pipeline.insight_engine import enrich_event_deep_brief, enrich_top_recent_events


def _x_weighted_len(text: str) -> int:
    total = 0
    for token in re.finditer(r"https?://[^\s<>]+|.", text, re.S):
        part = token.group()
        if len(part) > 1:
            total += 23
        else:
            n = ord(part)
            total += 1 if n <= 0x10FF or 0x2000 <= n <= 0x200D or 0x2010 <= n <= 0x201F or 0x2032 <= n <= 0x2037 else 2
    return total


def test_event_note_table_and_crud_and_guest_isolation(client, db_session, monkeypatch):
    # Verify init_db created event_notes table
    tables = set(inspect(db_session.bind).get_table_names())
    assert "event_notes" in tables

    ev = Event(
        slug="note-demo-event",
        title="OpenAI Releases New Coding Model",
        title_zh="OpenAI 发布新一代编程模型",
        summary="Summary text",
        primary_url="https://openai.com/blog/new-coding-model",
    )
    db_session.add(ev)
    db_session.flush()

    post = GeneratedPost(
        skill_name="公众号深度文章",
        platform="wechat",
        source_event_ids_json=[ev.id],
        title="拆解新一代编程模型",
        content_md="正文内容",
        status="ready",
    )
    unrelated_post = GeneratedPost(
        skill_name="X 单帖",
        platform="x_post",
        source_event_ids_json=["other-event-id"],
        title="无关稿件",
        content_md="其他内容",
        status="draft",
    )
    db_session.add_all([post, unrelated_post])
    db_session.commit()

    # 404 on unknown event
    r_missing = client.put("/api/events/does-not-exist/note", json={"my_reflection": "test"})
    assert r_missing.status_code == 404

    # Create note via PUT
    r_put = client.put(
        f"/api/events/{ev.id}/note",
        json={
            "my_reflection": "这是我自己的第一条原创感悟。",
            "selected_fact_indices": [0, 2, 0],
            "selected_quote_keys": ["abc123def456", "abc123def456", "999888777666"],
        },
    )
    assert r_put.status_code == 200
    note_data = r_put.json()
    assert note_data["event_id"] == ev.id
    assert note_data["my_reflection"] == "这是我自己的第一条原创感悟。"
    assert note_data["selected_fact_indices"] == [0, 2]
    assert note_data["selected_quote_keys"] == ["abc123def456", "999888777666"]

    # Upsert updates cleanly
    r_upd = client.put(
        f"/api/events/{ev.slug}/note",
        json={
            "my_reflection": "更新后的个人思考：重点看真实延迟和迁移成本。",
            "selected_fact_indices": [1],
            "selected_quote_keys": ["abc123def456"],
        },
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["my_reflection"] == "更新后的个人思考：重点看真实延迟和迁移成本。"
    assert r_upd.json()["selected_fact_indices"] == [1]

    # Private detail returns user_note & linked_posts
    r_detail = client.get(f"/api/events/{ev.id}")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["user_note"] is not None
    assert detail["user_note"]["my_reflection"] == "更新后的个人思考：重点看真实延迟和迁移成本。"
    assert len(detail["linked_posts"]) == 1
    assert detail["linked_posts"][0]["id"] == post.id
    assert detail["linked_posts"][0]["title"] == "拆解新一代编程模型"
    assert detail["linked_posts"][0]["platform"] == "wechat"

    # Public guest mode strips user_note & linked_posts AND blocks note writes
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    r_guest = client.get(f"/api/events/{ev.id}")
    assert r_guest.status_code == 200
    guest_detail = r_guest.json()
    assert guest_detail["user_note"] is None
    assert guest_detail["linked_posts"] == []
    assert client.put(f"/api/events/{ev.id}/note", json={"my_reflection": "hack"}).status_code == 401
    assert client.delete(f"/api/events/{ev.id}/note").status_code == 401

    # Restore local mode and delete note
    monkeypatch.setattr(settings, "aihot_public_mode", False)
    r_del = client.delete(f"/api/events/{ev.id}/note")
    assert r_del.status_code == 200
    assert r_del.json() == {"ok": True}
    assert db_session.get(EventNote, ev.id) is None

    r_after = client.get(f"/api/events/{ev.id}")
    assert r_after.status_code == 200
    assert r_after.json()["user_note"] is None
    assert len(r_after.json()["linked_posts"]) == 1


def test_list_events_first_party_only_regular_and_featured(client, db_session):
    official_src = db_session.scalar(select(Source).filter_by(credibility_tier="official").limit(1))
    media_src = db_session.scalar(select(Source).filter_by(credibility_tier="media").limit(1))
    now = utc_now() - timedelta(hours=1)
    rich_excerpt = "新模型支持多模态输入和代码执行沙箱，在官方控制台公布了完整价格阶梯、基准测试和调用文档。"

    def _add(slug: str, title: str, cred: str, src: Source, score: float):
        ev = Event(
            slug=slug,
            title=title,
            title_zh=title,
            summary=rich_excerpt,
            credibility_status=cred,
            importance_score=score,
            heat_score=score,
            last_activity_at=now,
            category="model_release",
            entities_json=["OpenAI"],
        )
        ri = RawItem(
            title=title,
            source=src,
            content_kind="news",
            published_at=now,
            excerpt=rich_excerpt,
            content_hash=str(uuid4()),
            canonical_url=f"https://example.org/{slug}",
        )
        ev.item_links.append(EventItem(raw_item=ri, role=src.credibility_tier))
        db_session.add(ev)
        return ev

    ev_official = _add("official-launch", "官方一手重磅模型发布", "official_confirmed", official_src, 85.0)
    _add("code-launch", "开源仓库发布新版本", "code_verified", media_src, 84.0)
    _add("media-launch", "多家媒体报道行业融资动态", "multi_source", media_src, 82.0)
    _add("community-buzz", "社区热议推理成本变化", "community_buzz", media_src, 80.0)
    db_session.commit()

    # Regular listing with first_party_only=true
    r_reg = client.get("/api/events?first_party_only=true")
    assert r_reg.status_code == 200
    reg_ids = [item["id"] for item in r_reg.json()]
    assert reg_ids == [ev_official.id]
    assert all(item["credibility_status"] == "official_confirmed" for item in r_reg.json())

    # Featured listing with first_party_only=true
    r_feat = client.get("/api/events?featured=true&first_party_only=true")
    assert r_feat.status_code == 200
    feat_ids = [item["id"] for item in r_feat.json()]
    assert feat_ids == [ev_official.id]
    assert all(item["credibility_status"] == "official_confirmed" for item in r_feat.json())


@pytest.mark.asyncio
async def test_enrich_event_deep_brief_bilingual_originals_quotes_and_rule_hints(db_session, monkeypatch):
    official_src = db_session.scalar(select(Source).filter_by(credibility_tier="official").limit(1))
    community_src = db_session.scalar(select(Source).filter_by(credibility_tier="community").limit(1))

    en_paras = [
        "OpenAI unveiled GPT-5.2 today with a 256K context window and 40% lower latency across agentic coding tasks.",
        "API pricing starts at $1.25 per million input tokens with prompt caching discounts up to 75% for enterprise users.",
    ]
    zh_map = {
        en_paras[0]: "OpenAI 今日发布了 GPT-5.2，支持 256K 上下文窗口，并在自主编程任务中将延迟降低 40%。",
        en_paras[1]: "API 定价从每百万输入 Token 1.25 美元起，企业用户可享高达 75% 的提示词缓存折扣。",
    }

    async def fake_fetch_article(url: str, *, max_paragraphs: int = 5):
        return {"ok": True, "paragraphs": list(en_paras), "hard_signals": ["$1.25", "40%"]}

    async def fake_translate(texts: list[str], *, timeout_seconds: float = 12.0):
        return [zh_map.get(t, f"中译：{t}") for t in texts]

    monkeypatch.setattr("app.pipeline.insight_engine.fetch_full_article_paragraphs", fake_fetch_article)
    monkeypatch.setattr("app.pipeline.insight_engine.translate_texts_en_to_zh", fake_translate)

    # Create English event with short teaser + 9 multi-platform comments
    ev = Event(
        slug="gpt-52-bilingual",
        title="OpenAI unveils GPT-5.2",
        title_zh="OpenAI 发布 GPT-5.2",
        summary="Short teaser...",
        primary_url="https://openai.com/blog/gpt-52",
        category="model_release",
        credibility_status="official_confirmed",
        entities_json=["OpenAI"],
    )
    news_ri = RawItem(
        title="OpenAI unveils GPT-5.2",
        source=official_src,
        content_kind="news",
        excerpt="Short teaser...",
        content_hash=str(uuid4()),
        canonical_url="https://openai.com/blog/gpt-52",
    )
    platforms = [
        ("Hacker News", "一线实测"),
        ("Reddit r/LocalLLaMA", "批判质疑"),
        ("Lobsters", "架构视角"),
        ("V2EX", "成本分析"),
        ("GitHub Discussions", "生态观察"),
        ("Bluesky", "社区观点"),
        ("Mastodon", "工程对比"),
        ("Dev.to", "开发者反馈"),
        ("Hacker News", "补充讨论"),
    ]
    top_comments = [
        {
            "author": f"dev_{i}",
            "platform": plat,
            "stance": stance,
            "text": f"Comment {i} from {plat} analyzing real latency and cost tradeoffs in production workloads.",
            "text_zh": f"来自 {plat} 的第 {i} 条一线实测评论：生产环境延迟和账单结构都有明显变化。",
            "replies": i,
        }
        for i, (plat, stance) in enumerate(platforms, 1)
    ]
    disc_ri = RawItem(
        title="HN discussion on GPT-5.2",
        source=community_src,
        content_kind="discourse",
        discussion_url="https://news.ycombinator.com/item?id=123456",
        excerpt="Community discussion thread about GPT-5.2.",
        raw_metrics_json={"points": 320, "top_comments": top_comments},
        content_hash=str(uuid4()),
        canonical_url="https://news.ycombinator.com/item?id=123456",
    )
    ev.item_links.append(EventItem(raw_item=news_ri, role="official"))
    ev.item_links.append(EventItem(raw_item=disc_ri, role="community"))
    db_session.add(ev)
    db_session.commit()

    brief = await enrich_event_deep_brief(db_session, ev, fetch_remote=True)
    assert brief["full_text_fetched"] is True
    assert brief["original_language"] == "en"
    assert len(brief["detailed_paragraphs_zh"]) == len(brief["detailed_paragraphs_original"]) >= 2
    assert brief["detailed_paragraphs_zh"][0] == zh_map[en_paras[0]]
    assert brief["detailed_paragraphs_original"][0] == en_paras[0]
    assert brief["detailed_paragraphs_zh"][1] == zh_map[en_paras[1]]
    assert brief["detailed_paragraphs_original"][1] == en_paras[1]

    # Opinion synthesis: up to 8 diverse quotes across platforms, with deterministic keys & platform
    opinions = brief["opinion_synthesis"]
    assert len(opinions) == 8
    assert len({o["platform"] for o in opinions}) >= 7
    for op in opinions:
        assert isinstance(op["key"], str) and len(op["key"]) == 12
        assert op["platform"]
        for req_key in ("stance", "author", "source", "quote_zh", "quote_en", "url", "points", "replies"):
            assert req_key in op

    # Re-running enrichment keeps identical deterministic keys
    brief2 = await enrich_event_deep_brief(db_session, ev, fetch_remote=True)
    assert [o["key"] for o in brief2["opinion_synthesis"]] == [o["key"] for o in opinions]

    # Rule hints explicitly labeled
    assert brief["original_reflections"]
    assert all(item.get("source") == "rule_hint" for item in brief["original_reflections"])

    # Chinese-origin event keeps identical zh/original paragraphs and original_language == "zh"
    zh_para = "深度求索今日正式发布新一代开源推理模型，支持本地单机部署并在多项代码基准上取得显著提升。"
    zh_ev = Event(
        slug="deepseek-zh-only",
        title="深度求索发布新一代开源推理模型",
        title_zh="深度求索发布新一代开源推理模型",
        summary=zh_para,
        summary_zh=zh_para,
        primary_url="https://example.cn/deepseek-release",
        category="opensource",
        credibility_status="official_confirmed",
        entities_json=["DeepSeek"],
    )
    zh_ri = RawItem(
        title="深度求索发布新一代开源推理模型",
        source=official_src,
        content_kind="news",
        excerpt=zh_para,
        excerpt_zh=zh_para,
        language="zh",
        content_hash=str(uuid4()),
        canonical_url="https://example.cn/deepseek-release",
    )
    zh_ev.item_links.append(EventItem(raw_item=zh_ri, role="official"))
    db_session.add(zh_ev)
    db_session.commit()

    zh_brief = await enrich_event_deep_brief(db_session, zh_ev, fetch_remote=False)
    assert zh_brief["original_language"] == "zh"
    assert zh_brief["detailed_paragraphs_zh"] == [zh_para]
    assert zh_brief["detailed_paragraphs_original"] == [zh_para]


@pytest.mark.asyncio
async def test_enrich_top_recent_events_runs_remote_fetches_concurrently(db_session, monkeypatch):
    official_src = db_session.scalar(select(Source).filter_by(credibility_tier="official").limit(1))
    events = []
    for i in range(6):
        ev = Event(
            slug=f"concurrent-ev-{i}",
            title=f"Concurrent Release {i}",
            summary="Short...",
            primary_url=f"https://example.org/concurrent-{i}",
            heat_score=50.0 + i,
            entities_json=["Anthropic"],
        )
        ri = RawItem(
            title=f"Concurrent Release {i}",
            source=official_src,
            content_kind="news",
            excerpt="Short...",
            content_hash=str(uuid4()),
            canonical_url=f"https://example.org/concurrent-{i}",
        )
        ev.item_links.append(EventItem(raw_item=ri, role="official"))
        db_session.add(ev)
        events.append(ev)
    db_session.commit()

    active = 0
    max_active = 0

    async def slow_fetch_article(url: str, *, max_paragraphs: int = 5):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        try:
            await asyncio.sleep(0.06)
            return {
                "ok": True,
                "paragraphs": [f"Full English article paragraph fetched concurrently for {url} with 30% speedup."],
                "hard_signals": ["30%"],
            }
        finally:
            active -= 1

    async def fast_translate(texts: list[str], *, timeout_seconds: float = 12.0):
        await asyncio.sleep(0.01)
        return [f"并发翻译正文：{t}" for t in texts]

    monkeypatch.setattr("app.pipeline.insight_engine.fetch_full_article_paragraphs", slow_fetch_article)
    monkeypatch.setattr("app.pipeline.insight_engine.translate_texts_en_to_zh", fast_translate)

    stats = await enrich_top_recent_events(db_session, limit=6, fetch_remote=True, max_concurrency=3)
    assert stats["enriched"] == 6
    assert stats["full_text_hits"] == 6
    # Must actually overlap concurrently and respect max_concurrency semaphore cap
    assert max_active == 3

    for ev in events:
        db_session.refresh(ev)
        brief = ev.deep_brief_json
        assert brief is not None
        assert brief["full_text_fetched"] is True
        assert len(brief["detailed_paragraphs_zh"]) == len(brief["detailed_paragraphs_original"]) == 1
        assert brief["original_language"] == "en"


def test_studio_three_layer_generation_across_platforms_and_x_budget(client, db_session):
    seed_builtin_content_skills(db_session)
    ev = Event(
        slug="three-layer-model",
        title="Anthropic Releases Claude Next",
        title_zh="Anthropic 发布 Claude Next",
        summary="第一段未勾选的背景介绍。",
        primary_url="https://anthropic.com/news/claude-next?ref=aihot",
        deep_brief_json={
            "detailed_paragraphs_zh": [
                "未勾选的背景段：这是一段用户不想带入正文的背景信息。",
                "核心事实一：推理速度提升 2.3 倍，API 输入价格降至每百万 Token 1.5 美元。",
                "核心事实二：新增原生长程代码执行与沙箱恢复能力，支持多仓库协同修改。",
            ]
        },
    )
    db_session.add(ev)
    db_session.commit()

    selected_facts = [
        "核心事实一：推理速度提升 2.3 倍，API 输入价格降至每百万 Token 1.5 美元。",
        "核心事实二：新增原生长程代码执行与沙箱恢复能力，支持多仓库协同修改。",
    ]
    selected_quotes = [
        {
            "platform": "Hacker News",
            "author": "eng_alice",
            "stance": "一线实测",
            "quote_zh": "在真实生产仓库跑了一上午，缓存命中后成本比上代低了一半。",
            "url": "https://news.ycombinator.com/item?id=999",
        },
        {
            "platform": "Reddit",
            "author": "dev_bob",
            "stance": "批判质疑",
            "quote_zh": "长任务下权限审计依然是企业落地最大障碍，不能盲目放开自动提交。",
        },
    ]
    my_reflection = "这次更新真正改变格局的不是纸面跑分，而是把复杂多文件修改的单位成本压进了团队日常可承受区间。"

    outputs = {}
    for platform, slug in [
        ("wechat", "wechat-deep-article"),
        ("toutiao", "toutiao-article"),
        ("x_thread", "x-hot-thread"),
        ("x_post", "x-single-post"),
    ]:
        res = client.post(
            "/api/studio/generate",
            json={
                "skill_id": slug,
                "event_ids": [ev.id],
                "selected_facts": selected_facts,
                "selected_quotes": selected_quotes,
                "my_reflection": my_reflection,
            },
        )
        assert res.status_code == 200
        post = res.json()
        assert post["platform"] == platform
        meta = post["metadata_json"]
        assert meta["used_facts_count"] == 2
        assert meta["used_quotes_count"] == 2
        assert meta["has_my_reflection"] is True
        outputs[platform] = post["content_md"]

    # WeChat: strict 3-layer headings + exact attribution + unselected fact excluded
    wc = outputs["wechat"]
    assert "## 原稿事实" in wc
    assert "核心事实一：" in wc and "核心事实二：" in wc
    assert "未勾选的背景段" not in wc
    assert "## 社区与第三方声音" in wc
    assert "> Hacker News @eng_alice：「在真实生产仓库跑了一上午，缓存命中后成本比上代低了一半。」" in wc
    assert "> Reddit @dev_bob：「长任务下权限审计依然是企业落地最大障碍，不能盲目放开自动提交。」" in wc
    assert "## 观察与思考" in wc
    assert my_reflection in wc
    assert "## 参考来源" in wc and ev.primary_url in wc
    assert wc.index("## 原稿事实") < wc.index("## 社区与第三方声音") < wc.index("## 观察与思考")

    # Toutiao: facts + 多方观点与社区反馈 + 个人观察 + source
    tt = outputs["toutiao"]
    assert "核心事实一：" in tt and "未勾选的背景段" not in tt
    assert "多方观点与社区反馈" in tt
    assert "Hacker News @eng_alice" in tt and "Reddit @dev_bob" in tt
    assert "个人观察" in tt and my_reflection in tt
    assert f"来源 · {ev.primary_url}" in tt
    assert tt.index("核心事实一：") < tt.index("多方观点与社区反馈") < tt.index("个人观察")

    # X Thread: separated by --- with distinct quote post & reflection post
    xt = outputs["x_thread"]
    parts = [p.strip() for p in xt.split("\n\n---\n\n")]
    assert len(parts) >= 4
    assert any("Hacker News @eng_alice" in p for p in parts)
    assert any(my_reflection in p for p in parts)
    assert ev.primary_url in xt
    assert "未勾选的背景段" not in xt

    # X Single Post: concise, within 280 weighted chars, preserves source URL & reflection
    xp = outputs["x_post"]
    assert "\n---\n" not in xp
    assert ev.primary_url in xp
    assert my_reflection in xp
    assert _x_weighted_len(xp) <= 280

    # X Single Post with very long reflection still stays strictly within 280 weighted chars and preserves link
    long_reflection = "这是一段非常长的个人原创深度复盘思考，" * 20 + "末尾总结。"
    r_long = client.post(
        "/api/studio/preview",
        json={
            "skill_id": "x-single-post",
            "event_ids": [ev.id],
            "selected_facts": selected_facts,
            "selected_quotes": selected_quotes,
            "my_reflection": long_reflection,
        },
    )
    assert r_long.status_code == 200
    xp_long = r_long.json()["content_md"]
    assert ev.primary_url in xp_long
    assert _x_weighted_len(xp_long) <= 280
    assert r_long.json()["metadata_json"]["has_my_reflection"] is True


@pytest.mark.asyncio
async def test_studio_three_layer_llm_prompt_blocks(db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "wechat-deep-article"))
    ev = Event(
        slug="llm-prompt-ev",
        title="Model Z Released",
        title_zh="Model Z 正式发布",
        summary="Model Z 发布了新特性。",
        primary_url="https://example.org/model-z",
    )
    db_session.add(ev)
    db_session.commit()

    captured_messages: list[dict[str, str]] = []

    async def fake_chat_completion(cfg, messages, **kwargs):
        captured_messages.extend(messages)
        return json.dumps(
            {
                "title": "Model Z 深度观察",
                "hooks": ["Model Z 变了什么"],
                "summary": "简明摘要",
                "content_md": "## 原稿事实\nModel Z 上线。\n\n## 社区与第三方声音\n> HN @tester：「很好用」\n\n## 观察与思考\n值得关注。",
                "hashtags": ["#AI"],
                "cover_prompt": "Editorial tech illustration",
            },
            ensure_ascii=False,
        )

    fake_cfg = AiProviderConfig(
        enabled=True,
        provider_preset="deepseek",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
        api_key="sk-test-key",
    )
    monkeypatch.setattr("app.pipeline.content_studio.load_ai_config", lambda db: fake_cfg)
    monkeypatch.setattr("app.pipeline.content_studio.assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr("app.pipeline.content_studio.record_ai_usage", lambda db, succeeded=True: None)
    monkeypatch.setattr("app.pipeline.content_studio.chat_completion", fake_chat_completion)

    post = await generate_post_with_skill(
        db_session,
        skill=skill,
        event_ids=[ev.id],
        selected_facts=["Model Z 上下文提升到 1M Token。"],
        selected_quotes=[{"platform": "Hacker News", "author": "tester", "stance": "一线实测", "quote_zh": "实测吞吐翻倍。"}],
        my_reflection="长上下文不再稀缺，真正的护城河是稳定性。",
        preview=False,
    )

    assert len(captured_messages) == 2
    user_prompt = captured_messages[1]["content"]
    assert "=== 一、已选原稿事实（仅作客观依据） ===" in user_prompt
    assert "Model Z 上下文提升到 1M Token。" in user_prompt
    assert "=== 二、已选第三方真实评论（须保留作者与平台署名，严禁改写为作者本人观点） ===" in user_prompt
    assert "Hacker News @tester" in user_prompt
    assert "=== 三、作者本人的原创感悟（作为文章主立意与点评收尾） ===" in user_prompt
    assert "长上下文不再稀缺，真正的护城河是稳定性。" in user_prompt

    assert post.metadata_json["ai_enhanced"] is True
    assert post.metadata_json["used_facts_count"] == 1
    assert post.metadata_json["used_quotes_count"] == 1
    assert post.metadata_json["has_my_reflection"] is True


def test_rich_event_zero_ai_preview_builds_structured_post_not_raw_copy(client, db_session):
    seed_builtin_content_skills(db_session)
    ev = Event(
        slug="rich-preview-ev",
        title="Gemini Transcribe 1 Launched",
        title_zh="谷歌发布 Gemini Transcribe 1 语音模型",
        summary="谷歌发布了新一代语音转写模型。",
        primary_url="https://blog.google/gemini-transcribe",
        deep_brief_json={
            "detailed_paragraphs_zh": ["谷歌发布了新一代语音转写模型，价格下降 36%。"],
            "hard_signals": ["$0.19/小时", "降价 36%"],
            "key_takeaways_zh": ["价格降至 $0.19/小时，比上代便宜 36%", "新增 Live 实时流式转写版本"],
            "opinion_synthesis": [
                {
                    "key": "abc123456789",
                    "platform": "Hacker News",
                    "author": "audio_dev",
                    "stance": "一线实测",
                    "quote_zh": "实测中文混英文会议录音准确率大幅提升，自建 Whisper 集群成本优势变小了。",
                    "url": "https://news.ycombinator.com/item?id=555",
                }
            ],
        },
        ai_analysis_json={
            "core_change": "谷歌把实时语音转写单价打到 $0.19/小时，直接冲击开源自托管语音推理方案。",
            "industry_impact": "语音 API 正快速走向低价商品化。",
            "omissions": ["尚未公布大并发长音频的限速配额。"],
            "watch_next": "观察 Whisper 托管服务商是否跟进降价。",
        },
    )
    db_session.add(ev)
    db_session.commit()

    wc = client.post("/api/studio/preview", json={"skill_id": "wechat-deep-article", "event_ids": [ev.id]}).json()
    assert "## 原稿事实" in wc["content_md"]
    assert "## 社区与第三方声音" in wc["content_md"]
    assert "Hacker News @audio_dev" in wc["content_md"]
    assert "## 观察与思考" in wc["content_md"]
    assert "Whisper" in wc["content_md"]

    xt = client.post("/api/studio/preview", json={"skill_id": "x-hot-thread", "event_ids": [ev.id]}).json()
    parts = [p.strip() for p in xt["content_md"].split("\n\n---\n\n")]
    assert len(parts) >= 4
    assert any("Hacker News @audio_dev" in p for p in parts)
    assert all(_x_weighted_len(p) <= 280 for p in parts)


@pytest.mark.asyncio
async def test_llm_x_thread_sanitizer_strips_meta_wrapper_and_numbering(db_session, monkeypatch):
    seed_builtin_content_skills(db_session)
    skill = db_session.scalar(select(ContentSkill).where(ContentSkill.slug == "x-hot-thread"))
    ev = Event(
        slug="sanitize-ev",
        title="Model Launch",
        title_zh="新模型发布",
        summary="摘要内容",
        primary_url="https://example.org/launch",
    )
    db_session.add(ev)
    db_session.commit()

    async def fake_chat_completion(cfg, messages, **kwargs):
        assert "严禁照搬、直译或整段复述原报道" in messages[0]["content"]
        return json.dumps(
            {
                "title": "新模型怎么看",
                "content_md": (
                    "### 1. 选题判断\n这里是内部写作说明，不应该出现。\n\n"
                    "### 2. 主推帖子\n\n"
                    "1/3 新模型把推理单价砍了一半，开发者账单直接变化。\n\n"
                    "2/3 社区实测反馈吞吐稳定，但长上下文成本仍需留意。\n\n"
                    "3/3 我的判断：接下来拼的是工程落地体验。https://example.org/launch\n\n"
                    "### 3. 配图方案\n不要出现在正文里。"
                ),
                "hooks": ["钩子"],
                "summary": "摘要",
                "hashtags": ["#AI"],
            },
            ensure_ascii=False,
        )

    fake_cfg = AiProviderConfig(
        enabled=True, provider_preset="custom", base_url="https://api.example.com/v1", model="test-model", api_key="sk-x"
    )
    monkeypatch.setattr("app.pipeline.content_studio.load_ai_config", lambda db: fake_cfg)
    monkeypatch.setattr("app.pipeline.content_studio.assert_ai_budget_available", lambda db, cfg: None)
    monkeypatch.setattr("app.pipeline.content_studio.record_ai_usage", lambda db, succeeded=True: None)
    monkeypatch.setattr("app.pipeline.content_studio.chat_completion", fake_chat_completion)

    post = await generate_post_with_skill(db_session, skill=skill, event_ids=[ev.id], preview=False)
    assert "选题判断" not in post.content_md
    assert "配图方案" not in post.content_md
    assert "1/3" not in post.content_md
    parts = [p.strip() for p in post.content_md.split("\n\n---\n\n")]
    assert len(parts) == 3
    assert parts[0].startswith("新模型把推理单价砍了一半")
