"use client";

import { useEffect, useRef, useState } from "react";
import { usePersonalAI } from "@/components/PersonalAI";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  AlertTriangle,
  ArrowUpRight,
  ArrowDownUp,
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
  const [newestFirst, setNewestFirst] = useState(false);
  const [allSources, setAllSources] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const personal = usePersonalAI();
  const [personalAnalysis, setPersonalAnalysis] = useState("");
  const personalRequest = useRef<AbortController | null>(null);
  useEffect(() => {
    setPersonalAnalysis("");
    setAnalyzing(false);
    return () => personalRequest.current?.abort();
  }, [event.id, personal.generate]);
  const [archiving, setArchiving] = useState(false);
  const [splittingId, setSplittingId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const copyTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(copyTimer.current), []);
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

  const bullets =
    ai?.verified_facts && ai.verified_facts.length > 0
      ? ai.verified_facts
      : brief?.key_takeaways_zh || [];

  const body = brief?.detailed_paragraphs_zh?.length
    ? brief.detailed_paragraphs_zh
    : [event.summary_zh || event.summary];
  const title = event.title_zh || event.title;
  const summary = oneLiner?.trim() !== title.trim() ? oneLiner?.trim() : "";
  const paragraphs = body.filter((p) => p && p.trim() !== summary && p.trim() !== title.trim());
  const factBullets = bullets.filter(item => item.trim() !== summary && !paragraphs.some(p => p.includes(item.trim())));
  const timeline = [...event.timeline].sort((a, b) =>
    (Date.parse(a.item.published_at) - Date.parse(b.item.published_at)) * (newestFirst ? -1 : 1));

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

  const opinionCount = opinions.length + (practicalOpinions.length ? 0 : event.related_discussions.length) +
    (ai?.alternative_perspectives?.length || 0) + (ai?.omissions?.length || 0);
  const networkCount = event.entities_json.length + (event.related_events?.length || 0) + (event.related_repos?.length || 0);
  const sidebar = !showStandaloneLink && networkCount > 0;
  useEffect(() => {
    if (!sidebar || activeTab !== "network") return;
    const desktop = window.matchMedia("(min-width: 1024px)");
    function resetTab() { if (desktop.matches) setActiveTab("facts"); }
    desktop.addEventListener("change", resetTab);
    return () => desktop.removeEventListener("change", resetTab);
  }, [sidebar, activeTab]);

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
    if (PUBLIC_SITE) {
      const controller = new AbortController();
      personalRequest.current = controller;
      try {
        const material = {
          title: event.title_zh || event.title,
          summary: event.summary_zh || event.summary,
          reports: event.timeline.slice(0, 8).map(({ item }) => ({
            source: item.source_name, title: item.title_zh || item.title,
            excerpt: (item.excerpt_zh || item.excerpt || "").slice(0, 1000), date: item.published_at,
          })),
        };
        const answer = await personal.generate(
          "用中文简要解读新闻：说明核心变化、证据与分歧、潜在影响和待确认事项。区分报道事实与推测，不添加材料之外的事实。",
          JSON.stringify(material), controller.signal
        );
        if (!controller.signal.aborted) setPersonalAnalysis(answer);
      } catch (error) {
        if (!controller.signal.aborted) {
          setFeedback({ type: "err", text: error instanceof Error ? error.message : "个人 AI 解读失败。" });
        }
      } finally {
        if (personalRequest.current === controller) setAnalyzing(false);
      }
      return;
    }
    try {
      const res = await apiFetch(`/api/events/${event.id}/analyze`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setFeedback({ type: "err", text: data.detail || "AI 精炼失败，请检查设置页配置" });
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
    try {
      await navigator.clipboard.writeText(text);
      setFeedback(null);
      setCopiedId(key);
      window.clearTimeout(copyTimer.current);
      copyTimer.current = window.setTimeout(() => setCopiedId(null), 1600);
    } catch {
      setFeedback({ type: "err", text: "无法复制，请检查浏览器的剪贴板权限。" });
    }
  }

  return (
    <article className={`min-w-0 [overflow-wrap:anywhere] ${sidebar ? "lg:grid lg:grid-cols-[minmax(0,1fr)_288px] lg:items-start lg:gap-10 xl:grid-cols-[minmax(0,1fr)_320px] xl:gap-14" : ""}`}>
      <div className="min-w-0 space-y-5">
      <header className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-3 text-xs font-medium">
            <span className="text-accent-fg">{catLabel}</span>
            <span className="h-3 w-px bg-line" />
            <span className="inline-flex items-center gap-1.5 text-ink-2">
              <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
              {cred.label}
            </span>
          </div>
          <div className="flex items-center gap-1">
            <button type="button" className="tool-button h-8 w-8"
              onClick={() => void copyChunk("link", new URL(`/events/${event.id}`, window.location.origin).href)}
              title={copiedId === "link" ? "链接已复制" : "复制事件链接"}>
              {copiedId === "link" ? <Check size={16} className="text-accent-fg" /> : <Link2 size={16} />}
            </button>
            <button
              type="button"
              onClick={() => toggleState({ bookmarked: !bookmarked })}
              aria-pressed={bookmarked}
              title={bookmarked ? "取消收藏" : "收藏"}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent-fg"
            >
              <Bookmark className={`h-4 w-4 ${bookmarked ? "fill-current" : ""}`} />
            </button>
            <button
              type="button"
              onClick={() => toggleState({ is_read: !isRead })}
              aria-pressed={isRead}
              title={isRead ? "标为未读" : "标为已读"}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent-fg"
            >
              <Check className="h-4 w-4" />
            </button>
            {!PUBLIC_SITE && (
              <button
                type="button"
                disabled={archiving}
                onClick={handleArchiveGlean}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink disabled:opacity-50"
                title="归档到知拾"
              >
                <BookMarked className="h-4 w-4" />
              </button>
            )}
            {showStandaloneLink && (
              <Link
                href={`/events/${event.id}`}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink"
                title="在独立页面阅读"
              >
                <ExternalLink className="h-4 w-4" />
              </Link>
            )}
          </div>
        </div>

        <div className="space-y-3">
          <h1 className="text-[22px] font-bold leading-[1.4] text-ink sm:text-[26px]">
            {title}
          </h1>
          {event.title_zh && event.title_zh !== event.title && (
            <p className="text-sm leading-relaxed text-ink-3">{event.title}</p>
          )}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
            <span className="font-medium text-ink-2">{event.source_names?.[0] || "AI HOT"}</span>
            <time className="inline-flex items-center gap-1" dateTime={event.last_activity_at}>
              <Clock className="h-3.5 w-3.5" />{formatRelativeTime(event.last_activity_at)}
            </time>
            {event.primary_url && (
              <a href={event.primary_url} target="_blank" rel="noreferrer"
                className="inline-flex items-center gap-1 font-medium text-accent-fg hover:underline">
                阅读原文 <ArrowUpRight className="h-3.5 w-3.5" />
              </a>
            )}
          </div>
        </div>

        {summary && (
          <div className="border-l-2 border-accent bg-accent-soft/50 px-4 py-3.5">
            <h2 className="flex items-center gap-1.5 text-xs font-semibold text-accent-fg">
              <FileText className="h-3.5 w-3.5" />{event.content_kind === "discourse" ? "原帖摘要" : "事件摘要"}
            </h2>
            <p className="mt-1.5 text-[15px] leading-7 text-ink">{summary}</p>
            {!!brief?.hard_signals?.length && (
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium text-ink-2">
                {brief.hard_signals.slice(0, 4).map((signal, index) => <span key={index}>{signal}</span>)}
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            href={`/studio?event=${encodeURIComponent(event.id)}${repo?.repo ? "&skill=github-repo-review" : "&skill=x-growth-content-engine"}`}
            className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-4 py-2.5 text-[13px] font-semibold text-white shadow-sm transition hover:opacity-90"
          >
            <PenTool className="h-3.5 w-3.5" />
            创作帖子
          </Link>

          {PUBLIC_SITE && !personal.configured ? (
            <Link href="/settings" className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong px-3 py-2.5 text-[13px] font-semibold hover:text-accent-fg">
              <Sparkles className="h-3.5 w-3.5 text-accent" />配置个人 AI
            </Link>
          ) : (
            <button
              type="button"
              disabled={analyzing}
              onClick={handleAnalyzeAI}
              title={PUBLIC_SITE ? `使用 ${personal.model}，由服务商计费` : undefined}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong bg-surface px-3.5 py-2.5 text-[13px] font-semibold text-ink transition hover:border-accent hover:text-accent-fg disabled:opacity-50"
            >
              <Sparkles className={`h-3.5 w-3.5 text-accent ${analyzing ? "animate-spin" : ""}`} />
              {PUBLIC_SITE ? (analyzing ? "正在解读..." : personalAnalysis ? "重新解读" : "个人 AI 解读")
                : analyzing ? "分析中..." : ai ? "重新分析" : "AI 分析"}
            </button>
          )}

          {PUBLIC_SITE && analyzing && (
            <button type="button" className="text-xs text-ink-2 hover:text-accent-fg" onClick={() => personalRequest.current?.abort()}>
              取消解读
            </button>
          )}
          {!PUBLIC_SITE && (
            <button
              type="button"
              disabled={enriching}
              onClick={handleDeepEnrich}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-2 text-xs font-medium text-ink-2 transition hover:text-ink disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${enriching ? "animate-spin" : ""}`} />
              {enriching ? "抓取中..." : "深挖原文"}
            </button>
          )}
        </div>

        {PUBLIC_SITE && personalAnalysis && (
          <section aria-live="polite" className="border-l-2 border-accent pl-3">
            <h2 className="break-all text-xs font-semibold text-accent-fg">个人解读 · {personal.model}</h2>
            <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-ink">{personalAnalysis}</p>
          </section>
        )}
        {feedback && (
          <div
            role={feedback.type === "ok" ? "status" : "alert"}
            className={`rounded-lg border px-3.5 py-2 text-xs ${
              feedback.type === "ok"
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
                : "border-rose-500/35 bg-rose-500/10 text-rose-800 dark:text-rose-200"
            }`}
          >
            {feedback.text}
          </div>
        )}
      </header>

      <nav aria-label="事件内容" className="flex items-center justify-between gap-2 overflow-x-auto border-b border-line sm:justify-start sm:gap-7">
        {([
          { id: "facts", label: event.content_kind === "discourse" ? "原帖" : "报道", icon: FileText, count: null },
          { id: "opinions", label: "观点", icon: MessageSquareQuote, count: opinionCount },
          { id: "reflections", label: "洞察", icon: Lightbulb, count: reflections.length },
          { id: "network", label: "关联", icon: Link2, count: networkCount },
        ] as const).filter(({ id }) => id !== "network" || networkCount > 0).map(({ id, label, icon: Icon, count }) => (
          <button
            key={id}
            type="button"
            aria-pressed={activeTab === id}
            onClick={() => setActiveTab(id)}
            className={`inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 border-transparent py-3 text-sm font-semibold text-ink-2 transition-colors hover:text-ink aria-pressed:border-accent aria-pressed:text-accent-fg ${sidebar && id === "network" ? "lg:hidden" : ""}`}
          >
            <Icon className="hidden h-4 w-4 sm:block" />
            {label}
            {count !== null && count > 0 && <span className="text-xs font-normal tabular-nums">{count}</span>}
          </button>
        ))}
      </nav>

      {activeTab === "facts" && (
        <div className="space-y-6">
          {factBullets.length > 0 && (
            <section>
              <h2 className="mb-3 flex items-center gap-2 text-base font-semibold text-ink">
                <ShieldCheck className="h-4 w-4 text-accent-fg" />{ai?.verified_facts?.length ? "已核实要点" : "内容要点"}
              </h2>
              <ol className="ml-5 list-decimal space-y-2 text-[15px] leading-7 text-ink marker:font-semibold marker:text-accent-fg">
                {factBullets.slice(0, 5).map((item, idx) => <li key={idx} className="pl-1">{item}</li>)}
              </ol>
            </section>
          )}

          {paragraphs.length > 0 && (
            <section className="space-y-3">
              <h2 className="text-base font-semibold text-ink">{event.content_kind === "discourse" ? "原帖内容" : brief?.full_text_fetched ? "原文精读" : "报道详情"}</h2>
              <div className="reading-prose space-y-4 text-ink">
                {paragraphs.map((para, idx) => <p key={idx}>{para}</p>)}
              </div>
            </section>
          )}
          {!factBullets.length && !paragraphs.length && !event.timeline.length && !repo?.repo && (
            <p className="text-sm leading-6 text-ink-3">暂无更多报道。</p>
          )}

          {/* GitHub Repository Card (Only when relevant) */}
          {repo && repo.repo && (
            <div className="border-t border-line pt-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <GitBranch className="h-4 w-4 text-accent-fg" />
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
                <div className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2">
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

          {event.timeline.length > 0 && (
            <section>
              <div className="flex items-center justify-between gap-2">
                <h2 className="flex items-center gap-2 text-base font-semibold text-ink">
                  来源记录 <span className="text-sm font-normal tabular-nums text-ink-3">{timeline.length}</span>
                </h2>
                {timeline.length > 1 && (
                  <button type="button" onClick={() => setNewestFirst(!newestFirst)}
                    className="inline-flex items-center gap-1.5 py-1 text-xs text-ink-2 hover:text-accent-fg">
                    <ArrowDownUp size={14} />{newestFirst ? "最新在前" : "最早在前"}
                  </button>
                )}
              </div>
              <div className="divide-y divide-line">
                {timeline.slice(0, allSources ? undefined : 5).map((entry) => (
                  <div
                    key={entry.item.id}
                    className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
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
                        className="mt-1 inline-flex max-w-full items-center gap-1 font-medium text-ink hover:text-accent-fg"
                      >
                        <span className="line-clamp-2">{entry.item.title_zh || entry.item.title}</span>
                        <ArrowUpRight className="h-3 w-3 shrink-0" />
                      </a>
                      {(entry.item.excerpt_zh || entry.item.excerpt) && (
                        <details className="mt-1.5 text-[13px] text-ink-2">
                          <summary className="w-fit cursor-pointer text-xs text-accent-fg hover:underline">查看摘录</summary>
                          <p className="mt-2 whitespace-pre-line border-l-2 border-line-strong pl-3 leading-6">
                            {entry.item.excerpt_zh || entry.item.excerpt}
                          </p>
                        </details>
                      )}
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
              {timeline.length > 5 && (
                <button type="button" aria-expanded={allSources} className="py-2 text-[13px] text-accent-fg"
                  onClick={() => setAllSources(!allSources)}>
                  {allSources ? "收起来源" : `查看全部 ${timeline.length} 条来源记录`}
                </button>
              )}
            </section>
          )}
        </div>
      )}


      {activeTab === "opinions" && (
        <div className="space-y-5 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-3">
            <span className="inline-flex items-center gap-1.5 text-base font-semibold text-ink">
              <MessageSquareQuote className="h-3.5 w-3.5" />
              社区观点
            </span>
            <Link href="/discourse" className="font-semibold text-accent-fg hover:underline">
              更多讨论 <ArrowUpRight className="inline h-3.5 w-3.5" />
            </Link>
          </div>

          {(ai?.omissions?.length || ai?.alternative_perspectives?.length || criticalOpinions.length > 0) && (
            <div className="space-y-3 border-l-2 border-line-strong pl-4">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-ink">
                <ThumbsDown className="h-3.5 w-3.5" />
                质疑与局限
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
                      className="border-t border-line py-3 text-sm leading-7 text-ink"
                    >
                      <div className="mb-1.5 flex items-center justify-between text-[11px]">
                        <span className="font-semibold text-rose-700 dark:text-rose-300">
                          @{op.author} · {op.source}
                        </span>
                        <a href={op.url} target="_blank" rel="noreferrer" className="text-ink-3 hover:text-accent-fg">
                          原帖 <ArrowUpRight className="inline h-3 w-3" />
                        </a>
                      </div>
                      <p>“{op.quote_zh}”</p>
                    </blockquote>
                  ))}
                </div>
              )}
            </div>
          )}

          {practicalOpinions.length > 0 ? (
            <div className="space-y-3">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-ink">
                <ThumbsUp className="h-3.5 w-3.5" />
                实测与反馈
              </div>
              <div className="divide-y divide-line">
                {practicalOpinions.map((op, idx) => (
                  <blockquote
                    key={idx}
                    className="py-3 text-sm leading-7 text-ink"
                  >
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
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
                        原帖 <ArrowUpRight className="h-3.5 w-3.5" />
                      </a>
                    </div>
                    <p>“{op.quote_zh}”</p>
                  </blockquote>
                ))}
              </div>
            </div>
          ) : event.related_discussions.length > 0 ? (
            <div className="divide-y divide-line">
              {event.related_discussions.map((d) => (
                <div key={d.id} className="py-4">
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
          ) : !opinionCount ? (
            <div className="py-8 text-center text-xs text-ink-3">
              该事件暂无匹配的社区讨论。
            </div>
          ) : null}
        </div>
      )}

      {activeTab === "reflections" && (
        <div className="space-y-5 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 text-base font-semibold text-ink">
              <Lightbulb className="h-3.5 w-3.5" />
              延伸思考
            </span>
            <span className="font-mono-num text-[11px] text-ink-3">
              {ai?.model_used ? `模型：${ai.model_used}` : "规则提炼"}
            </span>
          </div>

          <div className="divide-y divide-line">
            {reflections.length === 0 && (
              <p className="py-6 text-center text-xs text-ink-3">暂无相关洞察。</p>
            )}
            {reflections.map((ref, idx) => {
              const key = `ref-${idx}`;
              const copied = copiedId === key;
              return (
                <div
                  key={idx}
                  className="py-4"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-accent-fg">
                      {idx + 1} · {ref.angle}
                    </span>
                    <button
                      type="button"
                      onClick={() => void copyChunk(key, ref.text)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs text-ink-3 hover:bg-subtle hover:text-accent-fg"
                    >
                      {copied ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                      {copied ? "已复制" : "复制"}
                    </button>
                  </div>
                  <p className="reading-prose text-[14.5px] text-ink">{ref.text}</p>
                </div>
              );
            })}
          </div>

          {(ai?.industry_impact || ai?.watch_next || brief?.watch_next_zh) && (
            <div className="grid grid-cols-1 gap-5 border-t border-line pt-5 sm:grid-cols-2">
              <div>
                <div className="text-[11px] font-bold text-ink-3">行业影响</div>
                <p className="mt-1 text-xs leading-relaxed text-ink-2">
                  {ai?.industry_impact || brief?.industry_reflection_zh}
                </p>
              </div>
              <div>
                <div className="text-[11px] font-bold text-ink-3">后续关注</div>
                <p className="mt-1 text-xs leading-relaxed text-ink-2">
                  {ai?.watch_next || brief?.watch_next_zh}
                </p>
              </div>
            </div>
          )}

          <div className="space-y-3 border-t border-line pt-5">
            <div className="text-xs font-bold text-ink">创作模板</div>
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
                  className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-3 py-2 text-xs font-medium text-ink transition hover:border-accent hover:bg-accent hover:text-white"
                >
                  <PenTool className="h-3 w-3" />
                  {sk.label}
                </Link>
              ))}
            </div>
          </div>
        </div>
      )}

      </div>
      {(activeTab === "network" || sidebar) && (
        <aside aria-label="关联内容" className={`min-w-0 space-y-6 pt-5 ${sidebar ? "lg:block lg:border-l lg:border-line lg:pl-6 lg:pt-2" : ""} ${activeTab === "network" ? "" : "hidden"}`}>
          {event.entities_json.length > 0 && (
            <div>
              <h2 className="mb-3 text-sm font-semibold text-ink">相关实体</h2>
              <div className="flex flex-wrap gap-2">
                {event.entities_json.map((ent) => (
                  <div key={ent} className="inline-flex max-w-full items-center rounded-lg bg-subtle text-xs">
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
                      className="inline-flex items-center gap-1 border-line px-2.5 py-1.5 text-xs text-ink-2 hover:text-accent-fg"
                    >
                      {onSelectEntity ? "档案" : ent}<ArrowUpRight className="h-3 w-3 shrink-0" />
                    </Link>
                  </div>
                ))}
              </div>
            </div>
          )}

          {event.related_events?.length > 0 && (
            <div className="space-y-2">
              <h2 className="text-sm font-semibold text-ink">相关动态</h2>
              {event.related_events.map((rel) => {
                const rCred = CREDIBILITY_META[rel.credibility_status] || CREDIBILITY_META.unverified;
                const card = (
                  <div className="flex items-center justify-between gap-3 border-b border-line py-3 text-left transition hover:bg-subtle">
                    <div className="min-w-0">
                      <div className="line-clamp-2 text-sm font-medium text-ink">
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

          {event.related_repos?.length > 0 && (
            <div className="space-y-2">
              <h2 className="text-sm font-semibold text-ink">相关开源项目</h2>
              <div className="divide-y divide-line">
                {event.related_repos.map((r) => (
                  <div key={r.repo} className="py-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <a
                        href={r.repo_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sm font-semibold text-accent-fg hover:underline"
                      >
                        {r.repo}
                      </a>
                      {r.stars > 0 && (
                        <span className="inline-flex shrink-0 items-center gap-1 text-xs tabular-nums text-ink-3"><Star className="h-3 w-3" /> {formatCompactNumber(r.stars)}</span>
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
                          查看项目 <ArrowUpRight className="inline h-3 w-3" />
                        </button>
                      ) : (
                        <Link href={`/events/${r.event_id}`} className="text-accent-fg hover:underline">
                          查看项目 <ArrowUpRight className="inline h-3 w-3" />
                        </Link>
                      )}
                      <Link
                        href={`/studio?event=${encodeURIComponent(r.event_id)}&skill=github-repo-review`}
                        className="text-ink-2 hover:text-accent-fg"
                      >
                        写测评 <PenTool className="inline h-3 w-3" />
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </aside>
      )}
    </article>
  );
}
