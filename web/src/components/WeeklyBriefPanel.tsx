"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  CalendarRange,
  Check,
  ChevronLeft,
  ChevronRight,
  Compass,
  Copy,
  Download,
  Flame,
  LoaderCircle,
  PenLine,
  RefreshCw,
  Repeat2,
  Sparkles,
  Zap,
} from "lucide-react";
import { ADMIN_BASE, apiFetch, CREDIBILITY_META, formatRelativeTime } from "@/lib/api";
import { intradayMaterial, intradayStory } from "@/app/digest/issue";
import type { IntradayBriefItem, WeeklyBriefResponse } from "@/lib/types";

export function WeeklyBriefPanel({
  initialWeekly,
  initialWeek = "",
}: {
  initialWeekly: WeeklyBriefResponse | null;
  initialWeek?: string;
}) {
  const { push } = usePageNavigation();
  const [data, setData] = useState<WeeklyBriefResponse | null>(initialWeekly);
  const [weekKey, setWeekKey] = useState<string>(
    initialWeek || initialWeekly?.active_week || "current"
  );
  const [loading, setLoading] = useState<boolean>(!initialWeekly);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [activeQuickGroup, setActiveQuickGroup] = useState<string>("all");
  const pendingRef = useRef<AbortController | null>(null);

  async function loadWeek(nextWeek: string) {
    pendingRef.current?.abort();
    const controller = new AbortController();
    pendingRef.current = controller;
    setLoading(true);
    setError("");
    try {
      const qs = nextWeek && nextWeek !== "current" ? `?week=${encodeURIComponent(nextWeek)}` : "";
      const res = await apiFetch(`/api/editions/weekly${qs}`, {
        cache: "no-store",
        signal: controller.signal,
      });
      if (!res.ok) throw new Error();
      const json: WeeklyBriefResponse = await res.json();
      if (controller.signal.aborted) return;
      setData(json);
      setWeekKey(json.active_week);
      setActiveQuickGroup("all");
    } catch {
      if (!controller.signal.aborted) {
        setError("加载周报失败，请重试。");
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  useEffect(() => {
    if (!initialWeekly) {
      void loadWeek(initialWeek || "current");
    }
    return () => pendingRef.current?.abort();
  }, []);

  const weeks = data?.available_weeks || [];
  const currentIdx = weeks.findIndex((w) => w.week_key === (data?.active_week || weekKey));
  const weekly = data?.weekly || null;

  const allHeadlineAndThemeStories = useMemo(() => {
    if (!weekly) return [];
    const seen = new Set<string>();
    const out: ReturnType<typeof intradayStory>[] = [];
    for (const item of [...weekly.headlines, ...weekly.themes.flatMap((t) => t.items)]) {
      if (seen.has(item.event_id)) continue;
      seen.add(item.event_id);
      out.push(intradayStory(item));
    }
    return out;
  }, [weekly]);

  function sendToStudio(items: IntradayBriefItem[], title: string, skillSlug = "wechat-deep-article") {
    const stories = items.map(intradayStory);
    if (!stories.length || loading) return;
    const material = intradayMaterial(stories, title, window.location.origin);
    try {
      const key = crypto.randomUUID();
      sessionStorage.setItem(
        "aihot.studio.brief.v1." + key,
        JSON.stringify({ ...material, createdAt: Date.now(), admin: Boolean(ADMIN_BASE) })
      );
      push(`/studio?brief=${encodeURIComponent(key)}&skill=${encodeURIComponent(skillSlug)}`);
    } catch {
      setError("此标签页无法暂存素材，请先复制 Markdown 到发帖工坊粘贴。");
    }
  }

  async function copyMarkdown() {
    if (!weekly?.markdown) return;
    const absMd = weekly.markdown.replace(
      /\]\(\/(events|topics|insights)\/([^)]+)\)/gi,
      `](${window.location.origin}/$1/$2)`
    );
    try {
      await navigator.clipboard.writeText(absMd);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt("请手动复制周报 Markdown", absMd);
    }
  }

  function downloadMarkdown() {
    if (!weekly?.markdown) return;
    const absMd = weekly.markdown.replace(
      /\]\(\/(events|topics|insights)\/([^)]+)\)/gi,
      `](${window.location.origin}/$1/$2)`
    );
    const blob = new Blob([absMd], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `aihot-weekly-${weekly.week_key}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  if (!weekly) {
    return (
      <div className="py-14 text-center text-sm text-ink-3">
        {loading ? "正在按行业主线重组本周 AI 周报…" : error || "暂无周报数据"}
        {error && !loading && (
          <button type="button" className="ml-2 text-accent-fg hover:underline" onClick={() => void loadWeek(weekKey)}>
            重试
          </button>
        )}
      </div>
    );
  }

  const quickGroups = weekly.quick_scan.filter(
    (g) => activeQuickGroup === "all" || g.group_key === activeQuickGroup
  );

  return (
    <div className="space-y-6 pt-3">
      {/* Top Week Control Bar + Funnel Telemetry */}
      <div className="rounded-xl border border-line bg-subtle/65 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-lg bg-accent-soft px-2.5 py-1 text-xs font-semibold text-accent-fg">
              <CalendarRange size={14} />
              {weekly.week_key} · {weekly.date_range_label}
              {weekly.is_in_progress && "（进行中）"}
            </span>
            {weeks.length > 0 && (
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  aria-label="上一周"
                  disabled={loading || currentIdx < 0 || currentIdx >= weeks.length - 1}
                  onClick={() => void loadWeek(weeks[currentIdx + 1].week_key)}
                  className="tool-button h-8 w-8 border border-line bg-surface disabled:opacity-40"
                >
                  <ChevronLeft size={15} />
                </button>
                <select
                  aria-label="选择周报期数"
                  disabled={loading}
                  value={weekly.week_key}
                  onChange={(e) => void loadWeek(e.target.value)}
                  className="h-8 rounded-lg border border-line bg-surface px-2.5 text-xs text-ink"
                >
                  {weeks.map((w) => (
                    <option key={w.week_key} value={w.week_key}>
                      {w.label} · {w.event_count} 起
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  aria-label="下一周"
                  disabled={loading || currentIdx <= 0}
                  onClick={() => void loadWeek(weeks[currentIdx - 1].week_key)}
                  className="tool-button h-8 w-8 border border-line bg-surface disabled:opacity-40"
                >
                  <ChevronRight size={15} />
                </button>
              </div>
            )}
            <button
              type="button"
              disabled={loading}
              onClick={() => void loadWeek(weekly.week_key)}
              title="刷新本周周报"
              className="tool-button h-8 w-8 border border-line bg-surface"
            >
              {loading ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <button
              type="button"
              onClick={() => void copyMarkdown()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink-2 hover:text-accent-fg"
            >
              {copied ? <Check size={13} className="text-emerald-600" /> : <Copy size={13} />}
              {copied ? "已复制 MD" : "复制 Markdown"}
            </button>
            <button
              type="button"
              onClick={downloadMarkdown}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink-2 hover:text-accent-fg"
            >
              <Download size={13} />
              下载 .md
            </button>
            {allHeadlineAndThemeStories.length > 0 && (
              <>
                <button
                  type="button"
                  onClick={() =>
                    sendToStudio(
                      weekly.headlines.concat(weekly.themes.flatMap((t) => t.items.slice(0, 2))).slice(0, 10),
                      `本周 AI 大事深度盘点（${weekly.week_key} · ${weekly.date_range_label}）`,
                      "wechat-deep-article"
                    )
                  }
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3 font-semibold text-white hover:brightness-95"
                >
                  <PenLine size={13} />
                  写本周盘点长文
                </button>
                <button
                  type="button"
                  onClick={() =>
                    sendToStudio(
                      weekly.headlines.slice(0, 6),
                      `本周 AI 核心动态 Thread（${weekly.week_key}）`,
                      "x-thread-deep"
                    )
                  }
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-accent/35 bg-accent-soft px-2.5 font-semibold text-accent-fg hover:brightness-95"
                >
                  <Sparkles size={13} />
                  写 X Thread
                </button>
              </>
            )}
          </div>
        </div>

        {weekly.window_note && (
          <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">{weekly.window_note}</p>
        )}
        {error && <p role="alert" className="mt-2 text-xs text-rose-600 dark:text-rose-300">{error}</p>}

        {/* Funnel Stats */}
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1.5 border-t border-line pt-3 text-xs text-ink-2">
          <span>
            扫描周内事件 <strong className="tabular-nums text-ink">{weekly.stats.scanned_events}</strong>
          </span>
          <span>
            保留精选 <strong className="tabular-nums text-ink">{weekly.stats.retained_events}</strong>
          </span>
          <span>
            官方/代码核实 <strong className="tabular-nums text-emerald-700 dark:text-emerald-300">{weekly.stats.verified_count}</strong>
          </span>
          <span>
            重组主线 <strong className="tabular-nums text-ink">{weekly.stats.theme_count}</strong> 条
          </span>
          <span>
            关联一手速递 <strong className="tabular-nums text-accent-fg">{weekly.stats.express_scanned}</strong> 条
          </span>
          <Link href="/topics" className="ml-auto inline-flex items-center gap-1 font-medium text-accent-fg hover:underline">
            <Compass size={13} />
            查看全部专题追踪
          </Link>
        </div>
      </div>

      {/* Layer 1: Weekly Headlines */}
      {weekly.headlines.length > 0 && (
        <section aria-label="本周核心头条" className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-ink">一、本周核心头条</h2>
            <span className="text-xs text-ink-3">高核实度与高行业影响力事件优先</span>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {weekly.headlines.map((item, idx) => {
              const cred = CREDIBILITY_META[item.credibility_status] ?? CREDIBILITY_META.unverified;
              return (
                <article
                  key={item.event_id}
                  className="flex flex-col justify-between rounded-xl border border-line bg-surface p-4"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
                      <span className="font-mono font-bold text-accent-fg">0{idx + 1}</span>
                      <span className="inline-flex items-center gap-1">
                        <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
                        {item.credibility_label}
                      </span>
                      <span>·</span>
                      <span className="truncate">{item.source_name}</span>
                      <span className="ml-auto shrink-0">{formatRelativeTime(item.published_at)}</span>
                    </div>
                    <Link
                      href={`/events/${item.event_id}`}
                      className="mt-1.5 block text-[15px] font-bold leading-6 text-ink hover:text-accent-fg"
                    >
                      {item.title}
                    </Link>
                    {item.summary && (
                      <p className="mt-1.5 line-clamp-3 text-sm leading-6 text-ink-2">{item.summary}</p>
                    )}
                    {item.hard_signals.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {item.hard_signals.slice(0, 3).map((sig, i) => (
                          <span key={i} className="rounded bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink-2">
                            {sig}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-line pt-2.5 text-xs">
                    <Link
                      href={`/insights/${item.event_id}`}
                      className="inline-flex items-center gap-1 font-medium text-teal-700 hover:underline dark:text-teal-300"
                    >
                      <BookOpen size={12} />
                      深度解读
                    </Link>
                    {item.express_post_id && (
                      <Link
                        href={`/express?post=${encodeURIComponent(item.express_post_id)}`}
                        className="inline-flex items-center gap-1 text-accent-fg hover:underline"
                      >
                        <Zap size={12} />
                        对应速递
                      </Link>
                    )}
                    <button
                      type="button"
                      onClick={() => sendToStudio([item], item.title)}
                      className="inline-flex items-center gap-1 font-medium text-ink-2 hover:text-accent-fg"
                    >
                      <PenLine size={12} />
                      写这条
                    </button>
                    {item.primary_url && (
                      <a
                        href={item.primary_url}
                        target="_blank"
                        rel="noreferrer"
                        className="ml-auto inline-flex items-center gap-0.5 text-ink-3 hover:text-accent-fg"
                      >
                        原文 <ArrowUpRight size={12} />
                      </a>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        </section>
      )}

      {/* Layer 2: Thematic Industry Storylines */}
      {weekly.themes.length > 0 && (
        <section aria-label="按主题重组的本周主线" className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-ink">二、按行业主题重组的本周脉络</h2>
            <span className="text-xs text-ink-3">每条主线可直达长期专题档案或打包创作</span>
          </div>
          <div className="space-y-4">
            {weekly.themes.map((theme) => (
              <article
                key={theme.slug}
                className="rounded-xl border border-line bg-surface p-4 sm:p-5"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className="h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{ backgroundColor: theme.accent }}
                      />
                      <Link
                        href={`/topics/${encodeURIComponent(theme.slug)}`}
                        className="text-base font-bold text-ink hover:text-accent-fg"
                      >
                        {theme.title}
                      </Link>
                      <span className="rounded-full bg-subtle px-2 py-0.5 text-[11px] font-medium tabular-nums text-ink-2">
                        {theme.event_count} 起进展 · {theme.verified_count} 起核实
                      </span>
                      {theme.express_count > 0 && (
                        <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium tabular-nums text-accent-fg">
                          {theme.express_count} 条速递
                        </span>
                      )}
                    </div>
                    <p className="mt-1.5 text-xs leading-5 text-ink-2">{theme.lead_summary}</p>
                  </div>

                  <div className="flex shrink-0 items-center gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() =>
                        sendToStudio(
                          theme.items,
                          `周报主线 · ${theme.title}（${weekly.week_key}）`
                        )
                      }
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-line bg-subtle px-2.5 font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
                    >
                      <PenLine size={12} />
                      带此主线写稿
                    </button>
                    <Link
                      href={`/topics/${encodeURIComponent(theme.slug)}`}
                      className="inline-flex h-8 items-center gap-1 rounded-lg bg-accent-soft px-2.5 font-semibold text-accent-fg hover:brightness-95"
                    >
                      长期追踪
                      <ArrowRight size={12} />
                    </Link>
                  </div>
                </div>

                <ul className="mt-3 divide-y divide-line border-t border-line">
                  {theme.items.map((item) => {
                    const cred = CREDIBILITY_META[item.credibility_status] ?? CREDIBILITY_META.unverified;
                    return (
                      <li key={item.event_id} className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1 py-2.5 text-sm">
                        <span className={`h-1.5 w-1.5 shrink-0 translate-y-[-1px] rounded-full ${cred.dotClass}`} />
                        <Link
                          href={`/events/${item.event_id}`}
                          className="font-semibold text-ink hover:text-accent-fg"
                        >
                          {item.title}
                        </Link>
                        <span className="text-xs text-ink-3">
                          {item.source_name} · {formatRelativeTime(item.published_at)}
                        </span>
                        <div className="ml-auto flex shrink-0 items-center gap-2.5 text-xs">
                          <Link
                            href={`/insights/${item.event_id}`}
                            className="text-teal-700 hover:underline dark:text-teal-300"
                          >
                            解读
                          </Link>
                          {item.primary_url && (
                            <a
                              href={item.primary_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-0.5 text-ink-3 hover:text-accent-fg"
                            >
                              原文<ArrowUpRight size={11} />
                            </a>
                          )}
                        </div>
                        {item.summary && (
                          <p className="w-full pl-4 text-xs leading-5 text-ink-2">{item.summary}</p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </article>
            ))}
          </div>
        </section>
      )}

      {/* Layer 3: Top Express + Deep Insights */}
      {(weekly.top_express.length > 0 || weekly.deep_insights.length > 0) && (
        <section className="grid gap-5 lg:grid-cols-2">
          {/* Top Express */}
          <div className="rounded-xl border border-line bg-surface p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 text-sm font-bold text-ink">
                <Zap size={15} className="text-accent-fg" />
                三、本周热传一手速递
              </h2>
              <Link href="/express" className="text-xs font-medium text-accent-fg hover:underline">
                全部速递 →
              </Link>
            </div>
            <div className="divide-y divide-line">
              {weekly.top_express.length === 0 ? (
                <p className="py-8 text-center text-xs text-ink-3">本周暂无速递记录</p>
              ) : (
                weekly.top_express.slice(0, 6).map((ep) => (
                  <article key={ep.id} className="py-2.5 [overflow-wrap:anywhere]">
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-ink-3">
                      <span className="font-semibold text-ink">{ep.author_name}</span>
                      <span>@{ep.author_handle}</span>
                      <span className="rounded bg-subtle px-1.5 py-0.5 text-ink-2">{ep.express_category_label}</span>
                      {ep.repost_accounts_count > 0 && (
                        <span className="inline-flex items-center gap-0.5 text-amber-700 dark:text-amber-300">
                          <Repeat2 size={11} />
                          {ep.repost_accounts_count} 转发
                        </span>
                      )}
                      <span className="ml-auto">{formatRelativeTime(ep.published_at)}</span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-xs leading-5 text-ink-2">
                      {ep.translated_text}
                    </p>
                    <div className="mt-1.5 flex items-center gap-3 text-[11px]">
                      <Link href={`/express?post=${encodeURIComponent(ep.id)}`} className="text-accent-fg hover:underline">
                        定位速递
                      </Link>
                      <a href={ep.canonical_url} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-0.5 text-ink-3 hover:text-accent-fg">
                        原帖<ArrowUpRight size={11} />
                      </a>
                    </div>
                  </article>
                ))
              )}
            </div>
          </div>

          {/* Deep Insights */}
          <div className="rounded-xl border border-line bg-surface p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 text-sm font-bold text-ink">
                <BookOpen size={15} className="text-teal-600 dark:text-teal-400" />
                四、本周精选深度解读
              </h2>
              <Link href="/insights" className="text-xs font-medium text-teal-700 hover:underline dark:text-teal-300">
                全部解读 →
              </Link>
            </div>
            <div className="divide-y divide-line">
              {weekly.deep_insights.length === 0 ? (
                <p className="py-8 text-center text-xs text-ink-3">本周暂无深度解读</p>
              ) : (
                weekly.deep_insights.map((ins) => (
                  <article key={ins.event_id} className="py-2.5">
                    <div className="flex items-center gap-2 text-[11px] text-ink-3">
                      <span>{ins.credibility_label}</span>
                      <span>·</span>
                      <span>{ins.category_label}</span>
                      <span className="ml-auto">约 {ins.reading_minutes} 分钟</span>
                    </div>
                    <Link
                      href={`/insights/${ins.event_id}`}
                      className="mt-1 block text-sm font-semibold leading-5 text-ink hover:text-accent-fg"
                    >
                      {ins.title}
                    </Link>
                    <p className="mt-1 line-clamp-2 text-xs leading-5 text-ink-2">{ins.subtitle}</p>
                  </article>
                ))
              )}
            </div>
          </div>
        </section>
      )}

      {/* Layer 4: Quick Scan */}
      {weekly.quick_scan.length > 0 && (
        <section aria-label="本周其余要闻速查" className="rounded-xl border border-line bg-surface p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
            <h2 className="text-sm font-bold text-ink">五、本周分类速查</h2>
            <div className="flex flex-wrap gap-1.5 text-xs">
              <button
                type="button"
                onClick={() => setActiveQuickGroup("all")}
                aria-pressed={activeQuickGroup === "all"}
                className={`rounded-full px-2.5 py-0.5 font-medium ${
                  activeQuickGroup === "all" ? "bg-accent text-white" : "bg-subtle text-ink-2 hover:text-ink"
                }`}
              >
                全部
              </button>
              {weekly.quick_scan.map((g) => (
                <button
                  key={g.group_key}
                  type="button"
                  onClick={() => setActiveQuickGroup(g.group_key)}
                  aria-pressed={activeQuickGroup === g.group_key}
                  className={`rounded-full px-2.5 py-0.5 font-medium ${
                    activeQuickGroup === g.group_key ? "bg-accent text-white" : "bg-subtle text-ink-2 hover:text-ink"
                  }`}
                >
                  {g.group_label} ({g.count})
                </button>
              ))}
            </div>
          </div>

          <div className="mt-3 space-y-4">
            {quickGroups.map((g) => (
              <div key={g.group_key}>
                <h3 className="mb-1.5 text-xs font-bold text-ink-3">{g.group_label}</h3>
                <ul className="divide-y divide-line">
                  {g.items.map((item) => (
                    <li key={item.event_id} className="flex flex-wrap items-center gap-2 py-2 text-xs">
                      <span className="inline-flex items-center gap-0.5 tabular-nums text-amber-600 dark:text-amber-400">
                        <Flame size={11} />
                        {Math.round(item.heat_score)}
                      </span>
                      <Link href={`/events/${item.event_id}`} className="min-w-0 flex-1 font-medium text-ink hover:text-accent-fg">
                        {item.title}
                      </Link>
                      <span className="text-ink-3">{item.source_name}</span>
                      {item.primary_url && (
                        <a href={item.primary_url} target="_blank" rel="noreferrer" className="text-ink-3 hover:text-accent-fg">
                          <ArrowUpRight size={12} />
                        </a>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
