from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    source_type: str
    url: str
    group_name: str
    content_kind: str = "news"
    pack_slug: str = "media-research"
    credibility_tier: str
    default_category: str
    language: str
    priority: int
    poll_interval_minutes: int
    enabled: bool
    config_json: dict[str, Any] = Field(default_factory=dict)
    last_fetched_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    total_items: int = 0


class SourceCreate(BaseModel):
    slug: str = Field(..., min_length=2, max_length=120)
    name: str = Field(..., min_length=1, max_length=160)
    source_type: str = Field(
        ...,
        pattern="^(rss|official|openrouter_models|rsshub_bridge|x_rankings|github_release|github_trending|huggingface_models|huggingface_papers|arxiv|hackernews|lobsters|devto|webpage|reddit|bluesky|mastodon|v2ex|juejin|youtube|podcast)$",
    )
    url: str = Field(..., min_length=8, max_length=1024)
    group_name: str = Field(default="media")
    content_kind: str = Field(default="news", pattern="^(news|discourse)$")
    pack_slug: str = Field(default="media-research")
    credibility_tier: str = Field(default="media")
    default_category: str = Field(default="industry")
    language: str = Field(default="en")
    priority: int = Field(default=50, ge=1, le=100)
    poll_interval_minutes: int = Field(default=20, ge=2, le=1440)
    enabled: bool = True
    profile: str | None = Field(default=None, pattern="^(news|creator|research)$")
    config_json: dict[str, Any] = Field(default_factory=dict)


class SourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    url: str | None = Field(default=None, min_length=8, max_length=1024)
    group_name: str | None = None
    credibility_tier: str | None = None
    default_category: str | None = None
    priority: int | None = Field(default=None, ge=1, le=100)
    poll_interval_minutes: int | None = Field(default=None, ge=2, le=1440)
    enabled: bool | None = None
    profile: str | None = Field(default=None, pattern="^(news|creator|research)$")
    config_json: dict[str, Any] | None = None


class EditorialQuotaOut(BaseModel):
    max_per_source: int
    max_per_category: int
    max_x_share: float


class EditorialQuotaUpdate(BaseModel):
    max_per_source: int = Field(default=3, ge=1, le=20)
    max_per_category: int = Field(default=4, ge=1, le=30)
    max_x_share: float = Field(default=0.35, ge=0.0, le=1.0)


class RawItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_id: str
    source_name: str = ""
    source_slug: str = ""
    credibility_tier: str = "media"
    canonical_url: str
    title: str
    title_zh: str | None = None
    excerpt: str
    excerpt_zh: str | None = None
    author: str | None = None
    language: str
    content_kind: str = "news"
    discussion_url: str | None = None
    category: str
    entities_json: list[str] = Field(default_factory=list)
    tags_json: list[str] = Field(default_factory=list)
    raw_metrics_json: dict[str, Any] = Field(default_factory=dict)
    published_at: datetime
    first_seen_at: datetime
    processed_at: datetime | None = None


class EventTimelineItemOut(BaseModel):
    progress: str | None = None
    role: str
    similarity_score: float
    added_at: datetime
    item: RawItemOut


class EventCardOut(BaseModel):
    selection_reason: str | None = None
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    title: str
    title_zh: str | None = None
    summary: str
    summary_zh: str | None = None
    category: str
    content_kind: str = "news"
    credibility_status: str
    bookmarked: bool = False
    is_read: bool = False
    importance_score: float
    heat_score: float
    source_count: int
    item_count: int
    entities_json: list[str] = Field(default_factory=list)
    tags_json: list[str] = Field(default_factory=list)
    primary_url: str
    ai_analysis_json: dict[str, Any] | None = None
    ai_processed_at: datetime | None = None
    deep_brief_json: dict[str, Any] | None = None
    deep_article_json: dict[str, Any] | None = None
    first_seen_at: datetime
    last_activity_at: datetime
    source_names: list[str] = Field(default_factory=list)
    discussion_count: int = 0
    has_repo_intel: bool = False
    has_deep_article: bool = False


class EventNoteIn(BaseModel):
    my_reflection: str = Field(default="", max_length=4000)
    selected_fact_indices: list[int] = Field(default_factory=list, max_length=20)
    selected_quote_keys: list[str] = Field(default_factory=list, max_length=20)


class EventNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    my_reflection: str = ""
    selected_fact_indices: list[int] = Field(default_factory=list)
    selected_quote_keys: list[str] = Field(default_factory=list)
    updated_at: datetime


class LinkedPostSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    platform: str
    skill_name: str = ""
    status: str = "draft"
    updated_at: datetime


class EventDetailOut(EventCardOut):
    timeline: list[EventTimelineItemOut] = Field(default_factory=list)
    related_discussions: list[RawItemOut] = Field(default_factory=list)
    related_events: list[EventCardOut] = Field(default_factory=list)
    related_repos: list[dict[str, Any]] = Field(default_factory=list)
    prior_context: list[dict[str, Any]] = Field(default_factory=list)
    profile_view: dict[str, Any] | None = None
    glean_archive: dict[str, Any] | None = None
    user_note: EventNoteOut | None = None
    linked_posts: list[LinkedPostSummary] = Field(default_factory=list)


class EventStateUpdate(BaseModel):
    bookmarked: bool | None = None
    is_read: bool | None = None


class RadarOverviewOut(BaseModel):
    stats: dict[str, Any]
    top_events: list[EventCardOut]
    rising_events: list[EventCardOut]
    hot_discussions: list[RawItemOut] = Field(default_factory=list)
    hot_entities: list[dict[str, Any]]
    ai_enabled: bool


class DigestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    digest_date: str
    period_type: str = "daily"
    window_hours: int
    title: str
    markdown_content: str
    event_count: int
    ai_enhanced: bool
    created_at: datetime
    glean_archive: dict[str, Any] | None = None


class DigestGenerateRequest(BaseModel):
    period_type: str = Field(default="daily", pattern="^(4h|daily|weekly)$")
    window_hours: int = Field(default=24, ge=4, le=168)
    limit: int = Field(default=12, ge=3, le=30)
    use_ai: bool = True
    profile: str = Field(default="news", pattern="^(news|creator|research)$")


class AiSettingsOut(BaseModel):
    enabled: bool
    provider_preset: str
    base_url: str
    model: str
    has_api_key: bool
    api_key_preview: str = ""
    auto_analyze_on_fetch: bool = False
    max_events_per_cycle: int = 5
    daily_request_limit: int = 50
    today_requests: int = 0
    today_failures: int = 0
    total_requests: int = 0
    paid_fallback_enabled: bool = False


class AiSettingsUpdate(BaseModel):
    enabled: bool = False
    provider_preset: str = "deepseek"
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    api_key: str | None = None
    clear_api_key: bool = False
    auto_analyze_on_fetch: bool = False
    max_events_per_cycle: int = Field(default=5, ge=1, le=50)
    daily_request_limit: int = Field(default=50, ge=0, le=1_000_000)


class EventMergeRequest(BaseModel):
    target_event_id: str = Field(..., min_length=2)
    source_event_id: str = Field(..., min_length=2)


class GleanSettingsOut(BaseModel):
    enabled: bool
    base_url: str
    has_write_token: bool
    token_preview: str = ""
    mcp_server_url_hint: str
    mcp_requires_token: bool


class GleanSettingsUpdate(BaseModel):
    enabled: bool = False
    base_url: str = ""
    write_token: str | None = None
    clear_write_token: bool = False


class FetchTriggerResult(BaseModel):
    sources_processed: int
    fetched_items: int
    new_items: int
    events_created_or_updated: int
    errors: list[dict[str, str]] = Field(default_factory=list)


class ContentSkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    description: str = ""
    platform: str = "x_thread"
    tone: str = "克制专业"
    target_audience: str = "AI 从业者与开发者"
    system_prompt: str = ""
    output_structure: str = ""
    rules_json: dict[str, Any] = Field(default_factory=dict)
    example_output: str = ""
    editorial_guide: str = ""
    is_builtin: bool = False
    enabled: bool = True
    usage_count: int = 0
    created_at: datetime
    updated_at: datetime


class ContentSkillCreate(BaseModel):
    slug: str | None = Field(default=None, max_length=120)
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=600)
    platform: str = Field(default="x_thread", pattern="^(x_thread|x_post|wechat|toutiao|xiaohongshu|short_video|newsletter|custom)$")
    tone: str = Field(default="克制专业", max_length=120)
    target_audience: str = Field(default="AI 从业者与开发者", max_length=160)
    system_prompt: str = Field(..., min_length=5)
    output_structure: str = Field(default="")
    rules_json: dict[str, Any] = Field(default_factory=dict)
    example_output: str = Field(default="")
    enabled: bool = True


class ContentSkillUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    platform: str | None = Field(default=None, pattern="^(x_thread|x_post|wechat|toutiao|xiaohongshu|short_video|newsletter|custom)$")
    tone: str | None = None
    target_audience: str | None = None
    system_prompt: str | None = None
    output_structure: str | None = None
    rules_json: dict[str, Any] | None = None
    example_output: str | None = None
    enabled: bool | None = None


class SkillImportMarkdownRequest(BaseModel):
    markdown: str = Field(..., min_length=10)
    references: list[dict[str, str]] = Field(default_factory=list)


class PostWritingInputs(BaseModel):
    skill_id: str = Field(..., min_length=1)
    writing_style: str = Field(default="", max_length=600)
    selected_facts: list[str] = Field(default_factory=list, max_length=12)
    selected_quotes: list[dict[str, Any]] = Field(default_factory=list, max_length=8)
    my_reflection: str = Field(default="", max_length=2500)


class GeneratePostRequest(PostWritingInputs):
    template_only: bool = False
    require_ai: bool = False
    auto_select: bool = False
    event_ids: list[str] = Field(default_factory=list)
    selected_fact_event_ids: list[str] = Field(default_factory=list, max_length=12)
    material_urls: list[str] = Field(default_factory=list, max_length=12)
    custom_topic: str = Field(default="", max_length=12000)
    extra_instruction: str = Field(default="", max_length=1200)


class PostSelection(BaseModel):
    start: int = Field(ge=0, strict=True, description="选区起点，按 Unicode 码点从零计数")
    text: str = Field(min_length=1, max_length=12000, pattern=r"\S")


class PolishPostRequest(PostWritingInputs):
    updated_at: datetime
    adapt_platform: bool = False
    selection: PostSelection | None = None
    extra_instruction: str = Field(default="", max_length=1200)


class GeneratedPostOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    skill_id: str | None = None
    skill_name: str = ""
    platform: str = "x_thread"
    source_event_ids_json: list[str] = Field(default_factory=list)
    title: str
    content_md: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    extra_instruction: str = ""
    status: str = "draft"
    created_at: datetime
    updated_at: datetime


class GeneratedPostUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    content_md: str | None = None
    status: str | None = Field(default=None, pattern="^(draft|ready|published|archived)$")


ACCOUNT_ROLE_PATTERN = "^(company|founder|researcher|developer|blogger|investor|cn_creator)$"


class MonitoredAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    handle: str
    display_name: str
    role: str
    organization: str = ""
    domain_tags: list[str] = Field(default_factory=list)
    bio: str = ""
    avatar_url: str = ""
    x_handle: str = ""
    bsky_actor: str = ""
    rss_url: str = ""
    github_repo: str = ""
    entity_aliases: list[str] = Field(default_factory=list)
    priority: int = 80
    poll_interval_minutes: int = 15
    is_official: bool = False
    status: str = "active"
    recommend_reason: str = ""
    last_fetched_at: datetime | None = None
    last_post_at: datetime | None = None
    total_posts: int = 0


class MonitoredAccountCreate(BaseModel):
    handle: str = Field(..., min_length=2, max_length=80)
    display_name: str = Field(..., min_length=1, max_length=160)
    role: str = Field(default="blogger", pattern=ACCOUNT_ROLE_PATTERN)
    organization: str = Field(default="", max_length=120)
    domain_tags: list[str] = Field(default_factory=list, max_length=10)
    bio: str = Field(default="", max_length=420)
    avatar_url: str = Field(default="", max_length=640)
    x_handle: str = Field(default="", max_length=64)
    bsky_actor: str = Field(default="", max_length=128)
    rss_url: str = Field(default="", max_length=1024)
    github_repo: str = Field(default="", max_length=160)
    entity_aliases: list[str] = Field(default_factory=list, max_length=10)
    priority: int = Field(default=80, ge=1, le=100)
    poll_interval_minutes: int = Field(default=15, ge=2, le=1440)
    is_official: bool = False
    status: str = Field(default="active", pattern="^(active|pending|paused|rejected)$")


class MonitoredAccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    role: str | None = Field(default=None, pattern=ACCOUNT_ROLE_PATTERN)
    organization: str | None = Field(default=None, max_length=120)
    domain_tags: list[str] | None = None
    bio: str | None = Field(default=None, max_length=420)
    x_handle: str | None = Field(default=None, max_length=64)
    bsky_actor: str | None = Field(default=None, max_length=128)
    rss_url: str | None = Field(default=None, max_length=1024)
    github_repo: str | None = Field(default=None, max_length=160)
    entity_aliases: list[str] | None = None
    priority: int | None = Field(default=None, ge=1, le=100)
    poll_interval_minutes: int | None = Field(default=None, ge=2, le=1440)
    is_official: bool | None = None
    status: str | None = Field(default=None, pattern="^(active|pending|paused|rejected)$")


class MonitoredAccountBatchImport(BaseModel):
    accounts: list[MonitoredAccountCreate] = Field(..., min_length=1, max_length=500)


class AccountRecommendationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    handle: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(default="", max_length=120)
    role: str = Field(default="blogger", pattern=ACCOUNT_ROLE_PATTERN)
    organization: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=420)


class ExpressIngestItem(BaseModel):
    platform: str = Field(default="x", pattern="^(x|bluesky|official|github|blog)$")
    external_post_id: str = Field(..., min_length=2, max_length=256)
    canonical_url: str = Field(..., min_length=8, max_length=1024)
    author_handle: str = Field(..., min_length=1, max_length=120)
    author_name: str = Field(default="", max_length=160)
    author_role: str = Field(default="blogger", pattern=ACCOUNT_ROLE_PATTERN)
    author_org: str = Field(default="", max_length=120)
    author_avatar: str = Field(default="", max_length=640)
    original_text: str = Field(..., min_length=1, max_length=12000)
    translated_text: str | None = Field(default=None, max_length=12000)
    published_at: datetime | None = None
    reposted_by_handle: str | None = Field(default=None, max_length=120)
    action_type: str = Field(default="post", pattern="^(post|repost|quote)$")
    comment_text: str = Field(default="", max_length=4000)
    media: list[dict[str, Any]] = Field(default_factory=list, max_length=8)
    quoted_post: dict[str, Any] | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)


class ExpressIngestBatchRequest(BaseModel):
    items: list[ExpressIngestItem] = Field(..., min_length=1, max_length=200)
