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
  first_seen_at: string;
  last_activity_at: string;
  source_names: string[];
  discussion_count?: number;
  has_repo_intel?: boolean;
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

export interface EventDetail extends EventCard {
  timeline: EventTimelineItem[];
  related_discussions: RawItem[];
  related_events: EventCard[];
  related_repos: RelatedRepoMini[];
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

export interface DiscoursePost {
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

export interface SourceMetrics {
  total_runs_sampled: number;
  source_success_rate_pct: number;
  avg_fetch_duration_ms: number;
  avg_discovery_lag_minutes: number | null;
  avg_processing_latency_ms: number;
  recent_runs: FetchRunRecord[];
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
    word_count?: number;
    ai_enhanced?: boolean;
    model_used?: string;
    source_titles?: string[];
    source_urls?: string[];
    summary?: string;
  };
  extra_instruction: string;
  status: "draft" | "ready" | "published" | "archived" | string;
  created_at: string;
  updated_at: string;
}
