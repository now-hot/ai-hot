from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, utc_now


def _uuid() -> str:
    return str(uuid.uuid4())


class AdminAccount(Base):
    __tablename__ = "admin_accounts"

    username: Mapped[str] = mapped_column(String(32), primary_key=True)
    password_salt: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(64))


class AdminSession(Base):
    __tablename__ = "admin_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(ForeignKey("admin_accounts.username", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class MuseResource(Base):
    """One canonical URL. Unreviewed suggestions never enter public projections."""

    __tablename__ = "muse_resources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    url: Mapped[str] = mapped_column(String(640), unique=True)
    kind: Mapped[str] = mapped_column(String(24), index=True)
    title: Mapped[str] = mapped_column(String(96))
    summary: Mapped[str] = mapped_column(String(420))
    tags: Mapped[list] = mapped_column(JSON, default=list)
    guidance: Mapped[str] = mapped_column(Text, default="")
    prompt: Mapped[str] = mapped_column(Text, default="")
    # Editorial provenance and ingestion channel are independent.
    origin: Mapped[str] = mapped_column(String(24), default="community")
    channel: Mapped[str] = mapped_column(String(24), default="reader")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    report: Mapped[str | None] = mapped_column(String(24))
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    # Only the collector writes these fields. An observation is not an endorsement.
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stars: Mapped[int | None] = mapped_column(Integer)
    star_history: Mapped[dict] = mapped_column(JSON, default=dict)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class MuseSubscriber(Base):
    __tablename__ = "muse_subscribers"

    chat_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kinds: Mapped[list] = mapped_column(JSON)
    notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    # rss | github_release | huggingface_models | huggingface_papers | arxiv | hackernews | webpage
    source_type: Mapped[str] = mapped_column(String(40), index=True)
    url: Mapped[str] = mapped_column(String(1024))
    # official | opensource | media | community | research
    group_name: Mapped[str] = mapped_column(String(40), default="media")
    # news | discourse (community opinions, discussions, reviews)
    content_kind: Mapped[str] = mapped_column(String(24), default="news")
    # Source pack identifier (clawfeed-inspired thematic pack)
    pack_slug: Mapped[str] = mapped_column(String(64), default="media-research", index=True)
    # official | code | media | community | paper
    credibility_tier: Mapped[str] = mapped_column(String(32), default="media")
    default_category: Mapped[str] = mapped_column(String(64), default="industry")
    language: Mapped[str] = mapped_column(String(16), default="en")
    priority: Mapped[int] = mapped_column(Integer, default=50)
    poll_interval_minutes: Mapped[int] = mapped_column(Integer, default=20)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)

    # Conditional GET & health tracking
    etag: Mapped[str | None] = mapped_column(String(256), nullable=True)
    last_modified: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    total_items: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    items: Mapped[list[RawItem]] = relationship("RawItem", back_populates="source", cascade="all, delete-orphan")
    fetch_runs: Mapped[list[FetchRun]] = relationship("FetchRun", back_populates="source", cascade="all, delete-orphan")


class RawItem(Base):
    __tablename__ = "raw_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    source_id: Mapped[str] = mapped_column(String(36), ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    canonical_url: Mapped[str] = mapped_column(String(1024), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(512))
    title_zh: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Copyright-safe short excerpt (capped <= 600 chars)
    excerpt: Mapped[str] = mapped_column(Text, default="")
    excerpt_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    author: Mapped[str | None] = mapped_column(String(160), nullable=True)
    language: Mapped[str] = mapped_column(String(16), default="en")
    # news | discourse
    content_kind: Mapped[str] = mapped_column(String(24), default="news", index=True)
    discussion_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    category: Mapped[str] = mapped_column(String(64), default="industry", index=True)
    entities_json: Mapped[list] = mapped_column(JSON, default=list)
    tags_json: Mapped[list] = mapped_column(JSON, default=list)
    raw_metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)

    # Three core timestamps for latency observability
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    source: Mapped[Source] = relationship("Source", back_populates="items")
    event_links: Mapped[list[EventItem]] = relationship("EventItem", back_populates="raw_item", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_raw_items_source_published", "source_id", "published_at"),
    )


class Event(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(512))
    title_zh: Mapped[str | None] = mapped_column(String(512), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_zh: Mapped[str | None] = mapped_column(Text, nullable=True)

    # model_release | ai_coding | agent | opensource | research | product | funding | policy | industry
    category: Mapped[str] = mapped_column(String(64), default="industry", index=True)

    # official_confirmed | code_verified | multi_source | community_buzz | unverified
    credibility_status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    # news | discourse
    content_kind: Mapped[str] = mapped_column(String(24), default="news", index=True)
    bookmarked: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    importance_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    heat_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    source_count: Mapped[int] = mapped_column(Integer, default=1)
    item_count: Mapped[int] = mapped_column(Integer, default=1)

    entities_json: Mapped[list] = mapped_column(JSON, default=list)
    tags_json: Mapped[list] = mapped_column(JSON, default=list)
    primary_url: Mapped[str] = mapped_column(String(1024), default="")

    # Structured AI analysis separated strictly from raw facts
    # { core_change, industry_impact, developer_impact, watch_next, model_used }
    ai_analysis_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Zero-key deep structured Chinese briefing, extracted full-article facts, repo intel & multi-stance opinions
    deep_brief_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Article-grade structured long-form deep explainer (sections, TOC, citations, reading_minutes, markdown)
    deep_article_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    item_links: Mapped[list[EventItem]] = relationship(
        "EventItem",
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="EventItem.added_at.asc()",
    )


class EventItem(Base):
    __tablename__ = "event_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(String(36), ForeignKey("events.id", ondelete="CASCADE"), index=True)
    raw_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("raw_items.id", ondelete="CASCADE"), index=True)
    # official | code | media | community | paper
    role: Mapped[str] = mapped_column(String(32), default="media")
    similarity_score: Mapped[float] = mapped_column(Float, default=1.0)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    event: Mapped[Event] = relationship("Event", back_populates="item_links")
    raw_item: Mapped[RawItem] = relationship("RawItem", back_populates="event_links")

    __table_args__ = (
        UniqueConstraint("event_id", "raw_item_id", name="uq_event_item"),
    )


class EventNote(Base):
    __tablename__ = "event_notes"

    event_id: Mapped[str] = mapped_column(String(36), ForeignKey("events.id", ondelete="CASCADE"), primary_key=True)
    my_reflection: Mapped[str] = mapped_column(Text, default="")
    selected_fact_indices: Mapped[list] = mapped_column(JSON, default=list)
    selected_quote_keys: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class DailyEdition(Base):
    __tablename__ = "daily_editions"

    edition_date: Mapped[date] = mapped_column(Date, primary_key=True)
    markdown: Mapped[str] = mapped_column(Text)
    event_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Digest(Base):
    __tablename__ = "digests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    digest_date: Mapped[str] = mapped_column(String(16), index=True)  # YYYY-MM-DD
    period_type: Mapped[str] = mapped_column(String(24), default="daily")  # 4h | daily | weekly
    window_hours: Mapped[int] = mapped_column(Integer, default=24)
    title: Mapped[str] = mapped_column(String(256))
    markdown_content: Mapped[str] = mapped_column(Text)
    event_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    event_count: Mapped[int] = mapped_column(Integer, default=0)
    ai_enhanced: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class GleanArchive(Base):
    __tablename__ = "glean_archives"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # digest | event
    target_type: Mapped[str] = mapped_column(String(32), index=True)
    target_key: Mapped[str] = mapped_column(String(160), index=True)
    title: Mapped[str] = mapped_column(String(256))
    request_id: Mapped[str] = mapped_column(String(36))
    document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    document_updated_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(32), default="pending")  # created | updated | failed
    status: Mapped[str] = mapped_column(String(32), default="pending")  # succeeded | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    __table_args__ = (
        UniqueConstraint("target_type", "target_key", name="uq_glean_archive_target"),
    )


class FetchRun(Base):
    __tablename__ = "fetch_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    source_id: Mapped[str] = mapped_column(String(36), ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="running")  # running | ok | not_modified | error
    fetched_count: Mapped[int] = mapped_column(Integer, default=0)
    new_items_count: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    source: Mapped[Source] = relationship("Source", back_populates="fetch_runs")


class ContentSkill(Base):
    __tablename__ = "content_skills"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    # x_thread | wechat | xiaohongshu | short_video | newsletter | custom
    platform: Mapped[str] = mapped_column(String(40), default="x_thread", index=True)
    tone: Mapped[str] = mapped_column(String(120), default="克制专业")
    target_audience: Mapped[str] = mapped_column(String(160), default="AI 从业者与开发者")
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    output_structure: Mapped[str] = mapped_column(Text, default="")
    rules_json: Mapped[dict] = mapped_column(JSON, default=dict)
    example_output: Mapped[str] = mapped_column(Text, default="")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class GeneratedPost(Base):
    __tablename__ = "generated_posts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    skill_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("content_skills.id", ondelete="SET NULL"), nullable=True, index=True
    )
    skill_name: Mapped[str] = mapped_column(String(160), default="")
    platform: Mapped[str] = mapped_column(String(40), default="x_thread", index=True)
    source_event_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    title: Mapped[str] = mapped_column(String(300))
    content_md: Mapped[str] = mapped_column(Text, default="")
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    extra_instruction: Mapped[str] = mapped_column(Text, default="")
    # draft | ready | published | archived
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class MonitoredAccount(Base):
    """Curated watchlist of AI companies, founders, researchers, developers, bloggers, investors & CN creators."""

    __tablename__ = "monitored_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    handle: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(160))
    # company | founder | researcher | developer | blogger | investor | cn_creator
    role: Mapped[str] = mapped_column(String(32), default="blogger", index=True)
    organization: Mapped[str] = mapped_column(String(120), default="")
    domain_tags: Mapped[list] = mapped_column(JSON, default=list)
    bio: Mapped[str] = mapped_column(String(420), default="")
    avatar_url: Mapped[str] = mapped_column(String(640), default="")

    x_handle: Mapped[str] = mapped_column(String(64), default="", index=True)
    bsky_actor: Mapped[str] = mapped_column(String(128), default="")
    rss_url: Mapped[str] = mapped_column(String(1024), default="")
    github_repo: Mapped[str] = mapped_column(String(160), default="")
    entity_aliases: Mapped[list] = mapped_column(JSON, default=list)

    priority: Mapped[int] = mapped_column(Integer, default=80)
    poll_interval_minutes: Mapped[int] = mapped_column(Integer, default=15)
    is_official: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # active | pending | paused | rejected (pending = reader recommendations awaiting admin review)
    status: Mapped[str] = mapped_column(String(24), default="active", index=True)
    recommend_reason: Mapped[str] = mapped_column(String(420), default="")

    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_post_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_posts: Mapped[int] = mapped_column(Integer, default=0)
    connector_state_json: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    propagations: Mapped[list[ExpressPropagation]] = relationship(
        "ExpressPropagation",
        back_populates="account",
        cascade="all, delete-orphan",
    )


class ExpressPost(Base):
    """Canonical first-hand express post deduplicated by (platform, external_post_id) with merged repost propagation."""

    __tablename__ = "express_posts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # x | bluesky | official | github | blog
    platform: Mapped[str] = mapped_column(String(24), default="x", index=True)
    external_post_id: Mapped[str] = mapped_column(String(256), index=True)
    canonical_url: Mapped[str] = mapped_column(String(1024), index=True)

    primary_account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("monitored_accounts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    author_handle: Mapped[str] = mapped_column(String(120), index=True)
    author_name: Mapped[str] = mapped_column(String(160))
    author_role: Mapped[str] = mapped_column(String(32), default="blogger", index=True)
    author_org: Mapped[str] = mapped_column(String(120), default="")
    author_avatar: Mapped[str] = mapped_column(String(640), default="")
    is_official: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    original_text: Mapped[str] = mapped_column(Text, default="")
    translated_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str] = mapped_column(String(16), default="en")
    # native_zh | free_translated | ai_translated | pending
    translation_status: Mapped[str] = mapped_column(String(24), default="pending")

    is_ai_relevant: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    # 10 fine-grained express categories:
    # opinion | research_eval | product_launch | tutorial | safety_policy |
    # new_model | business | enterprise | funding | compute_chip
    express_category: Mapped[str] = mapped_column(String(32), default="opinion", index=True)
    entities_json: Mapped[list] = mapped_column(JSON, default=list)
    tags_json: Mapped[list] = mapped_column(JSON, default=list)

    media_json: Mapped[list] = mapped_column(JSON, default=list)
    quoted_post_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)

    repost_accounts_count: Mapped[int] = mapped_column(Integer, default=0, index=True)
    importance_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    velocity_score: Mapped[float] = mapped_column(Float, default=0.0, index=True)

    event_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("events.id", ondelete="SET NULL"), nullable=True, index=True
    )
    raw_item_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("raw_items.id", ondelete="SET NULL"), nullable=True, index=True
    )

    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)

    propagations: Mapped[list[ExpressPropagation]] = relationship(
        "ExpressPropagation",
        back_populates="post",
        cascade="all, delete-orphan",
        order_by="ExpressPropagation.acted_at.desc()",
    )

    __table_args__ = (
        UniqueConstraint("platform", "external_post_id", name="uq_express_platform_post"),
        Index("ix_express_posts_cat_pub", "express_category", "published_at"),
    )


class ExpressPropagation(Base):
    """Records which monitored account posted, reposted, or quoted an ExpressPost."""

    __tablename__ = "express_propagations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    post_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("express_posts.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("monitored_accounts.id", ondelete="CASCADE"), index=True
    )
    # post | repost | quote
    action_type: Mapped[str] = mapped_column(String(24), default="post")
    acted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    comment_text: Mapped[str] = mapped_column(Text, default="")
    comment_text_zh: Mapped[str | None] = mapped_column(Text, nullable=True)
    action_url: Mapped[str] = mapped_column(String(1024), default="")

    post: Mapped[ExpressPost] = relationship("ExpressPost", back_populates="propagations")
    account: Mapped[MonitoredAccount] = relationship("MonitoredAccount", back_populates="propagations")

    __table_args__ = (
        UniqueConstraint("post_id", "account_id", "action_type", name="uq_express_propagation"),
    )


class DailyBriefSnapshot(Base):
    """Intra-day multi-round 3-layer AI Daily Brief snapshots (morning / afternoon / evening) with diff tracking."""

    __tablename__ = "daily_brief_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    brief_date: Mapped[str] = mapped_column(String(16), index=True)  # YYYY-MM-DD (UTC+8)
    # morning (08:00) | afternoon (16:00) | evening (21:00)
    round_slot: Mapped[str] = mapped_column(String(24), index=True)
    round_label: Mapped[str] = mapped_column(String(64))
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    event_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    express_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    added_count: Mapped[int] = mapped_column(Integer, default=0)
    total_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    __table_args__ = (
        UniqueConstraint("brief_date", "round_slot", name="uq_daily_brief_date_slot"),
    )
