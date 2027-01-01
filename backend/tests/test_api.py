from __future__ import annotations


def test_health_and_zero_ai_workflow(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["ai_enabled"] is False
    assert body["counts"]["sources"] >= 25

    # Sources CRUD
    r_sources = client.get("/api/sources")
    assert r_sources.status_code == 200
    assert len(r_sources.json()) >= 25

    r_add = client.post(
        "/api/sources",
        json={
            "slug": "custom-ai-feed",
            "name": "Custom AI Blog",
            "source_type": "rss",
            "url": "https://example.com/ai/rss.xml",
            "group_name": "media",
            "credibility_tier": "media",
        },
    )
    assert r_add.status_code == 201
    new_id = r_add.json()["id"]

    r_patch = client.patch(f"/api/sources/{new_id}", json={"enabled": False, "priority": 77})
    assert r_patch.status_code == 200
    assert r_patch.json()["enabled"] is False
    assert r_patch.json()["priority"] == 77

    # Events list works with zero items & zero AI key; retired overview endpoint returns 404
    r_events = client.get("/api/events?realtime_only=true")
    assert r_events.status_code == 200
    assert r_events.json() == []
    assert client.get("/api/events/overview").status_code == 404

    # Digest generation works without AI Key
    r_digest = client.post("/api/digests/generate", json={"window_hours": 24, "limit": 10, "use_ai": True})
    assert r_digest.status_code == 200
    assert r_digest.json()["ai_enhanced"] is False
    assert "AI HOT 每日行业简报" in r_digest.json()["markdown_content"]

    # AI settings save & masked preview (secret never returned in plaintext)
    r_ai = client.put(
        "/api/settings/ai",
        json={
            "enabled": True,
            "provider_preset": "deepseek",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "api_key": "sk-deepseek-supersecret-9876",
        },
    )
    assert r_ai.status_code == 200
    data = r_ai.json()
    assert data["enabled"] is True
    assert data["has_api_key"] is True
    assert "supersecret" not in data["api_key_preview"]

    # Delete test source
    assert client.delete(f"/api/sources/{new_id}").status_code == 200


def test_deep_github_parser_hn_scoring_and_graph_apis(client):
    from app.crawler.github_deep import clean_release_notes, parse_readme_markdown
    from app.crawler.hackernews import select_deep_hn_comments
    from app.pipeline.deep_reader import extract_hard_signals

    md = """
    [![Stars](https://img.shields.io/badge/stars-10k-blue)]()
    # LangBot
    LangBot is a production-ready AI agent bot platform supporting multi-agent workflows and MCP tool plugins across Discord and Slack.
    ## Features
    - Built-in RAG knowledge base orchestration with hybrid vector search
    - Native MCP server and multi-LLM provider hot swapping
    ```bash
    docker compose up -d
    ```
    """
    parsed = parse_readme_markdown(md)
    assert "production-ready AI agent" in parsed["readme_overview"]
    assert len(parsed["feature_highlights"]) >= 2
    assert parsed["install_hint"].startswith("docker compose")

    notes = clean_release_notes("## What's Changed\n* Added workflow resume shortcut by @alice in https://github.com/a/b/pull/1\n**Full Changelog**: https://github.com/a/b/compare/v1...v2")
    assert len(notes) == 1
    assert "Full Changelog" not in notes[0]

    comments = select_deep_hn_comments(
        [
            {"author": "snark", "text": "why should we hear anything he says?"},
            {
                "author": "eng1",
                "text": "I tested Gemini Transcribe Live 1 in production yesterday. Pricing works out to $0.19/hr with much lower latency than self-hosted Whisper on our A10G GPUs.",
                "children": [{}, {}],
            },
            {
                "author": "skeptic2",
                "text": "However the bigger risk here is vendor lock-in and regulatory uncertainty around closed APIs versus open-weight models you can audit locally.",
                "children": [{}],
            },
        ],
        max_comments=3,
    )
    assert len(comments) == 2
    assert all(c["author"] != "snark" for c in comments)
    assert {c["stance"] for c in comments} >= {"一线实测", "批判质疑"}

    signals = extract_hard_signals("Model costs $0.19/hour, 36% cheaper with 128K context and SWE-bench 72.5%")
    assert any("$0.19" in s for s in signals)
    assert any("36%" in s for s in signals)

    assert client.get("/api/graph").status_code == 200
    assert client.get("/api/repos").status_code == 200
    assert client.get("/api/search/command?q=AI").status_code == 200


def test_content_studio_skills_and_post_generation(client):
    # 1. Built-in skills seeded automatically
    r_skills = client.get("/api/studio/skills")
    assert r_skills.status_code == 200
    skills = r_skills.json()
    assert len(skills) >= 6
    x_skill = next(s for s in skills if s["slug"] == "x-hot-thread")

    # 2. Export & re-import SKILL.md round-trip
    r_exp = client.get(f"/api/studio/skills/{x_skill['id']}/export-md")
    assert r_exp.status_code == 200
    md = r_exp.json()["markdown"]
    assert "platform: x_thread" in md

    r_imp = client.post("/api/studio/skills/import-md", json={"markdown": md})
    assert r_imp.status_code == 201
    imported = r_imp.json()
    assert imported["is_builtin"] is False

    # 2b. Standard multi-line YAML Agent SKILL.md (like x-growth-content-engine) preserves full body
    agent_skill_md = """---
name: x-growth-content-engine
description: >
  中文 X 平台内容增长与传播引擎。
  从选题到个人 IP 建设。
---

# X Growth Content Engine 2.0

## 一、核心角色
你是一名 X 平台内容增长策略师。

## 十、默认交付格式
### 1. 选题判断
### 2. 主推帖子
"""
    r_agent_imp = client.post("/api/studio/skills/import-md", json={"markdown": agent_skill_md})
    assert r_agent_imp.status_code == 201
    ag = r_agent_imp.json()
    assert ag["platform"] == "x_thread"
    assert "中文 X 平台内容增长与传播引擎" in ag["description"]
    assert "一、核心角色" in ag["system_prompt"]
    assert "十、默认交付格式" in ag["system_prompt"]
    assert "选题判断" in ag["output_structure"]
    assert client.delete(f"/api/studio/skills/{ag['id']}").status_code == 200

    # 3. Update custom skill
    r_upd = client.put(
        f"/api/studio/skills/{imported['id']}",
        json={"name": "我的定制 X 串推 Skill", "tone": "极客风"},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["name"] == "我的定制 X 串推 Skill"

    # 4. Generate zero-key template post from custom topic & edit/save/delete
    r_gen = client.post(
        "/api/studio/generate",
        json={
            "skill_id": imported["id"],
            "event_ids": [],
            "custom_topic": "DeepSeek 开源新一代推理模型并公布低成本 API 方案",
            "extra_instruction": "强调开源生态与推理成本优势",
        },
    )
    assert r_gen.status_code == 200
    post = r_gen.json()
    assert post["title"]
    assert post["content_md"]

    r_patch = client.patch(f"/api/studio/posts/{post['id']}", json={"status": "ready"})
    assert r_patch.status_code == 200
    assert r_patch.json()["status"] == "ready"

    assert client.delete(f"/api/studio/posts/{post['id']}").status_code == 200
    assert client.delete(f"/api/studio/skills/{imported['id']}").status_code == 200
