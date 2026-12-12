"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowUpRight,
  Bookmark,
  BookMarked,
  Check,
  Clock,
  Copy,
  ExternalLink,
  FileText,
  GitBranch,
  GitFork,
  Lightbulb,
  Link2,
  MessageSquareQuote,
  PenTool,
  RefreshCw,
  Scissors,
  ShieldCheck,
  Sparkles,
  Star,
  Terminal,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import {
  CATEGORY_LABELS,
  CREDIBILITY_META,
  PUBLIC_SITE,
  ROLE_LABELS,
  STANCE_META,
  formatCompactNumber,
  formatRelativeTime,
  apiFetch,
} from "@/lib/api";
import type { EventDetail } from "@/lib/types";
import { saveReadingState, useReadingState } from "@/lib/reading";

type ReaderTab = "facts" | "opinions" | "reflections" | "network";

const QUICK_SKILLS = [
  { slug: "x-growth-content-engine", label: "X 增长引擎 2.0" },
  { slug: "x-hot-thread", label: "X 深度串推" },
  { slug: "wechat-deep-article", label: "公众号长文" },
  { slug: "xiaohongshu-card", label: "小红书笔记" },
  { slug: "github-repo-review", label: "开源项目测评" },
];

export function EventReaderPane({
  event,
  onEventUpdated,
  onSelectEventId,
  onSelectEntity,
  showStandaloneLink = false,
}: {
  event: EventDetail;
  onEventUpdated: (next: EventDetail) => void;
  onSelectEventId?: (id: string) => void;
  onSelectEntity?: (entity: string) => void;
  showStandaloneLink?: boolean;
}) {
  const [activeTab, setActiveTab] = useState<ReaderTab>("facts");
  const [enriching, setEnriching] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [splittingId, setSplittingId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const flags = useReadingState().get(event.id);
  const bookmarked = PUBLIC_SITE ? !!flags?.bookmarked : event.bookmarked;
  const isRead = PUBLIC_SITE ? !!flags?.is_read : event.is_read;

  const cred = CREDIBILITY_META[event.credibility_status] || CREDIBILITY_META.unverified;
  const catLabel = CATEGORY_LABELS[event.category] || event.category;
  const brief = event.deep_brief_json;
  const repo = brief?.repo_intel;
  const ai = event.ai_analysis_json;

  // Strictly separated layers so the user NEVER confuses Facts vs Others' Opinions vs Reusable Original Reflections
  const oneLiner =
    ai?.one_liner_zh ||
    brief?.one_liner_zh ||
    ai?.core_change ||
    brief?.core_value_zh ||
    event.summary_zh ||
    event.summary;

  const factBullets =
    ai?.verified_facts && ai.verified_facts.length > 0
      ? ai.verified_facts
      : brief?.key_takeaways_zh || [];

  const paragraphs =
    brief?.detailed_paragraphs_zh && brief.detailed_paragraphs_zh.length > 0
      ? brief.detailed_paragraphs_zh
      : [event.summary_zh || event.summary || "暂无详细正文，点击右上角「深挖原文」立即抓取。"];

  const opinions = brief?.opinion_synthesis || [];
  const criticalOpinions = opinions.filter((o) => o.stance === "批判质疑");
  const practicalOpinions = opinions.filter((o) => o.stance !== "批判质疑");

  const reflections =
    ai?.original_reflections && ai.original_reflections.length > 0
      ? ai.original_reflections
      : brief?.original_reflections || [];

  const recommendedAngles =
    ai?.recommended_post_angles && ai.recommended_post_angles.length > 0
      ? ai.recommended_post_angles
      : brief?.recommended_post_angles || [];

  const opinionCount =
    opinions.length ||
    event.related_discussions.length + (ai?.alternative_perspectives?.length || 0);
  const networkCount = (event.related_events?.length || 0) + (event.related_repos?.length || 0);

  async function toggleState(patch: { bookmarked?: boolean; is_read?: boolean }) {
    if (PUBLIC_SITE) return saveReadingState(event, patch);
    onEventUpdated({ ...event, ...patch });
    await apiFetch(`/api/events/${event.id}/state`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
  }

  async function handleDeepEnrich() {
    setEnriching(true);
    setFeedback(null);
    try {
      const res = await apiFetch(`/api/events/${event.id}/enrich-deep`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setFeedback({ type: "err", text: data.detail || "深挖原文失败" });
        return;
      }
      onEventUpdated(data);
      setFeedback({ type: "ok", text: data.deep_brief_json?.full_text_fetched ? "已载入原文精读。" : "已根据可用资料整理要点。" });
    } catch {
      setFeedback({ type: "err", text: "无法连接后端服务。" });
    } finally {
      setEnriching(false);
    }
  }

  async function handleAnalyzeAI() {
    setAnalyzing(true);
    setFeedback(null);
    try {
      const res = await apiFetch(`/api/events/${event.id}/analyze`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setFeedback({ type: "err", text: data.detail || (PUBLIC_SITE ? "AI 精炼暂不可用。" : "AI 精炼失败，请检查设置页配置") });
        return;
      }
      onEventUpdated(data);
      setFeedback({ type: "ok", text: data.ai_analysis_json ? "已载入 AI 分析。" : "本次使用规则提炼，未调用 AI 模型。" });
    } catch {
      setFeedback({ type: "err", text: "请求失败，无法连接后端。" });
    } finally {
      setAnalyzing(false);
    }
  }

  async function handleArchiveGlean() {
    setArchiving(true);
    setFeedback(null);
    try {
      const res = await apiFetch(`/api/events/${event.id}/archive-glean`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setFeedback({ type: "err", text: data.detail || "归档失败，请先在设置中配置知拾写入令牌" });
        return;
      }
      onEventUpdated({ ...event, glean_archive: data.archive });
      setFeedback({ type: "ok", text: "已归档到知拾知识库。" });
    } catch {
      setFeedback({ type: "err", text: "归档请求失败。" });
    } finally {
      setArchiving(false);
    }
  }

  async function handleSplitItem(rawItemId: string) {
    if (!confirm("确认将该来源拆分为独立事件？")) return;
    setSplittingId(rawItemId);
    try {
      const res = await apiFetch(`/api/events/${event.id}/split/${rawItemId}`, { method: "POST" });
      if (res.ok) {
        const reload = await apiFetch(`/api/events/${event.id}`, { cache: "no-store" });
        if (reload.ok) onEventUpdated(await reload.json());
      }
    } finally {
      setSplittingId(null);
    }
  }

  async function copyChunk(key: string, text: string) {
    await navigator.clipboard?.writeText(text);
    setCopiedId(key);
    setTimeout(() => setCopiedId(null), 1600);
  }

  return (
    <div className="space-y-5">
      {/* ==================== 1. CALM EXECUTIVE HEADER ==================== */}
      <header className="space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${cred.badgeClass}`}>
              <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
              {cred.label}
            </span>
            <span className="text-ink-2 font-medium">{event.source_names?.[0] || "AI HOT"}</span>
            <span className="text-ink-3">·</span>
            <span className="text-ink-3">{catLabel}</span>
            <span className="text-ink-3">·</span>
            <span className="font-mono-num text-ink-3">{formatRelativeTime(event.last_activity_at)}</span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => toggleState({ bookmarked: !bookmarked })}
              aria-pressed={bookmarked}
              className={`inline-flex h-8 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition ${
                bookmarked
                  ? "border-amber-500/40 bg-amber-500/12 text-amber-800 dark:text-amber-200"
                  : "border-line text-ink-2 hover:border-line-strong hover:text-ink"
              }`}
              title="收藏 (S)"
            >
              <Bookmark className={`h-3.5 w-3.5 ${bookmarked ? "fill-current" : ""}`} />
            </button>

            <button
              type="button"
              onClick={() => toggleState({ is_read: !isRead })}
              aria-pressed={isRead}
              className={`inline-flex h-8 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition ${
                isRead
                  ? "border-emerald-500/40 bg-emerald-500/12 text-emerald-800 dark:text-emerald-200"
                  : "border-line text-ink-2 hover:border-line-strong hover:text-ink"
              }`}
              title="已读 (M)"
            >
              <Check className="h-3.5 w-3.5" />
            </button>

            {!PUBLIC_SITE && (
              <button
                type="button"
                disabled={archiving}
                onClick={handleArchiveGlean}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-xs font-medium text-ink-2 transition hover:border-line-strong hover:text-ink disabled:opacity-50"
                title="一键归档到知拾"
              >
                <BookMarked className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">知拾</span>
              </button>
            )}

            {showStandaloneLink && (
              <Link
                href={`/events/${event.id}`}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line text-ink-3 transition hover:border-line-strong hover:text-ink"
                title="独立页展开阅读"
              >
                <ExternalLink className="h-3.5 w-3.5" />
              </Link>
            )}
          </div>
        </div>

        {/* Clean Large Editorial Title */}
        <div>
          <h1 className="font-editorial text-[22px] font-bold leading-snug tracking-tight text-ink sm:text-[26px]">
            {event.title_zh || event.title}
          </h1>
          {event.title_zh && event.title_zh !== event.title && (
            <p className="mt-1 text-xs text-ink-3">{event.title}</p>
          )}
        </div>

        {/* ⭐ 3-Second Key Takeaway Box (Clear Focus!) */}
        <div className="rounded-xl border border-accent/25 bg-accent-soft/55 px-4 py-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-bold tracking-wide text-accent-fg">
              ⭐ 3 秒看重点
            </span>
            {brief?.hard_signals && brief.hard_signals.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {brief.hard_signals.slice(0, 4).map((sig, i) => (
                  <span
                    key={i}
                    className="font-mono-num rounded-md bg-surface/90 px-2 py-0.5 text-[11px] font-semibold text-ink border border-line"
                  >
                    {sig}
                  </span>
                ))}
              </div>
            )}
          </div>
          <p className="mt-1.5 text-[14.5px] font-medium leading-relaxed text-ink">{oneLiner}</p>
        </div>

        {/* Primary Action Strip — Only 3 High-Value Actions */}
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={`/studio?event=${encodeURIComponent(event.id)}${repo?.repo ? "&skill=github-repo-review" : "&skill=x-growth-content-engine"}`}
            className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:opacity-90"
          >
            <PenTool className="h-3.5 w-3.5" />
            一键生成帖子
          </Link>

          <button
            type="button"
            disabled={analyzing}
            onClick={handleAnalyzeAI}
            className="inline-flex items-center gap-1.5 rounded-xl border border-line-strong bg-surface px-3.5 py-2 text-xs font-semibold text-ink transition hover:border-accent hover:text-accent-fg disabled:opacity-50"
          >
            <Sparkles className={`h-3.5 w-3.5 text-accent ${analyzing ? "animate-spin" : ""}`} />
            {PUBLIC_SITE ? (analyzing ? "分析中..." : ai ? "查看 AI 分析" : "分析要点与观点")
              : analyzing ? "AI 精炼中..." : ai ? "刷新 AI 精炼与感悟" : "AI 精炼事实与原创感悟"}
          </button>

          <button
            type="button"
            disabled={enriching}
            onClick={handleDeepEnrich}
            className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs font-medium text-ink-2 transition hover:text-ink disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${enriching ? "animate-spin" : ""}`} />
            {enriching ? "抓取中..." : "深挖原文"}
          </button>

          {event.primary_url && (
            <a
              href={event.primary_url}
              target="_blank"
              rel="noreferrer"
              className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-ink-2 hover:text-accent-fg"
            >
              打开一手原文
              <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
          )}
        </div>

        {feedback && (
          <div
            className={`rounded-xl border px-3.5 py-2 text-xs ${
              feedback.type === "ok"
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
                : "border-rose-500/35 bg-rose-500/10 text-rose-800 dark:text-rose-200"
            }`}
          >
            {feedback.text}
          </div>
        )}
      </header>

      {/* ==================== 2. CRYSTAL-CLEAR 4-LAYER TAB BAR ==================== */}
      <div className="flex items-center gap-1 overflow-x-auto border-b border-line pb-0.5">
        {(
          [
            { id: "facts", label: "事实与原文", icon: FileText, count: null },
            { id: "opinions", label: "他人观点", icon: MessageSquareQuote, count: opinionCount },
            { id: "reflections", label: "原创感悟（可直接用）", icon: Lightbulb, count: reflections.length },
            { id: "network", label: "关联脉络", icon: Link2, count: networkCount },
          ] as const
        ).map(({ id, label, icon: Icon, count }) => {
          const active = activeTab === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => setActiveTab(id)}
              className={`relative inline-flex items-center gap-1.5 whitespace-nowrap px-3.5 py-2.5 text-[13px] font-semibold transition-colors ${
                active
                  ? "text-accent-fg"
                  : "text-ink-2 hover:text-ink"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{label}</span>
              {count !== null && count > 0 && (
                <span
                  className={`font-mono-num rounded-full px-1.5 py-0.5 text-[10px] ${
                    active ? "bg-accent-soft text-accent-fg" : "bg-subtle text-ink-3"
                  }`}
                >
                  {count}
                </span>
              )}
              {active && (
                <span className="absolute bottom-0 left-2 right-2 h-[2px] rounded-full bg-accent" />
              )}
            </button>
          );
        })}
      </div>

      {/* ==================== TAB 1: OBJECTIVE FACTS & SOURCE TEXT ==================== */}
      {activeTab === "facts" && (
        <div className="space-y-6 pt-1">
          {/* Layer Identity Banner */}
          <div className="flex items-center justify-between gap-2 text-xs text-ink-3">
            <span className="inline-flex items-center gap-1.5 font-medium text-emerald-700 dark:text-emerald-400">
              <ShieldCheck className="h-3.5 w-3.5" />
              客观事实层 · 仅展示原文、官方公告与公开代码已证实内容
            </span>
            {brief?.full_text_fetched && <span>已提取原文正文</span>}
          </div>

          {/* Crisp Fact Bullets */}
          {factBullets.length > 0 && (
            <div className="rounded-xl border border-line bg-subtle/45 p-4">
              <div className="mb-2.5 text-xs font-bold text-ink">核心事实要点</div>
              <ul className="space-y-2">
                {factBullets.slice(0, 5).map((item, idx) => (
                  <li key={idx} className="flex items-start gap-2.5 text-[14px] leading-relaxed text-ink">
                    <span className="font-mono-num mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-surface text-[11px] font-bold text-ink-2 border border-line">
                      {idx + 1}
                    </span>
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Clean Comfortable Long-Form Chinese Reading Prose */}
          <div className="max-w-[68ch] space-y-4">
            <div className="text-xs font-bold uppercase tracking-wider text-ink-3">原文中文精读</div>
            <div className="reading-prose space-y-4 text-ink">
              {paragraphs.map((para, idx) => (
                <p key={idx}>{para}</p>
              ))}
            </div>
          </div>

          {/* GitHub Repository Card (Only when relevant) */}
          {repo && repo.repo && (
            <div className="rounded-2xl border border-teal-600/25 bg-teal-500/[0.04] p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <GitBranch className="h-4 w-4 text-teal-700 dark:text-teal-300" />
                  <a
                    href={repo.repo_url}
                    target="_blank"
                    rel="noreferrer"
                    className="font-mono-num text-sm font-bold text-ink hover:text-accent-fg hover:underline"
                  >
                    {repo.repo}
                  </a>
                  {repo.language && (
                    <span className="rounded-md border border-line bg-surface px-2 py-0.5 text-[11px] text-ink-2">
                      {repo.language}
                    </span>
                  )}
                </div>
                <div className="font-mono-num flex items-center gap-3 text-xs text-ink-2">
                  {repo.stars ? (
                    <span className="inline-flex items-center gap-1">
                      <Star className="h-3.5 w-3.5 text-amber-500" />
                      {formatCompactNumber(repo.stars)}
                    </span>
                  ) : null}
                  {repo.forks ? (
                    <span className="inline-flex items-center gap-1">
                      <GitFork className="h-3.5 w-3.5 text-ink-3" />
                      {formatCompactNumber(repo.forks)}
                    </span>
                  ) : null}
                  {repo.stars_today ? (
                    <span className="rounded-md bg-accent-soft px-1.5 py-0.5 font-semibold text-accent-fg">
                      +{repo.stars_today}/天
                    </span>
                  ) : null}
                </div>
              </div>

              {repo.feature_highlights_zh && repo.feature_highlights_zh.length > 0 && (
                <ul className="mt-3 space-y-1.5">
                  {repo.feature_highlights_zh.map((feat, idx) => (
                    <li key={idx} className="flex items-start gap-2 text-xs leading-relaxed text-ink">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-600 dark:bg-teal-400" />
                      <span>{feat}</span>
                    </li>
                  ))}
                </ul>
              )}

              {repo.install_hint && (
                <div className="mt-3 flex items-center justify-between gap-2 rounded-xl border border-line bg-surface px-3 py-2">
                  <div className="flex items-center gap-2 overflow-x-auto">
                    <Terminal className="h-3.5 w-3.5 shrink-0 text-ink-3" />
                    <code className="font-mono-num whitespace-nowrap text-xs text-ink">{repo.install_hint}</code>
                  </div>
                  <button
                    type="button"
                    onClick={() => void copyChunk("install", repo.install_hint!)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line px-2 py-1 text-[11px] text-ink-2 hover:text-ink"
                  >
                    <Copy className="h-3 w-3" />
                    {copiedId === "install" ? "已复制" : "复制"}
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Clean Source Provenance Timeline */}
          <div className="border-t border-line pt-4">
            <div className="mb-3 flex items-center gap-1.5 text-xs font-bold text-ink-3">
              <Clock className="h-3.5 w-3.5" />
              一手来源出处（{event.timeline.length} 条）
            </div>
            <div className="space-y-2">
              {event.timeline.map((entry) => (
                <div
                  key={entry.item.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-subtle/35 px-3.5 py-2.5 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-[11px] text-ink-3">
                      <span className="font-semibold text-ink-2">
                        {ROLE_LABELS[entry.role] || entry.role} · {entry.item.source_name}
                      </span>
                      <span>·</span>
                      <span>{formatRelativeTime(entry.item.published_at)}</span>
                    </div>
                    <a
                      href={entry.item.canonical_url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-0.5 inline-flex items-center gap-1 font-medium text-ink hover:text-accent-fg"
                    >
                      <span className="line-clamp-1">{entry.item.title_zh || entry.item.title}</span>
                      <ArrowUpRight className="h-3 w-3 shrink-0" />
                    </a>
                  </div>
                  {!PUBLIC_SITE && event.timeline.length > 1 && (
                    <button
                      type="button"
                      disabled={splittingId === entry.item.id}
                      onClick={() => handleSplitItem(entry.item.id)}
                      className="inline-flex items-center gap-1 rounded border border-line bg-surface px-2 py-1 text-[10px] text-ink-3 hover:text-amber-700"
                    >
                      <Scissors className="h-2.5 w-2.5" />
                      拆分
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 2: OTHERS' OPINIONS & COMMUNITY DEBATE ==================== */}
      {activeTab === "opinions" && (
        <div className="space-y-5 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-3">
            <span className="inline-flex items-center gap-1.5 font-medium text-amber-700 dark:text-amber-400">
              <MessageSquareQuote className="h-3.5 w-3.5" />
              外部观点层 · 来自 HN / V2EX / 专栏作者的真实原声与争议（区分于事实原文）
            </span>
            <Link href="/discourse" className="font-semibold text-accent-fg hover:underline">
              去社区热议广场 →
            </Link>
          </div>

          {/* Skeptical / Omissions Callout */}
          {(ai?.omissions?.length || ai?.alternative_perspectives?.length || criticalOpinions.length > 0) && (
            <div className="rounded-xl border border-rose-500/25 bg-rose-500/[0.04] p-4 space-y-3">
              <div className="flex items-center gap-1.5 text-xs font-bold text-rose-800 dark:text-rose-300">
                <ThumbsDown className="h-3.5 w-3.5" />
                质疑声音与原文未明说的局限
              </div>
              {ai?.omissions && ai.omissions.length > 0 && (
                <ul className="space-y-1.5 text-[13px] leading-relaxed text-ink">
                  {ai.omissions.map((o, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 text-amber-600" />
                      <span>{o}</span>
                    </li>
                  ))}
                </ul>
              )}
              {ai?.alternative_perspectives && ai.alternative_perspectives.length > 0 && (
                <ul className="space-y-1.5 text-[13px] leading-relaxed text-ink-2">
                  {ai.alternative_perspectives.map((p, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <span className="text-rose-500">•</span>
                      <span>{p}</span>
                    </li>
                  ))}
                </ul>
              )}
              {criticalOpinions.length > 0 && (
                <div className="space-y-2 pt-1">
                  {criticalOpinions.map((op, i) => (
                    <blockquote
                      key={i}
                      className="rounded-xl border border-line bg-surface p-3.5 text-[13px] leading-relaxed text-ink"
                    >
                      <div className="mb-1.5 flex items-center justify-between text-[11px]">
                        <span className="font-semibold text-rose-700 dark:text-rose-300">
                          @{op.author} · {op.source}
                        </span>
                        <a href={op.url} target="_blank" rel="noreferrer" className="text-ink-3 hover:text-accent-fg">
                          原帖 ↗
                        </a>
                      </div>
                      <p>“{op.quote_zh}”</p>
                    </blockquote>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Practical & Hands-On Community Voices */}
          {practicalOpinions.length > 0 ? (
            <div className="space-y-3">
              <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-800 dark:text-emerald-300">
                <ThumbsUp className="h-3.5 w-3.5" />
                一线实测、工程账本与行业声音
              </div>
              <div className="space-y-2.5">
                {practicalOpinions.map((op, idx) => (
                  <blockquote
                    key={idx}
                    className="rounded-xl border border-line bg-subtle/45 p-4 text-[13.5px] leading-relaxed text-ink"
                  >
                    <div className="mb-2 flex items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded-md border px-2 py-0.5 text-[10px] font-bold ${
                            STANCE_META[op.stance] || STANCE_META["社区观点"]
                          }`}
                        >
                          {op.stance}
                        </span>
                        <span className="font-semibold text-ink">@{op.author}</span>
                        <span className="text-[11px] text-ink-3">{op.source}</span>
                      </div>
                      <a
                        href={op.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-0.5 text-[11px] font-medium text-accent-fg hover:underline"
                      >
                        看原讨论 ↗
                      </a>
                    </div>
                    <p>“{op.quote_zh}”</p>
                  </blockquote>
                ))}
              </div>
            </div>
          ) : event.related_discussions.length > 0 ? (
            <div className="space-y-2.5">
              {event.related_discussions.map((d) => (
                <div key={d.id} className="rounded-xl border border-line bg-subtle/45 p-4">
                  <div className="flex items-center justify-between text-xs text-ink-3">
                    <span className="font-semibold text-amber-700 dark:text-amber-300">{d.source_name}</span>
                    <span>{formatRelativeTime(d.published_at)}</span>
                  </div>
                  <a
                    href={d.discussion_url || d.canonical_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-1 inline-flex items-center gap-1 text-sm font-semibold text-ink hover:text-accent-fg"
                  >
                    {d.title_zh || d.title}
                    <ArrowUpRight className="h-3.5 w-3.5 shrink-0" />
                  </a>
                  {(d.excerpt_zh || d.excerpt) && (
                    <p className="mt-1.5 text-xs leading-relaxed text-ink-2">{d.excerpt_zh || d.excerpt}</p>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-line-strong p-8 text-center text-xs text-ink-3">
              该事件暂无匹配的社区讨论。
            </div>
          )}
        </div>
      )}

      {/* ==================== TAB 3: REUSABLE ORIGINAL REFLECTIONS & CREATOR AMMO ==================== */}
      {activeTab === "reflections" && (
        <div className="space-y-5 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-medium text-accent-fg">
              <Lightbulb className="h-3.5 w-3.5" />
              创作弹药层 · 可直接一键复制发 X 评论、即刻动态或作为文章开篇观点
            </span>
            <span className="font-mono-num text-[11px] text-ink-3">
              {ai?.model_used ? `已由 ${ai.model_used} 深度精炼` : PUBLIC_SITE ? "规则提炼" : "点上方「AI 精炼」可获更犀利的 DeepSeek 原创洞察"}
            </span>
          </div>

          {/* 3 Copy-Ready Original Reflection Cards */}
          <div className="space-y-3">
            {PUBLIC_SITE && reflections.length === 0 && (
              <p className="py-6 text-center text-xs text-ink-3">暂无原创感悟。</p>
            )}
            {reflections.map((ref, idx) => {
              const key = `ref-${idx}`;
              const copied = copiedId === key;
              return (
                <div
                  key={idx}
                  className="rounded-2xl border border-line bg-subtle/40 p-4 transition hover:border-accent/45"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="rounded-md bg-accent-soft px-2 py-0.5 text-[11px] font-bold text-accent-fg">
                      角度 {idx + 1} · {ref.angle}
                    </span>
                    <button
                      type="button"
                      onClick={() => void copyChunk(key, ref.text)}
                      className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2.5 py-1 text-[11px] font-semibold text-ink transition hover:border-accent hover:text-accent-fg"
                    >
                      {copied ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                      {copied ? "已复制，可直接去发帖" : "一键复制"}
                    </button>
                  </div>
                  <p className="reading-prose text-[14.5px] text-ink">{ref.text}</p>
                </div>
              );
            })}
          </div>

          {/* Strategic Context Summary (Compact 2-Col) */}
          {(ai?.industry_impact || ai?.watch_next || brief?.watch_next_zh) && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-line bg-surface p-3.5">
                <div className="text-[11px] font-bold text-ink-3">行业格局判断</div>
                <p className="mt-1 text-xs leading-relaxed text-ink-2">
                  {ai?.industry_impact || brief?.industry_reflection_zh}
                </p>
              </div>
              <div className="rounded-xl border border-line bg-surface p-3.5">
                <div className="text-[11px] font-bold text-ink-3">后续验证信号</div>
                <p className="mt-1 text-xs leading-relaxed text-ink-2">
                  {ai?.watch_next || brief?.watch_next_zh}
                </p>
              </div>
            </div>
          )}

          {/* Recommended Angles + 1-Click Skill Launcher */}
          <div className="rounded-2xl border border-accent/25 bg-accent-soft/45 p-4 space-y-3">
            <div className="text-xs font-bold text-ink">想扩写成完整帖子？选一个 Skill 立即出稿：</div>
            {recommendedAngles.length > 0 && (
              <ul className="space-y-1 text-xs text-ink-2">
                {recommendedAngles.map((a, i) => (
                  <li key={i}>• {a}</li>
                ))}
              </ul>
            )}
            <div className="flex flex-wrap gap-2 pt-1">
              {QUICK_SKILLS.map((sk) => (
                <Link
                  key={sk.slug}
                  href={`/studio?event=${encodeURIComponent(event.id)}&skill=${encodeURIComponent(sk.slug)}`}
                  className="inline-flex items-center gap-1 rounded-xl border border-line-strong bg-surface px-3 py-1.5 text-xs font-semibold text-ink shadow-sm transition hover:border-accent hover:bg-accent hover:text-white"
                >
                  <PenTool className="h-3 w-3" />
                  {sk.label}
                </Link>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 4: INTERCONNECTED KNOWLEDGE NETWORK ==================== */}
      {activeTab === "network" && (
        <div className="space-y-5 pt-1">
          {/* Entities */}
          {event.entities_json.length > 0 && (
            <div>
              <div className="mb-2 text-xs font-bold text-ink-3">关联实体档案</div>
              <div className="flex flex-wrap gap-2">
                {event.entities_json.map((ent) => (
                  <div key={ent} className="inline-flex items-center rounded-lg border border-line bg-subtle/60 text-xs">
                    {onSelectEntity && (
                      <button
                        type="button"
                        onClick={() => onSelectEntity(ent)}
                        className="px-2.5 py-1 font-semibold text-ink hover:text-accent-fg"
                      >
                        筛选 #{ent}
                      </button>
                    )}
                    <Link
                      href={`/entities/${encodeURIComponent(ent)}`}
                      className="border-l border-line px-2 py-1 text-[11px] text-ink-3 hover:text-accent-fg"
                    >
                      档案 →
                    </Link>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Related Events */}
          {event.related_events?.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-bold text-ink-3">同主题近期动态（点击原位切换阅读）</div>
              {event.related_events.map((rel) => {
                const rCred = CREDIBILITY_META[rel.credibility_status] || CREDIBILITY_META.unverified;
                const card = (
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-line bg-subtle/40 px-4 py-3 text-left transition hover:border-accent/50 hover:bg-subtle">
                    <div className="min-w-0">
                      <div className="line-clamp-1 text-sm font-semibold text-ink">
                        {rel.title_zh || rel.title}
                      </div>
                      <div className="mt-0.5 text-[11px] text-ink-3">
                        {rCred.label} · {formatRelativeTime(rel.last_activity_at)}
                      </div>
                    </div>
                    <ArrowUpRight className="h-4 w-4 shrink-0 text-ink-3" />
                  </div>
                );
                return onSelectEventId ? (
                  <button key={rel.id} type="button" onClick={() => onSelectEventId(rel.id)} className="block w-full">
                    {card}
                  </button>
                ) : (
                  <Link key={rel.id} href={`/events/${rel.id}`} className="block">
                    {card}
                  </Link>
                );
              })}
            </div>
          )}

          {/* Related Repos */}
          {event.related_repos?.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-bold text-ink-3">相关 GitHub 开源仓库</div>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {event.related_repos.map((r) => (
                  <div key={r.repo} className="rounded-xl border border-line bg-subtle/40 p-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <a
                        href={r.repo_url}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono-num text-xs font-bold text-teal-800 hover:underline dark:text-teal-300"
                      >
                        {r.repo}
                      </a>
                      {r.stars > 0 && (
                        <span className="font-mono-num text-[11px] text-ink-3">★ {formatCompactNumber(r.stars)}</span>
                      )}
                    </div>
                    {r.about_zh && (
                      <p className="mt-1 line-clamp-2 text-xs text-ink-2">{r.about_zh}</p>
                    )}
                    <div className="mt-2 flex items-center gap-3 text-[11px] font-semibold">
                      {onSelectEventId ? (
                        <button
                          type="button"
                          onClick={() => onSelectEventId(r.event_id)}
                          className="text-accent-fg hover:underline"
                        >
                          查看项目 →
                        </button>
                      ) : (
                        <Link href={`/events/${r.event_id}`} className="text-accent-fg hover:underline">
                          查看项目 →
                        </Link>
                      )}
                      <Link
                        href={`/studio?event=${encodeURIComponent(r.event_id)}&skill=github-repo-review`}
                        className="text-ink-2 hover:text-accent-fg"
                      >
                        写测评 ↗
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
