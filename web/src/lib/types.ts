export interface TopComment {
  author: string;
  text: string;
  text_zh?: string;
  stance?: string;
  replies?: number;
}

export interface OpinionQuote {
  key?: string;
  stance: string;
  author: string;
  source: string;
  platform?: string;
  quote_zh: string;
  quote_en?: string;
  url: string;
  points?: number | null;
  replies?: number;
}

export interface RepoIntel {
  repo: string;
  repo_url: string;
  stars?: number;
  forks?: number;
  stars_today?: number;
  language?: string;
  about?: string;
  about_zh?: string;
  topics?: string[];
  readme_overview?: string;
  readme_overview_zh?: string;
  feature_highlights?: string[];
  feature_highlights_zh?: string[];
  release_highlights_zh?: string[];
  install_hint?: string;
}

export interface OriginalReflection {
  angle: string;
  text: string;
  source?: "rule_hint" | "ai_hint" | string;
}

export interface DeepBrief {
  mode: string;
  one_liner_zh?: string;
  detailed_paragraphs_zh: string[];
  detailed_paragraphs_original?: string[];
  original_language?: string;
  key_takeaways_zh: string[];
  hard_signals: string[];
  core_value_zh: string;
  tech_implication_zh: string;
  industry_reflection_zh: string;
  risks_and_limits_zh: string;
  watch_next_zh: string;
  opinion_synthesis: OpinionQuote[];
  original_reflections?: OriginalReflection[];
  recommended_post_angles?: string[];
  repo_intel?: RepoIntel | null;
  full_text_fetched?: boolean;
  enriched_at?: string;
}

export interface EventCard {
  id: string;
  selection_reason?: string | null;
  slug: string;
  title: string;
  title_zh: string | null;
  summary: string;
  summary_zh: string | null;
  category: string;
  content_kind: "news" | "discourse" | string;
  credibility_status: string;
  bookmarked: boolean;
  is_read: boolean;
  importance_score: number;
  heat_score: number;
  source_count: number;
  item_count: number;
  entities_json: string[];
  tags_json: string[];
  primary_url: string;
  ai_analysis_json: {
    one_liner_zh?: string;
    core_change?: string;
    industry_impact?: string;
    developer_impact?: string;
    watch_next?: string;
    verified_facts?: string[];
    omissions?: string[];
    alternative_perspectives?: string[];
    original_reflections?: OriginalReflection[];
    recommended_post_angles?: string[];
    provider?: string;
    model_used?: string;
    prompt_version?: string;
  } | null;
  ai_processed_at: string | null;
  deep_brief_json?: DeepBrief | null;
  deep_article_json?: DeepArticlePayload | null;
  first_seen_at: string;
  last_activity_at: string;
  source_names: string[];
  discussion_count?: number;
  has_repo_intel?: boolean;
  has_deep_article?: boolean;
}

export interface RawItem {
  id: string;
  source_id: string;
  source_name: string;
  source_slug: string;
  credibility_tier: string;
  canonical_url: string;
  title: string;
  title_zh?: string | null;
  excerpt: string;
  excerpt_zh?: string | null;
  author: string | null;
  language: string;
  content_kind: "news" | "discourse" | string;
  discussion_url: string | null;
  category: string;
  entities_json: string[];
  tags_json: string[];
  raw_metrics_json: Record<string, unknown> & {
    points?: number;
    num_comments?: number;
    reading_time_minutes?: number;
    top_comments?: TopComment[];
    hn_url?: string;
    discussion_url?: string;
    repo?: string;
    stars?: number;
    stars_today?: number;
    forks?: number;
    language?: string;
    repo_intel?: RepoIntel;
  };
  published_at: string;
  first_seen_at: string;
  processed_at: string | null;
}

export interface EventTimelineItem {
  progress?: "first" | "update" | "coverage" | null;
  role: string;
  similarity_score: number;
  added_at: string;
  item: RawItem;
}

export interface GleanArchiveReceipt {
  document_id: string | null;
  document_updated_at: string | null;
  action: string;
  status: string;
  error_message?: string | null;
  updated_at?: string | null;
}

export interface RelatedRepoMini {
  repo: string;
  repo_url: string;
  event_id: string;
  stars: number;
  stars_today: number;
  language: string;
  about_zh: string;
}

export interface EventNote {
  event_id: string;
  my_reflection: string;
  selected_fact_indices: number[];
  selected_quote_keys: string[];
  updated_at: string;
}

export interface LinkedPostSummary {
  id: string;
  title: string;
  platform: string;
  skill_name: string;
  status: string;
  updated_at: string;
}

export interface PriorContextEntry {
  kind?: "event" | "discourse" | "express" | string;
  event_id: string;
  url?: string;
  date: string;
  title: string;
  summary: string;
  category: string;
  shared_entities: string[];
  track_slug?: string | null;
  track_title?: string | null;
  relation_label: string;
  edition_date?: string | null;
}

export interface ProfileSpec {
  id: "news" | "creator" | "research" | string;
  name: string;
  label_zh: string;
  description: string;
  target_audience: string;
  quota?: {
    max_per_source: number;
    max_per_category: number;
    max_platform_share: number;
    min_importance: number;
  };
  output_fields?: string[];
}

export interface ProfileView {
  profile: "news" | "creator" | "research" | string;
  label_zh: string;
  target_audience: string;
  mode?: "ai_profile" | "ai_assisted" | "rule_fallback" | string;
  summary: string;
  prior_context?: PriorContextEntry[];
  // creator fields
  topic_hook?: string;
  angles?: string[];
  controversy_points?: string[];
  studio_seed?: string;
  // research fields
  background?: string;
  technical_details?: string[];
  hard_signals?: string[];
  papers_and_repos?: { kind: string; label: string; url: string }[];
  verification_status?: {
    credibility_status: string;
    source_count: number;
    item_count: number;
    open_question?: string;
  };
  // news fields
  watch_next?: string;
}

export interface EventDetail extends EventCard {
  timeline: EventTimelineItem[];
  related_discussions: RawItem[];
  related_events: EventCard[];
  related_repos: RelatedRepoMini[];
  prior_context?: PriorContextEntry[];
  profile_view?: ProfileView | null;
  glean_archive: GleanArchiveReceipt | null;
  user_note?: EventNote | null;
  linked_posts?: LinkedPostSummary[];
}

export interface RadarOverview {
  stats: {
    enabled_sources: number;
    items_24h: number;
    total_items: number;
    total_events: number;
    verified_events: number;
    ai_analyzed_events: number;
    discourse_posts: number;
    bookmarked_events: number;
  };
  top_events: EventCard[];
  rising_events: EventCard[];
  hot_discussions: RawItem[];
  hot_entities: { name: string; count: number }[];
  ai_enabled: boolean;
}

export type CommunityChannel = "all" | "x" | "forum" | "social" | "articles";

export interface DiscoursePost {
  channel?: CommunityChannel;
  observed_at?: string | null;
  first_seen_at?: string;
  activity_sampled_at?: string | null;
  recent_comments_15m?: number | null;
  recent_comments_1h?: number | null;
  last_comment_at?: string | null;
  board_snapshots?: {
    slug: string;
    observed_at: string;
    compared_at: string | null;
    impressions: number | null;
    impressions_delta: number | null;
    impressions_per_hour: number | null;
    points: number | null;
  }[];
  id: string;
  event_id?: string | null;
  source_id: string;
  source_name: string;
  source_slug: string;
  title: string;
  title_zh?: string | null;
  excerpt: string;
  excerpt_zh?: string | null;
  canonical_url: string;
  discussion_url: string;
  author: string | null;
  category: string;
  entities: string[];
  tags: string[];
  points: number | null;
  num_comments: number | null;
  impressions?: number | null;
  impressions_per_hour?: number | null;
  post_count?: number | null;
  participants?: number | null;
  reading_time_minutes: number | null;
  top_comments: TopComment[];
  published_at: string;
  related_events: { id: string; title: string; credibility_status: string }[];
}

export interface DiscourseResponse {
  as_of?: string;
  channel_counts?: Partial<Record<CommunityChannel, number>>;
  boards?: {
    slug: string;
    url: string;
    status: "ok" | "restricted" | "unavailable" | "waiting" | "stale";
    last_success_at: string | null;
    total_items: number;
  }[];
  total: number;
  sources: { slug: string; name: string; total_items: number }[];
  posts: DiscoursePost[];
}

export interface DeepRepoItem {
  repo: string;
  repo_url: string;
  kind: "trending" | "release" | string;
  event_id: string;
  title_zh: string;
  latest_tag: string;
  stars: number;
  forks: number;
  stars_today: number;
  language: string;
  topics: string[];
  about_zh: string;
  readme_overview_zh: string;
  feature_highlights_zh: string[];
  release_highlights_zh: string[];
  install_hint: string;
  entities: string[];
  heat_score: number;
  importance_score: number;
  last_activity_at: string;
  related_discussions: {
    id: string;
    title_zh: string;
    source_name: string;
    url: string;
    points?: number | null;
    num_comments?: number | null;
  }[];
}

export interface DeepReposResponse {
  total: number;
  languages: string[];
  repos: DeepRepoItem[];
}

export interface KnowledgeGraphNode {
  id: string;
  name: string;
  group: "lab" | "model" | "coding" | "infra" | "topic" | string;
  event_count: number;
  discourse_count: number;
  repo_count: number;
  max_heat: number;
  sample_events: {
    id: string;
    title_zh: string;
    credibility_status: string;
    content_kind: string;
    heat_score: number;
    last_activity_at: string;
  }[];
}

export interface KnowledgeGraphEdge {
  source: string;
  target: string;
  weight: number;
  shared_events: { id: string; title_zh: string }[];
}

export interface KnowledgeGraphResponse {
  summary: {
    window_hours: number;
    total_nodes: number;
    total_edges: number;
    events_scanned: number;
  };
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
}

export interface SourceItem {
  id: string;
  slug: string;
  name: string;
  source_type: string;
  url: string;
  group_name: string;
  content_kind: string;
  pack_slug: string;
  credibility_tier: string;
  default_category: string;
  language: string;
  priority: number;
  poll_interval_minutes: number;
  enabled: boolean;
  config_json: Record<string, unknown>;
  last_fetched_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  consecutive_failures: number;
  total_items: number;
}

export interface SourcePack {
  slug: string;
  name: string;
  description: string;
  total_sources: number;
  enabled_sources: number;
  all_enabled: boolean;
}

export interface DailyEdition {
  edition_date: string;
  markdown: string;
  event_ids: string[];
  created_at: string;
}

export interface DigestRecord {
  id: string;
  digest_date: string;
  period_type: string;
  window_hours: number;
  title: string;
  markdown_content: string;
  event_count: number;
  ai_enhanced: boolean;
  created_at: string;
  glean_archive: GleanArchiveReceipt | null;
}

export interface AiSettings {
  enabled: boolean;
  provider_preset: string;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_preview: string;
  auto_analyze_on_fetch: boolean;
  max_events_per_cycle: number;
  daily_request_limit: number;
  today_requests: number;
  today_failures: number;
  total_requests: number;
  paid_fallback_enabled: boolean;
}

export interface FetchRunRecord {
  id: string;
  source_id: string;
  source_name: string;
  source_slug: string;
  started_at: string | null;
  status: string;
  fetched_count: number;
  new_items_count: number;
  duration_ms: number | null;
  error_message: string | null;
}

export interface SourceHealthEntry {
  source_id: string;
  slug: string;
  name: string;
  source_type: string;
  enabled: boolean;
  priority: number;
  profile?: string;
  health_status: "healthy" | "warning" | "failing" | "pending" | "disabled" | string;
  consecutive_failures: number;
  success_rate_pct: number | null;
  avg_duration_ms: number;
  recent_new_items: number;
  sampled_runs: number;
  last_fetched_at: string | null;
  last_error: string | null;
}

export interface SourceHealthSummary {
  enabled: number;
  healthy: number;
  warning: number;
  failing: number;
  pending: number;
  disabled: number;
}

export interface ConnectorHealth {
  status: "healthy" | "degraded" | "idle" | "yielding" | "disabled" | string;
  enabled: boolean;
  yielding_to_paid: boolean;
  last_cycle_at: string | null;
  last_polled: number;
  last_new_posts: number;
  last_failed: number;
  consecutive_degraded_cycles: number;
  backed_off_handles: number;
  last_circuit_break_at: string | null;
}

export interface SourceMetrics {
  total_runs_sampled: number;
  source_success_rate_pct: number;
  avg_fetch_duration_ms: number;
  avg_discovery_lag_minutes: number | null;
  avg_processing_latency_ms: number;
  health_summary?: SourceHealthSummary;
  recent_runs: FetchRunRecord[];
  sources_health?: SourceHealthEntry[];
  connectors?: {
    x_fxtwitter?: ConnectorHealth;
  };
}

export interface EntityProfile {
  entity: string;
  days: number;
  total_events: number;
  verified_events: number;
  distinct_sources: number;
  events: EventCard[];
}

export interface GleanSettings {
  enabled: boolean;
  base_url: string;
  has_write_token: boolean;
  token_preview: string;
  mcp_server_url_hint: string;
  mcp_requires_token: boolean;
}

export interface ContentSkillRules {
  outline?: [string, string][];
  reference_url?: string;
  max_length?: number;
  include_sources?: boolean;
  include_opinions?: boolean;
  include_repo_metrics?: boolean;
  banned_words?: string[];
  hashtags?: string[];
  language?: string;
}

export interface ContentSkill {
  id: string;
  slug: string;
  name: string;
  description: string;
  platform: "x_post" | "x_thread" | "wechat" | "toutiao" | "xiaohongshu" | "short_video" | "newsletter" | "custom" | string;
  tone: string;
  target_audience: string;
  system_prompt: string;
  output_structure: string;
  editorial_guide?: string;
  rules_json: ContentSkillRules;
  example_output: string;
  is_builtin: boolean;
  enabled: boolean;
  usage_count: number;
  created_at: string;
  updated_at: string;
}

export interface GeneratedPost {
  id: string;
  skill_id: string | null;
  skill_name: string;
  platform: string;
  source_event_ids_json: string[];
  title: string;
  content_md: string;
  metadata_json: {
    hooks?: string[];
    hashtags?: string[];
    cover_prompt?: string;
    handwritten?: boolean;
    needs_material?: boolean;
    unverified_event_ids?: string[];
    word_count?: number;
    ai_enhanced?: boolean;
    model_used?: string;
    parent_post_id?: string;
    selection_only?: boolean;
    auto_selected?: boolean;
    source_titles?: string[];
    source_urls?: string[];
    summary?: string;
  };
  extra_instruction: string;
  status: "draft" | "ready" | "published" | "archived" | string;
  created_at: string;
  updated_at: string;
}

export type AccountRole =
  | "company"
  | "founder"
  | "researcher"
  | "developer"
  | "blogger"
  | "investor"
  | "cn_creator";

export interface MonitoredAccountItem {
  id: string;
  handle: string;
  display_name: string;
  role: AccountRole | string;
  organization: string;
  domain_tags: string[];
  bio: string;
  avatar_url: string;
  x_handle: string;
  bsky_actor: string;
  rss_url: string;
  github_repo: string;
  entity_aliases: string[];
  priority: number;
  poll_interval_minutes: number;
  is_official: boolean;
  status: string;
  recommend_reason: string;
  last_fetched_at: string | null;
  last_post_at: string | null;
  total_posts: number;
}

export interface MonitoredAccountsResponse {
  total_active: number;
  pending_count: number;
  role_totals: Record<string, number>;
  accounts: MonitoredAccountItem[];
}

export interface ExpressPropagationItem {
  account_handle: string;
  account_name: string;
  account_role: string;
  account_role_label: string;
  is_official: boolean;
  action_type: "post" | "repost" | "quote" | string;
  acted_at: string;
  comment_text: string;
  comment_text_zh: string;
  action_url: string;
}

export interface ExpressMediaItem {
  type: "image" | "video" | string;
  url: string;
  preview_url?: string;
  alt?: string;
  duration_sec?: number | null;
}

export interface ExpressQuotedPost {
  author_handle: string;
  author_name: string;
  text: string;
  text_zh?: string;
  url?: string;
}

export interface ExpressPostItem {
  id: string;
  post_id: string;
  platform: "x" | "bluesky" | "official" | "github" | "blog" | string;
  external_post_id: string;
  canonical_url: string;
  author_handle: string;
  author_name: string;
  author_role: string;
  author_role_label: string;
  author_org: string;
  author_avatar: string;
  is_official: boolean;
  original_text: string;
  translated_text: string;
  has_distinct_original: boolean;
  language: string;
  translation_status: string;
  is_ai_relevant: boolean;
  express_category: string;
  express_category_label: string;
  entities: string[];
  tags: string[];
  media: ExpressMediaItem[];
  quoted_post: ExpressQuotedPost | null;
  metrics: {
    likes?: number;
    reposts?: number;
    replies?: number;
    views?: number;
    quotes?: number;
    velocity_per_hour?: number;
    likes_delta?: number;
    views_delta?: number;
    thread_count?: number;
    fx_thread_enriched?: boolean;
  };
  repost_accounts_count: number;
  propagations: ExpressPropagationItem[];
  reposted_by: ExpressPropagationItem[];
  forced_reposter: {
    account_handle: string;
    account_name: string;
    action_type: string;
    acted_at: string;
  } | null;
  importance_score: number;
  velocity_score: number;
  event_id: string | null;
  event_title: string | null;
  event_credibility: string | null;
  in_daily_brief: boolean;
  is_viral?: boolean;
  viral_reason?: string;
  has_deep_article: boolean;
  published_at: string;
  first_seen_at: string;
  last_activity_at: string;
}

export interface ExpressAuthorRankItem {
  handle: string;
  name: string;
  role: string;
  role_label: string;
  org: string;
  avatar: string;
  is_official: boolean;
  count: number;
  impact_score: number;
}

export interface ExpressResponse {
  as_of: string;
  date_label: string;
  fallback_window: boolean;
  viral_only?: boolean;
  stats: {
    monitored_accounts: number;
    total_in_window: number;
    ai_relevant_count: number;
    non_ai_count: number;
    repost_count: number;
    unique_filtered_count: number;
    viral_filtered_count?: number;
    brief_selected_count: number;
  };
  role_counts: Record<string, { count: number; brief_selected: number }>;
  category_counts: { key: string; label: string; count: number }[];
  quick_questions: string[];
  leaderboards: {
    most_active: ExpressAuthorRankItem[];
    highest_impact: ExpressAuthorRankItem[];
    most_propagated: {
      id: string;
      author_name: string;
      author_handle: string;
      text: string;
      repost_accounts_count: number;
      velocity_score: number;
    }[];
    official_firsts: {
      id: string;
      author_name: string;
      author_handle: string;
      text: string;
      published_at: string;
    }[];
  };
  posts: ExpressPostItem[];
}

export interface ExpressAskCitation {
  index: number;
  post_id: string;
  author_name: string;
  author_handle: string;
  author_role_label: string;
  category_label: string;
  text_zh: string;
  canonical_url: string;
  event_id: string | null;
  published_at: string;
}

export interface ExpressAskResponse {
  question: string;
  mode: string;
  model_used?: string;
  date_label?: string;
  answer_md: string;
  citations: ExpressAskCitation[];
}

export interface IntradayBriefItem {
  event_id: string;
  title: string;
  original_title: string;
  summary: string;
  category: string;
  category_label: string;
  credibility_status: string;
  credibility_label: string;
  importance_score: number;
  heat_score: number;
  source_count: number;
  source_name: string;
  primary_url: string;
  entities: string[];
  hard_signals: string[];
  selection_reason: string;
  affected_audience: string;
  published_at: string;
  is_new: boolean;
  express_post_id: string | null;
  express_author: string | null;
  has_deep_article: boolean;
  prior_context?: PriorContextEntry[];
  profile_view?: ProfileView | null;
}

export interface IntradayStoryline {
  id: string;
  title: string;
  synthesis: string;
  entities: string[];
  item_count: number;
  is_new: boolean;
  new_count: number;
  items: IntradayBriefItem[];
}

export interface IntradayQuickGroup {
  group_key: string;
  group_label: string;
  count: number;
  new_count: number;
  items: IntradayBriefItem[];
}

export interface IntradayBriefPayload {
  brief_date: string;
  round_slot: string;
  round_label: string;
  profile?: ProfileSpec;
  available_profiles?: ProfileSpec[];
  updated_at: string;
  next_round_label: string;
  has_baseline_round: boolean;
  stats: {
    clues_scanned: number;
    raw_clues: number;
    express_clues: number;
    retained_count: number;
    headline_count: number;
    storyline_count: number;
    quick_scan_count: number;
    deep_reads_count: number;
    express_linked_count: number;
    added_count: number;
    added_headlines: number;
    added_storylines: number;
    added_quick_scan: number;
  };
  headlines: IntradayBriefItem[];
  storylines: IntradayStoryline[];
  quick_scan: IntradayQuickGroup[];
  event_ids: string[];
  express_ids: string[];
  added_event_ids: string[];
}

export interface IntradayBriefResponse {
  brief_date: string;
  active_slot: string;
  rounds: {
    slot: string;
    label: string;
    total_count: number;
    added_count: number;
    updated_at: string;
  }[];
  brief: IntradayBriefPayload;
}

export interface DeepArticleSection {
  id: string;
  heading: string;
  body_md: string;
}

export interface DeepArticlePayload {
  title: string;
  subtitle: string;
  mode: string;
  model_used?: string;
  reading_minutes: number;
  word_count: number;
  key_numbers: string[];
  toc: { id: string; heading: string }[];
  sections: DeepArticleSection[];
  sources: {
    label: string;
    source_name: string;
    role: string;
    url: string;
    published_at: string;
  }[];
  express_refs: {
    id: string;
    platform: string;
    author_handle: string;
    author_name: string;
    author_role: string;
    is_official: boolean;
    text_zh: string;
    original_text: string;
    canonical_url: string;
    repost_accounts_count: number;
    published_at: string;
  }[];
  markdown: string;
  generated_at: string;
}

export interface DeepInsightCard {
  event_id: string;
  slug: string;
  title: string;
  subtitle: string;
  category: string;
  category_label: string;
  credibility_status: string;
  credibility_label: string;
  importance_score: number;
  heat_score: number;
  source_count: number;
  entities: string[];
  reading_minutes: number;
  word_count: number;
  mode: string;
  key_numbers: string[];
  toc: { id: string; heading: string }[];
  express_count: number;
  in_daily_brief: boolean;
  primary_url: string;
  last_activity_at: string;
}

export interface DeepInsightListResponse {
  as_of: string;
  total: number;
  items: DeepInsightCard[];
}

export interface DeepInsightDetailResponse {
  event_id: string;
  slug: string;
  category: string;
  category_label: string;
  credibility_status: string;
  credibility_label: string;
  importance_score: number;
  heat_score: number;
  source_count: number;
  entities: string[];
  primary_url: string;
  in_daily_brief: boolean;
  last_activity_at: string;
  article: DeepArticlePayload;
  related_insights: {
    event_id: string;
    title: string;
    category_label: string;
    credibility_label: string;
    last_activity_at: string;
  }[];
}

export interface TopicSparklinePoint {
  date: string;
  label: string;
  events: number;
  express: number;
}

export interface CuratedTrackSummary {
  slug: string;
  title: string;
  subtitle: string;
  accent: string;
  event_count: number;
  news_count: number;
  verified_count: number;
  express_count: number;
  insight_count: number;
  repo_count: number;
  last_7d_events: number;
  prev_7d_events: number;
  momentum_pct: number;
  sparkline: TopicSparklinePoint[];
  key_entities: string[];
  latest_title: string;
  latest_event_id: string;
  latest_at: string | null;
  sample_headlines: {
    event_id: string;
    title: string;
    credibility_status: string;
    last_activity_at: string;
  }[];
}

export interface TopicDirectoryItem {
  name: string;
  group: string;
  event_count: number;
  news_count: number;
  discourse_count: number;
  repo_count: number;
  express_count?: number;
  insight_count?: number;
  max_heat: number;
  latest_title: string;
  latest_event_id: string;
  latest_at: string;
}

export interface TopicsDirectoryResponse {
  window_days: number;
  total_topics: number;
  tracks: CuratedTrackSummary[];
  groups: {
    key: string;
    label: string;
    count: number;
    items: TopicDirectoryItem[];
  }[];
}

export interface TopicExpressSnippet {
  id: string;
  platform: string;
  canonical_url: string;
  author_handle: string;
  author_name: string;
  author_role: string;
  author_role_label: string;
  author_org?: string;
  is_official: boolean;
  original_text?: string;
  translated_text: string;
  express_category?: string;
  express_category_label: string;
  repost_accounts_count: number;
  importance_score: number;
  event_id: string | null;
  published_at: string;
}

export interface TopicInsightSnippet {
  event_id: string;
  title: string;
  subtitle: string;
  category_label: string;
  credibility_status: string;
  credibility_label: string;
  reading_minutes: number;
  key_numbers: string[];
  last_activity_at: string;
}

export interface TopicRepoSnippet {
  repo: string;
  url: string;
  title: string;
  stars: number;
  summary: string;
  event_id: string;
  published_at: string;
}

export interface TopicDossierResponse {
  kind: "track" | "entity";
  slug: string;
  title: string;
  subtitle: string;
  accent: string;
  days: number;
  as_of: string;
  key_entities: string[];
  stats: {
    total_events: number;
    news_events: number;
    discourse_events: number;
    verified_events: number;
    express_count: number;
    insight_count: number;
    repo_count: number;
    distinct_sources: number;
    last_7d_events: number;
    prev_7d_events: number;
    momentum_pct: number;
  };
  timeline_buckets: TopicSparklinePoint[];
  milestones: IntradayBriefItem[];
  studio_brief_items: IntradayBriefItem[];
  events: EventCard[];
  insights: TopicInsightSnippet[];
  express_posts: TopicExpressSnippet[];
  repos: TopicRepoSnippet[];
  top_sources: { name: string; count: number }[];
  related_entities: { name: string; count: number }[];
  related_tracks: { slug: string; title: string; accent: string }[];
}

export interface WeeklyThemeSection {
  slug: string;
  title: string;
  subtitle: string;
  accent: string;
  lead_summary: string;
  event_count: number;
  verified_count: number;
  express_count: number;
  key_entities: string[];
  items: IntradayBriefItem[];
}

export interface WeeklyWeekOption {
  week_key: string;
  label: string;
  date_range_label: string;
  is_current: boolean;
  event_count: number;
}

export interface WeeklyBriefPayload {
  week_key: string;
  date_range_label: string;
  is_in_progress: boolean;
  window_note: string;
  generated_at: string;
  stats: {
    week_key: string;
    date_range_label: string;
    is_in_progress: boolean;
    scanned_events: number;
    retained_events: number;
    verified_count: number;
    express_scanned: number;
    insights_count: number;
    theme_count: number;
  };
  headlines: IntradayBriefItem[];
  themes: WeeklyThemeSection[];
  top_express: TopicExpressSnippet[];
  deep_insights: TopicInsightSnippet[];
  quick_scan: {
    group_key: string;
    group_label: string;
    count: number;
    items: IntradayBriefItem[];
  }[];
  event_ids: string[];
  markdown: string;
}

export interface WeeklyBriefResponse {
  active_week: string;
  available_weeks: WeeklyWeekOption[];
  weekly: WeeklyBriefPayload;
}
