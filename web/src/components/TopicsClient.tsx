"use client";

import { useEffect, useMemo, useState } from "react";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  ArrowRight,
  BookOpen,
  CalendarRange,
  Check,
  Compass,
  Flame,
  GitBranch,
  LoaderCircle,
  Network,
  Plus,
  Search,
  Sparkles,
  TrendingUp,
  Zap,
} from "lucide-react";
import { apiFetch, CREDIBILITY_META, formatRelativeTime } from "@/lib/api";
import type { CuratedTrackSummary, TopicSparklinePoint, TopicsDirectoryResponse } from "@/lib/types";

const FOLLOWED_TOPICS_KEY = "aihot.topics.followed.v1";

interface FollowedTopicEntry {
  key: string;
  label: string;
  kind: "track" | "entity";
}

function readFollowedTopics(): FollowedTopicEntry[] {
  try {
    const raw = JSON.parse(localStorage.getItem(FOLLOWED_TOPICS_KEY) || "[]");
    if (!Array.isArray(raw)) return [];
    return raw.filter(
      (item): item is FollowedTopicEntry =>
        item &&
        typeof item.key === "string" &&
        typeof item.label === "string" &&
        (item.kind === "track" || item.kind === "entity")
    );
  } catch {
    return [];
  }
}

function saveFollowedTopics(items: FollowedTopicEntry[]) {
  try {
    localStorage.setItem(FOLLOWED_TOPICS_KEY, JSON.stringify(items));
  } catch {
    // Ignore storage quota errors
  }
}

function MiniSparkline({ points, accent }: { points: TopicSparklinePoint[]; accent: string }) {
  const peak = Math.max(1, ...points.map((p) => p.events + p.express));
  return (
    <div className="flex h-9 items-end gap-[3px]" aria-hidden="true">
      {points.map((pt) => {
        const total = pt.events + pt.express;
        const pct = total > 0 ? Math.max(16, Math.round((total / peak) * 100)) : 8;
        return (
          <div
            key={pt.date}
            title={`${pt.label}：${pt.events} 起事件 · ${pt.express} 条速递`}
            className="flex-1 rounded-t-sm transition-all"
            style={{
              height: `${pct}%`,
              backgroundColor: total > 0 ? accent : "var(--color-line)",
              opacity: total > 0 ? 0.78 : 0.35,
            }}
          />
        );
      })}
    </div>
  );
}

const WINDOW_OPTIONS = [14, 30, 60] as const;

export function TopicsClient({ initialData }: { initialData: TopicsDirectoryResponse | null }) {
  const [data, setData] = useState<TopicsDirectoryResponse | null>(initialData);
  const [days, setDays] = useState<number>(initialData?.window_days || 30);
  const [loading, setLoading] = useState<boolean>(!initialData);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [activeGroup, setActiveGroup] = useState<string>("all");
  const [followed, setFollowed] = useState<FollowedTopicEntry[]>([]);

  useEffect(() => {
    setFollowed(readFollowedTopics());
  }, []);

  async function switchWindow(nextDays: number) {
    setDays(nextDays);
    setLoading(true);
    setError("");
    try {
      const res = await apiFetch(`/api/topics?days=${nextDays}`, { cache: "no-store" });
      if (!res.ok) throw new Error();
      const json: TopicsDirectoryResponse = await res.json();
      setData(json);
    } catch {
      setError("专题数据加载失败，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!initialData) {
      void switchWindow(30);
    }
  }, []);

  const followedKeys = useMemo(() => new Set(followed.map((f) => f.key)), [followed]);

  function toggleFollow(entry: FollowedTopicEntry) {
    setFollowed((prev) => {
      const exists = prev.some((item) => item.key === entry.key);
      const next = exists ? prev.filter((item) => item.key !== entry.key) : [entry, ...prev];
      saveFollowedTopics(next);
      return next;
    });
  }

  const needle = query.trim().toLowerCase();

  const filteredTracks = useMemo(() => {
    const list = data?.tracks || [];
    if (!needle) return list;
    return list.filter(
      (t) =>
        t.title.toLowerCase().includes(needle) ||
        t.subtitle.toLowerCase().includes(needle) ||
        t.key_entities.some((e) => e.toLowerCase().includes(needle)) ||
        t.latest_title.toLowerCase().includes(needle)
    );
  }, [data, needle]);

  const filteredGroups = useMemo(() => {
    const groups = data?.groups || [];
    return groups
      .filter((g) => activeGroup === "all" || g.key === activeGroup)
      .map((g) => ({
        ...g,
        items: needle
          ? g.items.filter(
              (item) =>
                item.name.toLowerCase().includes(needle) ||
                item.latest_title.toLowerCase().includes(needle)
            )
          : g.items,
      }))
      .filter((g) => g.items.length > 0);
  }, [data, activeGroup, needle]);

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <section className="page-panel mobile-sheet p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2">
              <Compass size={20} className="text-accent-fg" />
              <h1 className="section-title">AI 专题追踪</h1>
              <span className="rounded-full bg-accent-soft px-2 py-0.5 text-xs font-semibold text-accent-fg">
                {data?.tracks?.length || 6} 大赛道 · {data?.total_topics || 0} 个实体专题
              </span>
            </div>
            <p className="text-sm text-ink-2">
              围绕核心 AI 赛道与重点实体持续沉淀时间线，自动串联官方事件、一手速递、五段式深度解读与开源项目。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs font-medium">
            <Link
              href="/digest?view=weekly"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-ink-2 hover:border-accent hover:text-accent-fg"
            >
              <CalendarRange size={14} />
              主题 AI 周报
            </Link>
            <Link
              href="/graph"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-ink-2 hover:border-accent hover:text-accent-fg"
            >
              <Network size={14} />
              实体知识图谱
            </Link>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="relative min-w-0 flex-1 basis-60">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-3" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="筛选专题赛道、实体名或最新进展关键词…"
              aria-label="筛选专题"
              className="h-9 w-full rounded-lg border border-line bg-surface pl-9 pr-3 text-sm text-ink placeholder:text-ink-3"
            />
          </label>
          <div role="group" aria-label="统计时间窗口" className="flex rounded-lg border border-line bg-subtle p-0.5 text-xs">
            {WINDOW_OPTIONS.map((w) => (
              <button
                key={w}
                type="button"
                aria-pressed={days === w}
                disabled={loading}
                onClick={() => void switchWindow(w)}
                className={`h-8 rounded-md px-3 font-medium transition ${
                  days === w ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2 hover:text-ink"
                }`}
              >
                近 {w} 天
              </button>
            ))}
          </div>
          {loading && <LoaderCircle size={16} className="animate-spin text-accent-fg" />}
        </div>

        {error && (
          <p role="alert" className="mt-3 text-xs text-rose-600 dark:text-rose-300">
            {error}
          </p>
        )}

        {/* Followed Topics Strip */}
        {followed.length > 0 && (
          <div className="mt-4 border-t border-line pt-3.5">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-ink-2">
              <Sparkles size={13} className="text-accent-fg" />
              我追踪的专题（本机保存 · {followed.length}）
            </div>
            <div className="flex flex-wrap gap-2">
              {followed.map((item) => (
                <Link
                  key={item.key}
                  href={
                    item.kind === "track"
                      ? `/topics/${encodeURIComponent(item.key)}`
                      : `/entities/${encodeURIComponent(item.key)}`
                  }
                  className="inline-flex items-center gap-1.5 rounded-full border border-accent/30 bg-accent-soft px-3 py-1 text-xs font-medium text-accent-fg hover:brightness-95"
                >
                  {item.label}
                  <ArrowRight size={12} />
                </Link>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Curated Industry Tracks */}
      <section aria-label="核心行业赛道专题" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-ink">六大核心行业赛道</h2>
          <span className="text-xs text-ink-3">按近 7 天活跃度排序 · 自动关联速递、解读与开源</span>
        </div>

        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {filteredTracks.map((track: CuratedTrackSummary) => {
            const isFollowed = followedKeys.has(track.slug);
            return (
              <article
                key={track.slug}
                className="page-panel flex flex-col justify-between p-4 transition hover:border-line-strong"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className="h-2.5 w-2.5 shrink-0 rounded-full"
                          style={{ backgroundColor: track.accent }}
                        />
                        <Link
                          href={`/topics/${encodeURIComponent(track.slug)}`}
                          className="truncate text-base font-bold text-ink hover:text-accent-fg"
                        >
                          {track.title}
                        </Link>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs leading-5 text-ink-2">
                        {track.subtitle}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        toggleFollow({ key: track.slug, label: track.title, kind: "track" })
                      }
                      aria-pressed={isFollowed}
                      className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-full border px-2.5 text-[11px] font-semibold transition ${
                        isFollowed
                          ? "border-accent/40 bg-accent-soft text-accent-fg"
                          : "border-line bg-surface text-ink-2 hover:border-accent hover:text-accent-fg"
                      }`}
                    >
                      {isFollowed ? <Check size={12} /> : <Plus size={12} />}
                      {isFollowed ? "已追踪" : "追踪"}
                    </button>
                  </div>

                  {/* Sparkline & Momentum */}
                  <div className="mt-3 rounded-lg bg-subtle/65 px-3 py-2">
                    <div className="mb-1.5 flex items-center justify-between text-[11px] text-ink-3">
                      <span>近 14 天动态趋势</span>
                      <span
                        className={`inline-flex items-center gap-0.5 font-semibold tabular-nums ${
                          track.momentum_pct > 0
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-ink-2"
                        }`}
                      >
                        <TrendingUp size={11} />
                        近 7 天 {track.last_7d_events} 起
                        {track.prev_7d_events > 0
                          ? ` (${track.momentum_pct >= 0 ? "+" : ""}${track.momentum_pct}%)`
                          : ""}
                      </span>
                    </div>
                    <MiniSparkline points={track.sparkline || []} accent={track.accent} />
                  </div>

                  {/* Multi-dimensional KPIs */}
                  <div className="mt-3 flex flex-wrap gap-1.5 text-[11px] text-ink-2">
                    <span className="rounded bg-subtle px-2 py-0.5 tabular-nums">
                      事件 {track.event_count}
                    </span>
                    <span className="rounded bg-emerald-500/10 px-2 py-0.5 tabular-nums text-emerald-700 dark:text-emerald-300">
                      核实 {track.verified_count}
                    </span>
                    <span className="inline-flex items-center gap-0.5 rounded bg-subtle px-2 py-0.5 tabular-nums">
                      <Zap size={10} className="text-accent-fg" />
                      速递 {track.express_count}
                    </span>
                    <span className="inline-flex items-center gap-0.5 rounded bg-subtle px-2 py-0.5 tabular-nums">
                      <BookOpen size={10} className="text-teal-600 dark:text-teal-400" />
                      解读 {track.insight_count}
                    </span>
                    {track.repo_count > 0 && (
                      <span className="inline-flex items-center gap-0.5 rounded bg-subtle px-2 py-0.5 tabular-nums">
                        <GitBranch size={10} />
                        开源 {track.repo_count}
                      </span>
                    )}
                  </div>

                  {/* Top headlines preview */}
                  {(track.sample_headlines || []).length > 0 && (
                    <ul className="mt-3 space-y-1.5 border-t border-line pt-2.5 text-xs">
                      {(track.sample_headlines || []).slice(0, 2).map((hl) => {
                        const cred =
                          CREDIBILITY_META[hl.credibility_status] ?? CREDIBILITY_META.unverified;
                        return (
                          <li key={hl.event_id} className="flex items-start gap-1.5">
                            <span
                              className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${cred.dotClass}`}
                            />
                            <Link
                              href={`/events/${hl.event_id}`}
                              className="line-clamp-1 text-ink-2 hover:text-accent-fg"
                            >
                              {hl.title}
                            </Link>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>

                <div className="mt-3.5 flex items-center justify-between border-t border-line pt-2.5 text-xs">
                  <div className="flex min-w-0 flex-wrap gap-1">
                    {(track.key_entities || []).slice(0, 3).map((ent) => (
                      <Link
                        key={ent}
                        href={`/entities/${encodeURIComponent(ent)}`}
                        className="rounded bg-subtle px-1.5 py-0.5 text-[11px] text-ink-3 hover:text-accent-fg"
                      >
                        #{ent}
                      </Link>
                    ))}
                  </div>
                  <Link
                    href={`/topics/${encodeURIComponent(track.slug)}`}
                    className="inline-flex shrink-0 items-center gap-1 font-semibold text-accent-fg hover:underline"
                  >
                    进入专题
                    <ArrowRight size={13} />
                  </Link>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* Entity Topic Directory */}
      <section aria-label="热门实体专题目录" className="page-panel mobile-sheet p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
          <div>
            <h2 className="text-base font-bold text-ink">实体与公司专题档案</h2>
            <p className="mt-0.5 text-xs text-ink-3">
              每个公司、模型与框架均拥有独立时间线档案页，可按时间追踪其发布、速递、解读与开源演进。
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5 text-xs">
            <button
              type="button"
              onClick={() => setActiveGroup("all")}
              aria-pressed={activeGroup === "all"}
              className={`rounded-full px-3 py-1 font-medium transition ${
                activeGroup === "all"
                  ? "bg-accent text-white"
                  : "bg-subtle text-ink-2 hover:text-ink"
              }`}
            >
              全部
            </button>
            {(data?.groups || []).map((grp) => (
              <button
                key={grp.key}
                type="button"
                onClick={() => setActiveGroup(grp.key)}
                aria-pressed={activeGroup === grp.key}
                className={`rounded-full px-3 py-1 font-medium transition ${
                  activeGroup === grp.key
                    ? "bg-accent text-white"
                    : "bg-subtle text-ink-2 hover:text-ink"
                }`}
              >
                {grp.label} ({grp.count})
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 space-y-6">
          {filteredGroups.length === 0 ? (
            <p className="py-10 text-center text-sm text-ink-3">没有匹配的专题或实体</p>
          ) : (
            filteredGroups.map((grp) => (
              <div key={grp.key} className="space-y-2.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-ink-3">
                  {grp.label}
                </h3>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {grp.items.map((item) => {
                    const isFollowed = followedKeys.has(item.name);
                    return (
                      <div
                        key={item.name}
                        className="flex flex-col justify-between rounded-xl border border-line bg-surface p-3.5 transition hover:border-accent/40"
                      >
                        <div>
                          <div className="flex items-center justify-between gap-2">
                            <Link
                              href={`/entities/${encodeURIComponent(item.name)}`}
                              className="truncate text-sm font-bold text-ink hover:text-accent-fg"
                            >
                              {item.name}
                            </Link>
                            <button
                              type="button"
                              onClick={() =>
                                toggleFollow({
                                  key: item.name,
                                  label: item.name,
                                  kind: "entity",
                                })
                              }
                              aria-label={isFollowed ? `取消追踪 ${item.name}` : `追踪 ${item.name}`}
                              className={`rounded-md px-1.5 py-0.5 text-[11px] font-medium ${
                                isFollowed
                                  ? "bg-accent-soft text-accent-fg"
                                  : "text-ink-3 hover:bg-subtle hover:text-ink"
                              }`}
                            >
                              {isFollowed ? "已追踪" : "+ 追踪"}
                            </button>
                          </div>
                          <p className="mt-1.5 line-clamp-2 text-xs leading-5 text-ink-2">
                            {item.latest_title}
                          </p>
                        </div>
                        <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-ink-3">
                          <span className="inline-flex items-center gap-0.5 tabular-nums text-amber-600 dark:text-amber-400">
                            <Flame size={11} />
                            {Math.round(item.max_heat)}
                          </span>
                          <span className="tabular-nums">{item.event_count} 事件</span>
                          {!!item.express_count && (
                            <span className="tabular-nums text-accent-fg">
                              {item.express_count} 速递
                            </span>
                          )}
                          {!!item.insight_count && (
                            <span className="tabular-nums text-teal-700 dark:text-teal-300">
                              {item.insight_count} 解读
                            </span>
                          )}
                          <span className="ml-auto">{formatRelativeTime(item.latest_at)}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  );
}
