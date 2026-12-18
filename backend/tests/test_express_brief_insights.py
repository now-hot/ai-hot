from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.config import settings
from app.crawler.express_collector import sync_raw_items_into_express
from app.database import utc_now
from app.models import DailyBriefSnapshot, Event, EventItem, ExpressPost, MonitoredAccount, RawItem, Source
from app.pipeline import intraday_brief
from app.pipeline.express_classifier import (
    classify_express_category,
    upsert_express_post_and_propagation,
)
from app.seed_express_accounts import ACCOUNT_ROLE_LABELS, seed_monitored_accounts


def test_monitored_accounts_seed_and_10_categories(db_session):
    seed_monitored_accounts(db_session)
    accounts = db_session.scalars(select(MonitoredAccount).where(MonitoredAccount.status == "active")).all()
    assert len(accounts) >= 80
    roles_present = {a.role for a in accounts}
    assert roles_present == set(ACCOUNT_ROLE_LABELS.keys())

    assert classify_express_category("Introducing Claude 4.5 open-weight checkpoint", is_official=True) == "new_model"
    assert classify_express_category("NVIDIA GB200 NVL72 cluster HBM3e CUDA throughput") == "compute_chip"
    assert classify_express_category("Startup raises $120M Series B at $1.5B valuation") == "funding"
    assert classify_express_category("Step-by-step tutorial and cookbook to setup CLAUDE.md workflow") == "tutorial"
    assert classify_express_category("EU AI Act safety alignment and copyright lawsuit update") == "safety_policy"
    assert classify_express_category("arXiv paper ablation on SWE-bench and GPQA benchmark") == "research_eval"


def test_repost_deduplication_and_multi_account_propagation(client, db_session):
    seed_monitored_accounts(db_session)
    linoy = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "linoy_tsaban"))
    hf = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "huggingface"))
    merve = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "mervenoyann"))
    simon = db_session.scalar(select(MonitoredAccount).where(MonitoredAccount.handle == "simonw"))
    assert linoy and hf and merve and simon

    now = utc_now()
    tweet_id = "2132907661876142081"
    url = f"https://x.com/linoy_tsaban/status/{tweet_id}"
    body = "We open-sourced a new multimodal video diffusion benchmark and evaluation suite on Hugging Face!"
    zh = "我们在 Hugging Face 开源了全新的多模态视频扩散评测基准套件！"

    # 1. Original post by Linoy
    post1, created1 = upsert_express_post_and_propagation(
        db_session,
        platform="x",
        external_post_id=tweet_id,
        canonical_url=url,
        original_text=body,
        translated_text=zh,
        author_handle=linoy.handle,
        author_name=linoy.display_name,
        author_role=linoy.role,
        primary_account=linoy,
        acting_account=linoy,
        action_type="post",
        metrics={"likes": 120, "reposts": 30, "views": 8500},
        published_at=now - timedelta(minutes=45),
    )
    assert created1 is True

    # 2. Reposted by Hugging Face, Merve, and quoted by Simon Willison -> must NOT duplicate ExpressPost!
    for actor, act_type, comment in [
        (hf, "repost", ""),
        (merve, "repost", ""),
        (simon, "quote", "Tested this locally, super clean evaluation setup."),
    ]:
        merged_post, created = upsert_express_post_and_propagation(
            db_session,
            platform="x",
            external_post_id=tweet_id,
            canonical_url=url,
            original_text=body,
            author_handle=linoy.handle,
            author_name=linoy.display_name,
            author_role=linoy.role,
            primary_account=linoy,
            acting_account=actor,
            action_type=act_type,
            comment_text=comment,
            acted_at=now - timedelta(minutes=10),
            metrics={"likes": 460, "reposts": 95, "views": 42000},
            published_at=now - timedelta(minutes=45),
        )
        assert created is False
        assert merged_post.id == post1.id

    db_session.commit()
    assert merged_post.repost_accounts_count == 3
    assert merged_post.metrics_json["likes"] == 460
    assert merged_post.metrics_json["likes_delta"] > 0

    # Merged view returns 1 canonical card with 3 reposters
    res_merged = client.get("/api/express?date=today&merge_reposts=true")
    assert res_merged.status_code == 200
    payload_merged = res_merged.json()
    cards = [p for p in payload_merged["posts"] if p["external_post_id"] == tweet_id]
    assert len(cards) == 1
    assert cards[0]["repost_accounts_count"] == 3
    assert len(cards[0]["reposted_by"]) == 3

    # Unmerged view expands each account's propagation action
    res_unmerged = client.get("/api/express?date=today&merge_reposts=false")
    assert res_unmerged.status_code == 200
    cards_unmerged = [p for p in res_unmerged.json()["posts"] if p["external_post_id"] == tweet_id]
    assert len(cards_unmerged) == 4


def test_live_badges_match_actual_selection_after_evening_cutoff(db_session, monkeypatch):
    now = datetime(2026, 12, 16, 14, 12, tzinfo=timezone.utc)  # 22:12 CST
    day = now.astimezone(intraday_brief.CST).date()
    monkeypatch.setattr(intraday_brief, "utc_now", lambda: now)
    archived = Event(slug="evening", title="晚间定版", category="industry",
                     last_activity_at=now - timedelta(hours=2))
    db_session.add(archived)
    db_session.commit()
    snapshots = intraday_brief.ensure_intraday_snapshots(db_session)
    assert [s.event_ids_json for s in snapshots] == [[archived.id]]

    # Include one storyline and more candidates than the quick scan can retain.
    events = [
        Event(slug=f"live-{i}", title=f"晚间快讯 {i}", importance_score=99 - i,
              category="agent" if 3 <= i < 7 else "product", last_activity_at=now - timedelta(hours=1))
        for i in range(60)
    ]
    db_session.add_all(events)
    db_session.commit()
    live = intraday_brief.build_round_brief_payload(
        db_session, target_day=day, end_hour_cst=24, round_slot="live", round_label="实时更新版",
        prev_event_ids={archived.id}, now=now,
    )
    assert live["stats"]["storyline_count"] == 1
    assert live["event_ids"] == [e.id for e in events[:52]]
    assert intraday_brief.get_brief_selected_event_ids(db_session) == {archived.id, *live["event_ids"]}
    assert intraday_brief.get_brief_selected_event_ids(db_session, target_day=day) == {archived.id}
    assert db_session.scalars(select(DailyBriefSnapshot.event_ids_json)).all() == [[archived.id]]


def test_express_brief_insights_three_stage_linkage_and_qa(client, db_session):
    seed_monitored_accounts(db_session)
    now = utc_now()

    src = db_session.scalar(select(Source).where(Source.slug == "anthropic-news")) or db_session.scalar(
        select(Source).where(Source.credibility_tier == "official")
    )
    ev = Event(
        slug=f"anthropic-scaling-agents-{uuid4().hex[:6]}",
        title="Anthropic publishes internal Scaling Agents engineering report",
        title_zh="Anthropic 发布内部大规模 Agent 协作扩展工程报告",
        summary="Anthropic shared how 50+ internal coding and research agents cut cycle time by 42% with MCP guardrails.",
        summary_zh="Anthropic 披露内部 50+ 编程与研究 Agent 协作经验，借助 MCP 权限护栏将交付周期缩短 42%。",
        category="agent",
        content_kind="news",
        credibility_status="official_confirmed",
        importance_score=91.0,
        heat_score=86.0,
        source_count=2,
        item_count=2,
        entities_json=["Anthropic", "Claude", "MCP"],
        primary_url="https://www.anthropic.com/research/scaling-agents",
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=1),
    )
    db_session.add(ev)
    db_session.flush()

    ri = RawItem(
        source_id=src.id,
        canonical_url="https://www.anthropic.com/research/scaling-agents",
        title=ev.title,
        title_zh=ev.title_zh,
        excerpt=ev.summary,
        excerpt_zh=ev.summary_zh,
        language="en",
        content_kind="news",
        category="agent",
        entities_json=["Anthropic", "Claude", "MCP"],
        content_hash=uuid4().hex,
        published_at=now - timedelta(hours=1, minutes=30),
        first_seen_at=now - timedelta(hours=1),
    )
    db_session.add(ri)
    db_session.flush()
    db_session.add(EventItem(event_id=ev.id, raw_item_id=ri.id, role="official"))
    db_session.commit()

    # Project RawItems into ExpressPost -> links to AnthropicAI account & Event!
    proj = sync_raw_items_into_express(db_session, lookback_days=3)
    assert proj["new_posts"] >= 1

    # Stage 2: Intra-day 3-Layer AI Daily Brief includes the event and links back to ExpressPost!
    r_brief = client.get("/api/editions/intraday")
    assert r_brief.status_code == 200
    brief_data = r_brief.json()["brief"]
    assert brief_data["stats"]["retained_count"] >= 1
    assert len(brief_data["headlines"]) >= 1
    top_headline = next((h for h in brief_data["headlines"] if h["event_id"] == ev.id), None)
    assert top_headline is not None
    assert top_headline["express_post_id"] is not None
    assert "42%" in " ".join(top_headline["hard_signals"])

    # Stage 1: Express card now shows `in_daily_brief=True` and `has_deep_article=True`!
    r_exp = client.get("/api/express?q=Anthropic")
    assert r_exp.status_code == 200
    exp_posts = r_exp.json()["posts"]
    linked_card = next((p for p in exp_posts if p["event_id"] == ev.id), None)
    assert linked_card is not None
    assert linked_card["in_daily_brief"] is True
    assert linked_card["has_deep_article"] is True

    # Express Q&A returns cited synthesis referencing Anthropic
    r_ask = client.post("/api/express/ask", json={"question": "Anthropic Agent 报告讲了什么？", "date": "today"})
    assert r_ask.status_code == 200
    ask_json = r_ask.json()
    assert len(ask_json["citations"]) >= 1
    assert "Anthropic" in ask_json["answer_md"]

    # Stage 3: Deep Read Article (`/api/insights/{event_id}`) returns 5 sections, key numbers, sources & Express citations!
    r_ins_list = client.get("/api/insights")
    assert r_ins_list.status_code == 200
    assert any(item["event_id"] == ev.id for item in r_ins_list.json()["items"])

    r_ins = client.get(f"/api/insights/{ev.id}")
    assert r_ins.status_code == 200
    detail = r_ins.json()
    assert detail["in_daily_brief"] is True
    article = detail["article"]
    assert len(article["sections"]) >= 2
    assert len(article["toc"]) == len(article["sections"])
    assert len(article["express_refs"]) >= 1
    assert "42%" in article["markdown"]

    # Agent & MCP Express integration
    r_agent = client.get("/api/v1/agent/express?q=Anthropic")
    assert r_agent.status_code == 200
    assert "Anthropic" in r_agent.text

    r_mcp = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {"name": "get_ai_express", "arguments": {"query": "Anthropic", "hours": 48, "limit": 5}},
        },
    )
    assert r_mcp.status_code == 200
    assert r_mcp.json()["result"]["isError"] is False
    assert r_mcp.json()["result"]["structuredContent"]["count"] >= 1


def test_public_mode_express_and_insights_security_boundaries(client, db_session, monkeypatch):
    seed_monitored_accounts(db_session)
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "aihot_admin_origin", "")

    # Public reads & bounded public recommendations / Q&A succeed
    assert client.get("/api/express").status_code == 200
    assert client.get("/api/express/accounts").status_code == 200
    assert client.get("/api/editions/intraday").status_code == 200
    assert client.get("/api/insights").status_code == 200
    assert client.get("/api/v1/agent/express").status_code == 200
    assert client.post("/api/express/ask", json={"question": "今天大家在聊什么？"}).status_code == 200

    rec = client.post(
        "/api/express/recommendations",
        json={"handle": "new_ai_researcher_99", "display_name": "New Researcher", "role": "researcher", "reason": "Great papers"},
    )
    assert rec.status_code == 202
    # Pending recommendations must NOT appear in public active directory
    pub_handles = {a["handle"] for a in client.get("/api/express/accounts?status=all").json()["accounts"]}
    assert "new_ai_researcher_99" not in pub_handles

    # Admin-only mutating endpoints must reject anonymous public requests with 401
    assert client.post("/api/express/fetch").status_code == 401
    assert client.post("/api/express/accounts", json={"handle": "evil_acct", "display_name": "Evil"}).status_code == 401
    assert client.post("/api/express/accounts/batch", json={"accounts": [{"handle": "evil2", "display_name": "E2"}]}).status_code == 401
    assert client.post("/api/express/ingest", json={"items": []}).status_code == 401
    assert client.post("/api/insights/demo/generate").status_code == 401
