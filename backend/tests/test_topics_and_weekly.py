from __future__ import annotations

from datetime import date, timedelta

from app.config import settings
from app.database import utc_now
from app.models import DailyBriefSnapshot, Event, EventItem, ExpressPost, MonitoredAccount, RawItem, Source
from app.pipeline.intraday_brief import get_brief_selected_event_ids


def _seed_topic_and_weekly_fixtures(db, tag: str) -> dict[str, str]:
    now = utc_now()
    src = Source(
        slug=f"anthropic-news-{tag}",
        name="Anthropic News",
        source_type="official",
        group_name="official",
        url=f"https://www.anthropic.com/news/{tag}",
        content_kind="news",
        default_category="ai_coding",
        priority=98,
    )
    repo_src = Source(
        slug=f"gh-claude-code-{tag}",
        name="GitHub anthropics/claude-code",
        source_type="github_release",
        group_name="official",
        url=f"https://api.github.com/repos/anthropics/claude-code/releases/{tag}",
        content_kind="news",
        default_category="opensource",
        priority=95,
    )
    db.add_all([src, repo_src])
    db.flush()

    ev1 = Event(
        slug=f"claude-code-subagents-weekly-{tag}",
        title="Anthropic ships Claude Code autonomous subagents and MCP v2",
        title_zh="Anthropic 正式发布 Claude Code 自主 Subagent 与 MCP v2 协议",
        summary="Claude Code adds parallel subagents with 42% faster repo editing on SWE-bench.",
        summary_zh="Anthropic 宣布 Claude Code 新增并行子代理与 MCP v2，SWE-bench 效率提升 42%。",
        category="ai_coding",
        content_kind="news",
        credibility_status="official_confirmed",
        importance_score=92.0,
        heat_score=89.0,
        source_count=3,
        item_count=3,
        primary_url=f"https://www.anthropic.com/news/claude-code-subagents-{tag}",
        entities_json=["Anthropic", "Claude Code", "MCP"],
        bookmarked=True,
        is_read=True,
        first_seen_at=now - timedelta(hours=6),
        last_activity_at=now - timedelta(hours=2),
    )
    ev2 = Event(
        slug=f"vllm-fp4-blackwell-{tag}",
        title="vLLM 0.9 adds native Blackwell NVFP4 kernels",
        title_zh="vLLM 0.9 发布原生 Blackwell NVFP4 推理加速内核",
        summary="Open-source inference throughput improves 2.1x on NVIDIA B200 clusters.",
        summary_zh="开源推理引擎 vLLM 0.9 支持 NVIDIA B200 原生 NVFP4，吞吐提升 2.1 倍。",
        category="opensource",
        content_kind="news",
        credibility_status="code_verified",
        importance_score=86.0,
        heat_score=83.0,
        source_count=2,
        item_count=2,
        primary_url=f"https://github.com/vllm-project/vllm/releases/tag/v0.9.0-{tag}",
        entities_json=["vLLM", "NVIDIA", "Blackwell"],
        first_seen_at=now - timedelta(days=1),
        last_activity_at=now - timedelta(hours=5),
    )
    ev_noise = Event(
        slug=f"spam-monetize-{tag}",
        title="AI 代充引流日入 5000 变现课扫码领取",
        title_zh="AI 代充引流日入 5000 变现课扫码领取",
        summary="限时抢购变现课",
        summary_zh="限时抢购变现课",
        category="industry",
        content_kind="news",
        credibility_status="unverified",
        importance_score=99.0,
        heat_score=99.0,
        source_count=1,
        item_count=1,
        primary_url=f"https://example.com/spam-{tag}",
        entities_json=["Anthropic"],
        first_seen_at=now - timedelta(hours=1),
        last_activity_at=now - timedelta(hours=1),
    )
    db.add_all([ev1, ev2, ev_noise])
    db.flush()

    ri1 = RawItem(
        source_id=src.id,
        external_id=f"anth-cc-1-{tag}",
        canonical_url=f"https://www.anthropic.com/news/claude-code-subagents-{tag}",
        title=ev1.title,
        title_zh=ev1.title_zh,
        excerpt=ev1.summary,
        excerpt_zh=ev1.summary_zh,
        category="ai_coding",
        entities_json=["Anthropic", "Claude Code", "MCP"],
        raw_metrics_json={"repo": "anthropics/claude-code", "stars": 28400},
        content_hash=f"hash-anth-cc-1-{tag}",
        published_at=now - timedelta(hours=2),
    )
    ri2 = RawItem(
        source_id=repo_src.id,
        external_id=f"vllm-09-{tag}",
        canonical_url=f"https://github.com/vllm-project/vllm/releases/tag/v0.9.0-{tag}",
        title=ev2.title,
        title_zh=ev2.title_zh,
        excerpt=ev2.summary,
        excerpt_zh=ev2.summary_zh,
        category="opensource",
        entities_json=["vLLM", "NVIDIA", "Blackwell"],
        raw_metrics_json={"repo": "vllm-project/vllm", "stars": 49000},
        content_hash=f"hash-vllm-09-{tag}",
        published_at=now - timedelta(hours=5),
    )
    db.add_all([ri1, ri2])
    db.flush()
    db.add_all(
        [
            EventItem(event_id=ev1.id, raw_item_id=ri1.id, role="official"),
            EventItem(event_id=ev2.id, raw_item_id=ri2.id, role="official"),
        ]
    )

    acct = MonitoredAccount(
        handle=f"AnthropicAI_{tag}",
        display_name="Anthropic",
        role="company",
        organization="Anthropic",
        is_official=True,
        status="active",
        priority=98,
    )
    db.add(acct)
    db.flush()

    ep = ExpressPost(
        platform="x",
        external_post_id=f"2133000000000000001-{tag}",
        canonical_url=f"https://x.com/AnthropicAI/status/2133000000000000001-{tag}",
        primary_account_id=acct.id,
        author_handle="AnthropicAI",
        author_name="Anthropic",
        author_role="company",
        author_org="Anthropic",
        is_official=True,
        original_text="Introducing autonomous subagents in Claude Code + MCP v2.",
        translated_text="正式推出 Claude Code 自主子代理与 MCP v2 支持。",
        language="en",
        translation_status="free_translated",
        is_ai_relevant=True,
        express_category="product_launch",
        entities_json=["Anthropic", "Claude Code", "MCP"],
        repost_accounts_count=4,
        importance_score=91.0,
        velocity_score=84.0,
        event_id=ev1.id,
        published_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=1),
    )
    db.add(ep)
    db.commit()
    return {"ev1_id": ev1.id, "ev2_id": ev2.id, "spam_id": ev_noise.id, "ep_id": ep.id}


def test_topics_directory_and_longitudinal_dossier(client, db_session, monkeypatch):
    ids = _seed_topic_and_weekly_fixtures(db_session, "topics1")
    monkeypatch.setattr(settings, "aihot_public_mode", True)

    # 1. Directory includes 6 curated tracks + entity express/insight counts
    r_dir = client.get("/api/topics?days=30")
    assert r_dir.status_code == 200
    dir_data = r_dir.json()
    assert len(dir_data["tracks"]) == 6
    agent_track = next(t for t in dir_data["tracks"] if t["slug"] == "agent-coding")
    assert agent_track["event_count"] >= 1
    assert agent_track["express_count"] >= 1
    assert len(agent_track["sparkline"]) == 14

    # 2. Curated track dossier links events, express, insights, repos, milestones and filters noise
    r_track = client.get("/api/topics/agent-coding?days=60")
    assert r_track.status_code == 200
    track_data = r_track.json()
    assert track_data["kind"] == "track"
    assert track_data["stats"]["verified_events"] >= 1
    assert track_data["stats"]["express_count"] >= 1
    assert any(ev["id"] == ids["ev1_id"] for ev in track_data["events"])
    assert all(ev["id"] != ids["spam_id"] for ev in track_data["events"])
    assert any(r["repo"] == "anthropics/claude-code" for r in track_data["repos"])
    assert len(track_data["insights"]) >= 1
    assert len(track_data["studio_brief_items"]) >= 1
    # Guest redaction enforced on public endpoint
    ev1_card = next(ev for ev in track_data["events"] if ev["id"] == ids["ev1_id"])
    assert ev1_card["bookmarked"] is False
    assert ev1_card["is_read"] is False

    # 3. Entity dossier works via the exact same endpoint
    r_ent = client.get("/api/topics/Anthropic?days=60")
    assert r_ent.status_code == 200
    ent_data = r_ent.json()
    assert ent_data["kind"] == "entity"
    assert ent_data["slug"] == "Anthropic"
    assert any(ev["id"] == ids["ev1_id"] for ev in ent_data["events"])
    assert all(ev["id"] != ids["spam_id"] for ev in ent_data["events"])
    assert any(ep["id"] == ids["ep_id"] for ep in ent_data["express_posts"])


def test_thematic_weekly_brief_and_snapshot_isolation(client, db_session, monkeypatch):
    ids = _seed_topic_and_weekly_fixtures(db_session, "weekly1")
    monkeypatch.setattr(settings, "aihot_public_mode", True)

    res = client.get("/api/editions/weekly")
    assert res.status_code == 200
    data = res.json()
    assert data["active_week"].startswith("20")
    assert len(data["available_weeks"]) == 6

    weekly = data["weekly"]
    assert weekly["stats"]["verified_count"] >= 2
    assert len(weekly["headlines"]) >= 2
    assert all(h["event_id"] != ids["spam_id"] for h in weekly["headlines"])
    assert len(weekly["themes"]) >= 2
    theme_slugs = {t["slug"] for t in weekly["themes"]}
    assert "agent-coding" in theme_slugs
    assert len(weekly["top_express"]) >= 1
    assert len(weekly["deep_insights"]) >= 1
    assert "# AI HOT 主题周报" in weekly["markdown"]
    assert "/topics/agent-coding" in weekly["markdown"]

    # Verify weekly snapshot was persisted and does not pollute daily brief badge IDs
    snap = (
        db_session.query(DailyBriefSnapshot)
        .filter(
            DailyBriefSnapshot.brief_date == data["active_week"],
            DailyBriefSnapshot.round_slot == "weekly",
        )
        .one_or_none()
    )
    assert snap is not None
    assert snap.total_count >= 2
    assert get_brief_selected_event_ids(db_session, target_day=date(2020, 1, 1)) == set()
