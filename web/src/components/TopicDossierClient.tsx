"use client";

import { useEffect, useMemo, useState } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import {
  ArrowLeft,
  ArrowUpRight,
  Bookmark,
  BookOpen,
  CalendarRange,
  Check,
  ChevronRight,
  Compass,
  Flame,
  GitBranch,
  LoaderCircle,
  MessageSquareText,
  Network,
  PenLine,
  Plus,
  Repeat2,
  Search,
  Star,
  TrendingUp,
  X,
  Zap,
} from "lucide-react";
import { ADMIN_BASE, apiFetch, CREDIBILITY_META, formatRelativeTime, PUBLIC_SITE } from "@/lib/api";
import { saveReadingState, useReadingState } from "@/lib/reading";
import { intradayMaterial, intradayStory } from "@/app/digest/issue";
import type { EventCard, TopicDossierResponse } from "@/lib/types";

const FOLLOWED_TOPICS_KEY = "aihot.topics.followed.v1";
const DAY_WINDOWS = [14, 30, 60, 90] as const;

const dayFmt = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "long", day: "numeric" });
const timeFmt = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

type DossierTab = "timeline" | "express" | "insights" | "repos";

export function TopicDossierClient({ initialDossier }: { initialDossier: TopicDossierResponse }) {
  const { push } = usePageNavigation();
  const reading = useReadingState();

  const [dossier, setDossier] = useState<TopicDossierResponse>(initialDossier);
  const [days, setDays] = useState<number>(initialDossier.days || 60);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState<DossierTab>("timeline");
  const [eventFilter, setEventFilter] = useState<"全部" | "已核实" | "社区" | "开源">("全部");
  const [query, setQuery] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [isFollowed, setIsFollowed] = useState(false);

  useEffect(() => {
    try {
      const raw = JSON.parse(localStorage.getItem(FOLLOWED_TOPICS_KEY) || "[]");
      if (Array.isArray(raw)) {
        setIsFollowed(raw.some((item) => item?.key === dossier.slug));
      }
    } catch {
      setIsFollowed(false);
    }
  }, [dossier.slug]);

  function toggleFollow() {
    try {
      const raw = JSON.parse(localStorage.getItem(FOLLOWED_TOPICS_KEY) || "[]");
      const list = Array.isArray(raw) ? raw : [];
      const exists = list.some((item) => item?.key === dossier.slug);
      const next = exists
        ? list.filter((item) => item?.key !== dossier.slug)
        : [{ key: dossier.slug, label: dossier.title, kind: dossier.kind }, ...list];
      localStorage.setItem(FOLLOWED_TOPICS_KEY, JSON.stringify(next));
      setIsFollowed(!exists);
    } catch {
      setIsFollowed((v) => !v);
    }
  }

  async function changeDays(nextDays: number) {
    setDays(nextDays);
    setLoading(true);
    setNotice("");
    try {
      const res = await apiFetch(
        `/api/topics/${encodeURIComponent(dossier.slug)}?days=${nextDays}&limit=80`,
        { cache: "no-store" }
      );
      if (!res.ok) throw new Error();
      const json: TopicDossierResponse = await res.json();
      setDossier(json);
    } catch {
      setNotice("时间窗口更新失败，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }

  function sendTopicToStudio(skillSlug = "wechat-deep-article") {
    const items = dossier.studio_brief_items.map(intradayStory);
    if (!items.length) {
      setNotice("当前专题暂无可打包的已核实新闻素材。");
      return;
    }
    const material = intradayMaterial(items, `专题深度梳理 · ${dossier.title}（近 ${dossier.days} 天）`, window.location.origin);
    try {
      const key = crypto.randomUUID();
      sessionStorage.setItem(
        "aihot.studio.brief.v1." + key,
        JSON.stringify({ ...material, createdAt: Date.now(), admin: Boolean(ADMIN_BASE) })
      );
      push(`/studio?brief=${encodeURIComponent(key)}&skill=${encodeURIComponent(skillSlug)}`);
    } catch {
      setNotice("当前浏览器不支持暂存素材，请手动复制后前往发帖工坊。");
    }
  }

  const needle = query.trim().toLowerCase();

  const groupedEvents = useMemo(() => {
    const dates = new Map<string, EventCard[]>();
    for (const ev of dossier.events) {
      if (eventFilter === "已核实" && !["official_confirmed", "code_verified", "multi_source"].includes(ev.credibility_status)) {
        continue;
      }
      if (eventFilter === "社区" && ev.content_kind !== "discourse") continue;
      if (eventFilter === "开源" && !ev.has_repo_intel && !ev.deep_brief_json?.repo_intel?.repo) continue;
      if (sourceFilter && !ev.source_names.includes(sourceFilter)) continue;
      if (
        needle &&
        ![ev.title, ev.title_zh, ev.summary, ev.summary_zh, ...ev.entities_json].some((val) =>
          val?.toLowerCase().includes(needle)
        )
      ) {
        continue;
      }
      const dLabel = dayFmt.format(new Date(ev.last_activity_at));
      if (!dates.has(dLabel)) dates.set(dLabel, []);
      dates.get(dLabel)!.push(ev);
    }
    return [...dates];
  }, [dossier.events, eventFilter, sourceFilter, needle]);

  const filteredExpress = useMemo(() => {
    if (!needle) return dossier.express_posts;
    return dossier.express_posts.filter((ep) =>
      [ep.author_name, ep.author_handle, ep.translated_text, ep.original_text].some((v) =>
        v?.toLowerCase().includes(needle)
      )
    );
  }, [dossier.express_posts, needle]);

  const sparkPeak = Math.max(
    1,
    ...dossier.timeline_buckets.map((pt) => pt.events + pt.express)
  );

  return (
    <div className="mx-auto max-w-7xl space-y-5">
      {/* Top Breadcrumb Navigation */}
      <nav aria-label="专题导航" className="flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px] font-medium text-ink-2">
        <Link href="/topics" className="mr-auto inline-flex items-center gap-1.5 hover:text-accent-fg">
          <ArrowLeft size={15} />全部专题追踪
        </Link>
        <Link href="/digest?view=weekly" className="inline-flex items-center gap-1.5 hover:text-accent-fg">
          <CalendarRange size={14} />主题周报
        </Link>
        <Link href="/graph" className="inline-flex items-center gap-1.5 hover:text-accent-fg">
          <Network size={14} />知识图谱
        </Link>
        <Link href={`/express?q=${encodeURIComponent(dossier.title)}`} className="inline-flex items-center gap-1.5 text-accent-fg hover:underline">
          <Zap size={14} />在速递中检索
        </Link>
        <Link href={`/discourse?q=${encodeURIComponent(dossier.title)}`} className="inline-flex items-center gap-1.5 hover:text-accent-fg">
          <MessageSquareText size={14} />相关讨论
        </Link>
      </nav>

      {/* Hero Dossier Header */}
      <header className="page-panel mobile-sheet p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold text-white"
                style={{ backgroundColor: dossier.accent }}
              >
                <Compass size={12} />
                {dossier.kind === "track" ? "行业主线专题" : "实体追踪档案"}
              </span>
              <span className="text-xs text-ink-3">近 {dossier.days} 天持续沉淀</span>
              <span
                className={`inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums ${
                  dossier.stats.momentum_pct > 0
                    ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : "bg-subtle text-ink-2"
                }`}
              >
                <TrendingUp size={11} />
                近 7 天 {dossier.stats.last_7d_events} 起
                {dossier.stats.prev_7d_events > 0
                  ? ` (${dossier.stats.momentum_pct >= 0 ? "+" : ""}${dossier.stats.momentum_pct}%)`
                  : ""}
              </span>
            </div>
            <h1 className="text-2xl font-bold text-ink">{dossier.title}</h1>
            <p className="max-w-3xl text-sm leading-6 text-ink-2">{dossier.subtitle}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={toggleFollow}
              aria-pressed={isFollowed}
              className={`inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-xs font-semibold transition ${
                isFollowed
                  ? "border-accent/40 bg-accent-soft text-accent-fg"
                  : "border-line bg-surface text-ink hover:border-accent hover:text-accent-fg"
              }`}
            >
              {isFollowed ? <Check size={14} /> : <Plus size={14} />}
              {isFollowed ? "已追踪专题" : "追踪此专题"}
            </button>
            {dossier.studio_brief_items.length > 0 && (
              <button
                type="button"
                onClick={() => sendTopicToStudio("wechat-deep-article")}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-3.5 text-xs font-semibold text-white shadow-sm hover:brightness-95"
              >
                <PenLine size={14} />
                带去写专题长文
              </button>
            )}
          </div>
        </div>

        {/* KPI Bar + 14-day Momentum Chart */}
        <div className="mt-5 grid gap-4 border-t border-line pt-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <dl className="grid grid-cols-3 gap-3 sm:grid-cols-6">
            {[
              ["收录事件", dossier.stats.total_events],
              ["官方/代码核实", dossier.stats.verified_events],
              ["一手速递", dossier.stats.express_count],
              ["深度解读", dossier.stats.insight_count],
              ["开源仓库", dossier.stats.repo_count],
              ["独立信源", dossier.stats.distinct_sources],
            ].map(([label, val]) => (
              <div key={String(label)} className="rounded-lg bg-subtle/70 px-3 py-2 text-center">
                <dd className="text-lg font-bold tabular-nums text-ink">{val}</dd>
                <dt className="mt-0.5 text-[11px] text-ink-3">{label}</dt>
              </div>
            ))}
          </dl>

          <div className="rounded-lg bg-subtle/60 px-3.5 py-2.5">
            <div className="mb-1.5 flex items-center justify-between text-[11px] text-ink-3">
              <span>近 14 天活跃度曲线（事件 + 速递）</span>
              <div className="flex items-center gap-1">
                {DAY_WINDOWS.map((w) => (
                  <button
                    key={w}
                    type="button"
                    disabled={loading}
                    onClick={() => void changeDays(w)}
                    className={`rounded px-1.5 py-0.5 font-medium ${
                      days === w ? "bg-surface text-accent-fg shadow-sm" : "hover:text-ink"
                    }`}
                  >
                    {w}天
                  </button>
                ))}
                {loading && <LoaderCircle size={12} className="animate-spin text-accent-fg" />}
              </div>
            </div>
            <div className="flex h-11 items-end gap-1">
              {dossier.timeline_buckets.map((pt) => {
                const total = pt.events + pt.express;
                const pct = total > 0 ? Math.max(14, Math.round((total / sparkPeak) * 100)) : 8;
                return (
                  <div key={pt.date} className="group relative flex h-full flex-1 flex-col justify-end">
                    <div
                      title={`${pt.label}：${pt.events} 起事件 · ${pt.express} 条速递`}
                      className="w-full rounded-t-sm transition-all"
                      style={{
                        height: `${pct}%`,
                        backgroundColor: total > 0 ? dossier.accent : "var(--color-line)",
                        opacity: total > 0 ? 0.85 : 0.35,
                      }}
                    />
                  </div>
                );
              })}
            </div>
            <div className="mt-1 flex justify-between text-[10px] text-ink-3">
              <span>{dossier.timeline_buckets[0]?.label}</span>
              <span>{dossier.timeline_buckets[Math.floor(dossier.timeline_buckets.length / 2)]?.label}</span>
              <span>今日</span>
            </div>
          </div>
        </div>

        {notice && <p role="status" className="mt-3 text-xs text-rose-600 dark:text-rose-300">{notice}</p>}
      </header>

      {/* Key Verified Milestones Strip */}
      {dossier.milestones.length > 0 && (
        <section aria-label="关键进展里程碑" className="page-panel mobile-sheet p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-bold text-ink">专题核心里程碑（高核实信号）</h2>
            <span className="text-xs text-ink-3">优先展示官方确认与多源交叉验证节点</span>
          </div>
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {dossier.milestones.slice(0, 6).map((ms) => {
              const cred = CREDIBILITY_META[ms.credibility_status] ?? CREDIBILITY_META.unverified;
              return (
                <div key={ms.event_id} className="flex flex-col justify-between rounded-xl border border-line bg-surface p-3.5">
                  <div>
                    <div className="flex items-center gap-2 text-[11px] text-ink-3">
                      <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
                      <span>{ms.credibility_label}</span>
                      <span>·</span>
                      <span className="truncate">{ms.source_name}</span>
                      <span className="ml-auto shrink-0">{formatRelativeTime(ms.published_at)}</span>
                    </div>
                    <Link href={`/events/${ms.event_id}`} className="mt-1.5 block text-sm font-semibold leading-5 text-ink hover:text-accent-fg">
                      {ms.title}
                    </Link>
                    {ms.hard_signals.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {ms.hard_signals.slice(0, 3).map((sig, idx) => (
                          <span key={idx} className="rounded bg-subtle px-1.5 py-0.5 text-[10px] font-medium text-ink-2">
                            {sig}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="mt-2.5 flex items-center gap-3 border-t border-line pt-2 text-[11px]">
                    <Link href={`/insights/${ms.event_id}`} className="inline-flex items-center gap-1 font-medium text-teal-700 hover:underline dark:text-teal-300">
                      <BookOpen size={12} />深度解读
                    </Link>
                    {ms.express_post_id && (
                      <Link href={`/express?post=${encodeURIComponent(ms.express_post_id)}`} className="inline-flex items-center gap-1 text-accent-fg hover:underline">
                        <Zap size={12} />一手速递
                      </Link>
                    )}
                    {ms.primary_url && (
                      <a href={ms.primary_url} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-0.5 text-ink-3 hover:text-accent-fg">
                        原文<ArrowUpRight size={11} />
                      </a>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Main Content + Sidebar */}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_280px]">
        <section className="page-panel mobile-sheet min-w-0 p-5">
          {/* 4-dimension Content Tabs */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3.5">
            <div role="tablist" aria-label="专题视图" className="section-tabs">
              {([
                ["timeline", `时间线 (${dossier.events.length})`],
                ["express", `一手速递 (${dossier.express_posts.length})`],
                ["insights", `深度解读 (${dossier.insights.length})`],
                ["repos", `开源项目 (${dossier.repos.length})`],
              ] as [DossierTab, string][]).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={tab === key}
                  aria-pressed={tab === key}
                  onClick={() => setTab(key)}
                >
                  {label}
                </button>
              ))}
            </div>

            {(tab === "timeline" || tab === "express") && (
              <label className="relative min-w-0 flex-1 sm:max-w-[230px]">
                <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" size={14} />
                <input
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="在专题内检索…"
                  aria-label="在专题内检索"
                  className="h-8 w-full rounded-lg border border-line bg-surface pl-8 pr-2.5 text-xs text-ink placeholder:text-ink-3"
                />
              </label>
            )}
          </div>

          {/* Tab 1: Timeline */}
          {tab === "timeline" && (
            <div className="pt-4">
              <div className="mb-4 flex flex-wrap items-center gap-2">
                <div role="group" aria-label="筛选时间线" className="flex rounded-lg border border-line bg-subtle p-0.5 text-xs">
                  {(["全部", "已核实", "社区", "开源"] as const).map((label) => (
                    <button
                      key={label}
                      type="button"
                      aria-pressed={eventFilter === label}
                      onClick={() => setEventFilter(label)}
                      className="h-7 rounded-md px-2.5 font-medium text-ink-2 hover:text-ink aria-pressed:bg-surface aria-pressed:text-accent-fg aria-pressed:shadow-sm"
                    >
                      {label}
                    </button>
                  ))}
                </div>
                {sourceFilter && (
                  <button
                    type="button"
                    onClick={() => setSourceFilter("")}
                    className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent-fg"
                  >
                    信源：{sourceFilter} <X size={12} />
                  </button>
                )}
              </div>

              {groupedEvents.length === 0 ? (
                <p className="py-16 text-center text-sm text-ink-3">
                  当前筛选条件下暂无事件记录。
                </p>
              ) : (
                groupedEvents.map(([dLabel, items]) => (
                  <section key={dLabel} className="relative ml-1.5 border-l border-line pl-5 sm:pl-6">
                    <h3 className="flex items-center gap-2.5 text-sm font-semibold text-ink">
                      <span
                        className="absolute -left-[5px] h-[9px] w-[9px] rounded-full ring-4 ring-surface"
                        style={{ backgroundColor: dossier.accent }}
                      />
                      {dLabel}
                      <span className="text-xs font-normal tabular-nums text-ink-3">{items.length} 起</span>
                    </h3>
                    <div className="divide-y divide-line pb-4">
                      {items.map((ev) => {
                        const cred = CREDIBILITY_META[ev.credibility_status] ?? CREDIBILITY_META.unverified;
                        const flags = reading.get(ev.id);
                        const evTitle = ev.title_zh || ev.title;
                        const evSummary = ev.summary_zh || ev.summary;
                        return (
                          <article key={ev.id} className="py-3 [overflow-wrap:anywhere]">
                            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-3">
                              <time className="tabular-nums" dateTime={ev.last_activity_at}>
                                {timeFmt.format(new Date(ev.last_activity_at))}
                              </time>
                              <span className="inline-flex items-center gap-1">
                                <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
                                {cred.label}
                              </span>
                              <span className="min-w-0 flex-1 truncate">{ev.source_names.join(" · ")}</span>
                              {PUBLIC_SITE && (
                                <div className="flex shrink-0">
                                  <button
                                    type="button"
                                    title={flags?.bookmarked ? "取消收藏" : "收藏"}
                                    aria-pressed={!!flags?.bookmarked}
                                    className="tool-button h-7 w-7 aria-pressed:text-accent-fg"
                                    onClick={() => saveReadingState(ev, { bookmarked: !flags?.bookmarked })}
                                  >
                                    <Bookmark size={14} className={flags?.bookmarked ? "fill-current" : ""} />
                                  </button>
                                  <button
                                    type="button"
                                    title={flags?.is_read ? "标为未读" : "标为已读"}
                                    aria-pressed={!!flags?.is_read}
                                    className="tool-button h-7 w-7 aria-pressed:bg-accent-soft aria-pressed:text-accent-fg"
                                    onClick={() => saveReadingState(ev, { is_read: !flags?.is_read })}
                                  >
                                    <Check size={14} />
                                  </button>
                                </div>
                              )}
                            </div>
                            <Link href={`/events/${ev.id}`} className="group block py-1">
                              <h4 className={`font-semibold leading-6 group-hover:text-accent-fg ${flags?.is_read ? "text-ink-3" : "text-ink"}`}>
                                {evTitle}
                              </h4>
                              {evSummary && evSummary !== evTitle && (
                                <p className="mt-1 line-clamp-2 text-sm leading-6 text-ink-2">{evSummary}</p>
                              )}
                            </Link>
                            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 pt-1 text-xs text-ink-3">
                              <span className="inline-flex items-center gap-1 tabular-nums">
                                <Flame size={12} className="text-amber-600 dark:text-amber-400" />
                                {Math.round(ev.heat_score)}
                              </span>
                              {ev.content_kind !== "discourse" && (
                                <Link href={`/insights/${ev.id}`} className="inline-flex items-center gap-1 font-medium text-teal-700 hover:underline dark:text-teal-300">
                                  <BookOpen size={12} />深度解读
                                </Link>
                              )}
                              {ev.entities_json.slice(0, 3).map((name) => (
                                <Link key={name} href={`/entities/${encodeURIComponent(name)}`} className="hover:text-accent-fg">
                                  #{name}
                                </Link>
                              ))}
                              {ev.primary_url && (
                                <a href={ev.primary_url} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-0.5 hover:text-accent-fg">
                                  原文 <ArrowUpRight size={12} />
                                </a>
                              )}
                            </div>
                          </article>
                        );
                      })}
                    </div>
                  </section>
                ))
              )}
            </div>
          )}

          {/* Tab 2: Linked Express Dispatches */}
          {tab === "express" && (
            <div className="divide-y divide-line pt-2">
              {filteredExpress.length === 0 ? (
                <p className="py-16 text-center text-sm text-ink-3">该专题近 {dossier.days} 天暂无匹配的一手速递。</p>
              ) : (
                filteredExpress.map((ep) => (
                  <article key={ep.id} className="py-3.5 [overflow-wrap:anywhere]">
                    <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
                      <span className="font-semibold text-ink">{ep.author_name}</span>
                      <span>@{ep.author_handle}</span>
                      <span className="rounded bg-subtle px-1.5 py-0.5 text-[11px] text-ink-2">
                        {ep.author_role_label}
                      </span>
                      <span className="rounded bg-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-accent-fg">
                        #{ep.express_category_label}
                      </span>
                      {ep.repost_accounts_count > 0 && (
                        <span className="inline-flex items-center gap-0.5 text-amber-700 dark:text-amber-300">
                          <Repeat2 size={12} />
                          {ep.repost_accounts_count} 位监测号转发
                        </span>
                      )}
                      <span className="ml-auto">{formatRelativeTime(ep.published_at)}</span>
                    </div>
                    <p className="mt-2 whitespace-pre-line text-sm leading-6 text-ink">
                      {ep.translated_text}
                    </p>
                    <div className="mt-2.5 flex flex-wrap items-center gap-3 text-xs">
                      <Link href={`/express?post=${encodeURIComponent(ep.id)}`} className="font-medium text-accent-fg hover:underline">
                        在速递流中查看
                      </Link>
                      {ep.event_id && (
                        <Link href={`/events/${ep.event_id}`} className="text-ink-2 hover:text-accent-fg">
                          关联事件
                        </Link>
                      )}
                      <a href={ep.canonical_url} target="_blank" rel="noreferrer" className="ml-auto inline-flex items-center gap-0.5 text-ink-3 hover:text-accent-fg">
                        看原帖 <ArrowUpRight size={12} />
                      </a>
                    </div>
                  </article>
                ))
              )}
            </div>
          )}

          {/* Tab 3: Deep Insights */}
          {tab === "insights" && (
            <div className="grid gap-3 pt-4 sm:grid-cols-2">
              {dossier.insights.length === 0 ? (
                <p className="col-span-full py-16 text-center text-sm text-ink-3">暂无关联的深度解读文章。</p>
              ) : (
                dossier.insights.map((ins) => {
                  const cred = CREDIBILITY_META[ins.credibility_status] ?? CREDIBILITY_META.unverified;
                  return (
                    <article key={ins.event_id} className="flex flex-col justify-between rounded-xl border border-line bg-surface p-4">
                      <div>
                        <div className="flex items-center gap-2 text-xs text-ink-3">
                          <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
                          <span>{ins.credibility_label}</span>
                          <span>·</span>
                          <span>{ins.category_label}</span>
                          <span className="ml-auto">约 {ins.reading_minutes} 分钟</span>
                        </div>
                        <Link href={`/insights/${ins.event_id}`} className="mt-1.5 block text-sm font-bold leading-6 text-ink hover:text-accent-fg">
                          {ins.title}
                        </Link>
                        <p className="mt-1 line-clamp-2 text-xs leading-5 text-ink-2">{ins.subtitle}</p>
                        {ins.key_numbers.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-1">
                            {ins.key_numbers.slice(0, 3).map((num, idx) => (
                              <span key={idx} className="rounded bg-subtle px-1.5 py-0.5 text-[10px] font-medium text-ink-2">
                                {num}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                      <div className="mt-3 flex items-center justify-between border-t border-line pt-2 text-xs">
                        <span className="text-ink-3">{formatRelativeTime(ins.last_activity_at)}</span>
                        <Link href={`/insights/${ins.event_id}`} className="font-semibold text-teal-700 hover:underline dark:text-teal-300">
                          阅读全文 →
                        </Link>
                      </div>
                    </article>
                  );
                })
              )}
            </div>
          )}

          {/* Tab 4: Open-source Repos */}
          {tab === "repos" && (
            <div className="divide-y divide-line pt-2">
              {dossier.repos.length === 0 ? (
                <p className="py-16 text-center text-sm text-ink-3">该专题近期暂无关联的开源仓库进展。</p>
              ) : (
                dossier.repos.map((repo) => (
                  <article key={repo.repo} className="py-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <a
                        href={repo.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 text-sm font-bold text-ink hover:text-accent-fg"
                      >
                        <GitBranch size={14} className="text-accent-fg" />
                        {repo.repo}
                        <ArrowUpRight size={13} />
                      </a>
                      {repo.stars > 0 && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-semibold tabular-nums text-amber-700 dark:text-amber-300">
                          <Star size={12} />
                          {repo.stars.toLocaleString()}
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs font-medium text-ink-2">{repo.title}</p>
                    {repo.summary && <p className="mt-1 line-clamp-2 text-xs leading-5 text-ink-3">{repo.summary}</p>}
                    <div className="mt-2 flex items-center gap-3 text-xs">
                      <Link href={`/events/${repo.event_id}`} className="text-accent-fg hover:underline">
                        查看情报事件
                      </Link>
                      <span className="ml-auto text-ink-3">{formatRelativeTime(repo.published_at)}</span>
                    </div>
                  </article>
                ))
              )}
            </div>
          )}
        </section>

        {/* Right Sidebar */}
        <aside className="min-w-0 space-y-5 lg:sticky lg:top-24">
          {/* Switch Industry Tracks */}
          <section className="page-panel p-4">
            <h2 className="mb-2.5 text-sm font-bold text-ink">其他行业赛道</h2>
            <div className="space-y-1">
              {dossier.related_tracks.map((tr) => (
                <Link
                  key={tr.slug}
                  href={`/topics/${encodeURIComponent(tr.slug)}`}
                  className="flex h-9 items-center gap-2 rounded-lg px-2 text-sm text-ink-2 transition hover:bg-subtle hover:text-accent-fg"
                >
                  <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: tr.accent }} />
                  <span className="flex-1 truncate">{tr.title}</span>
                  <ChevronRight size={14} className="text-ink-3" />
                </Link>
              ))}
            </div>
          </section>

          {/* Related Entities */}
          {dossier.related_entities.length > 0 && (
            <section className="page-panel p-4">
              <h2 className="mb-2.5 flex items-center justify-between text-sm font-bold text-ink">
                共现核心实体 <span className="text-xs font-normal text-ink-3">提及次数</span>
              </h2>
              <div className="space-y-0.5">
                {dossier.related_entities.map((ent) => (
                  <Link
                    key={ent.name}
                    href={`/entities/${encodeURIComponent(ent.name)}`}
                    className="flex h-8 items-center gap-2 text-sm text-ink-2 hover:text-accent-fg"
                  >
                    <span className="flex-1 truncate">#{ent.name}</span>
                    <span className="text-xs tabular-nums text-ink-3">{ent.count}</span>
                    <ChevronRight size={13} className="text-ink-3" />
                  </Link>
                ))}
              </div>
            </section>
          )}

          {/* Top Sources Filter */}
          {dossier.top_sources.length > 0 && (
            <section className="page-panel p-4">
              <h2 className="mb-2.5 flex items-center justify-between text-sm font-bold text-ink">
                主要信源分布 <span className="text-xs font-normal text-ink-3">点击筛选</span>
              </h2>
              <div className="max-h-64 space-y-1 overflow-auto pr-1">
                {dossier.top_sources.map((src) => (
                  <button
                    key={src.name}
                    type="button"
                    aria-pressed={sourceFilter === src.name}
                    onClick={() => {
                      setTab("timeline");
                      setSourceFilter(sourceFilter === src.name ? "" : src.name);
                    }}
                    className="flex h-8 w-full items-center gap-2 text-left text-xs text-ink-2 hover:text-accent-fg aria-pressed:font-semibold aria-pressed:text-accent-fg"
                  >
                    <span className="min-w-0 flex-1 truncate">{src.name}</span>
                    <span className="h-1.5 w-16 rounded-full bg-subtle">
                      <span
                        className="block h-full rounded-full bg-accent"
                        style={{ width: `${Math.max(12, Math.round((src.count / dossier.top_sources[0].count) * 100))}%` }}
                      />
                    </span>
                    <span className="w-5 text-right tabular-nums">{src.count}</span>
                  </button>
                ))}
              </div>
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
