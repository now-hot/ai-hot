"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  Bookmark,
  Check,
  GitBranch,
  MessageSquareQuote,
  PenTool,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { ADMIN_BASE, apiFetch, CREDIBILITY_META, PUBLIC_SITE, formatRelativeTime } from "@/lib/api";
import { saveReadingState, useReadingState } from "@/lib/reading";
import type { EventCard, EventDetail, RadarOverview } from "@/lib/types";
import { EventReaderPane } from "@/components/EventReaderPane";

type ViewTab = "all" | "news" | "repos" | "discourse" | "bookmarked";

export function RadarClient({
  initialOverview,
  initialEvents,
  initialSelectedDetail,
}: {
  initialOverview: RadarOverview | null;
  initialEvents: EventCard[];
  initialSelectedDetail: EventDetail | null;
}) {
  const [overview, setOverview] = useState<RadarOverview | null>(initialOverview);
  const [feed, setEvents] = useState<EventCard[]>(initialEvents);
  const [selectedId, setSelectedId] = useState<string | null>(
    initialSelectedDetail?.id || initialEvents[0]?.id || null
  );
  const [selectedDetail, setSelectedDetail] = useState<EventDetail | null>(initialSelectedDetail);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [viewTab, setViewTab] = useState<ViewTab>("all");
  const [query, setQuery] = useState("");
  const [entity, setEntity] = useState("");
  const [hours, setHours] = useState<number | null>(48);
  const [sort, setSort] = useState<"heat" | "recent" | "importance">("heat");
  const [loadingEvents, setLoadingEvents] = useState(false);
  const [fetchingNow, setFetchingNow] = useState(false);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);
  const [pendingNew, setPendingNew] = useState(0);
  const [liveConnected, setLiveConnected] = useState(false);
  const reading = useReadingState();
  const localBookmarks = PUBLIC_SITE && viewTab === "bookmarked";
  const events = useMemo(() => {
    if (!PUBLIC_SITE) return feed;
    let list = feed;
    if (localBookmarks) {
      const current = new Map(feed.map((item) => [item.id, item]));
      const since = hours === null ? 0 : Date.now() - hours * 3600000;
      const search = query.trim().toLowerCase();
      list = [];
      for (const { card } of reading.values()) {
        if (!card) continue;
        const item = current.get(card.id) ?? card;
        if (Date.parse(item.last_activity_at) < since || (entity && !item.entities_json.includes(entity))) continue;
        if (search && ![item.title, item.title_zh, item.summary, item.summary_zh].some((s) => s?.toLowerCase().includes(search))) continue;
        list.push(item);
      }
      list.sort((a, b) => sort === "recent"
        ? Date.parse(b.last_activity_at) - Date.parse(a.last_activity_at)
        : sort === "heat" ? b.heat_score - a.heat_score : b.importance_score - a.importance_score);
    }
    return list.map((item) => {
      const state = reading.get(item.id);
      return { ...item, bookmarked: !!state?.bookmarked, is_read: !!state?.is_read };
    });
  }, [feed, reading, localBookmarks, hours, query, entity, sort]);

  const detailCacheRef = useRef<Map<string, EventDetail>>(
    initialSelectedDetail ? new Map([[initialSelectedDetail.id, initialSelectedDetail]]) : new Map()
  );
  const readerScrollRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef(selectedId);

  async function selectEvent(eventId: string) {
    selectedRef.current = eventId;
    setSelectedId(eventId);
    const cached = detailCacheRef.current.get(eventId);
    if (cached) {
      setLoadingDetail(false);
      setSelectedDetail(cached);
      readerScrollRef.current?.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    setLoadingDetail(true);
    try {
      const res = await apiFetch(`/api/events/${eventId}`, { cache: "no-store" });
      if (res.ok) {
        const detail: EventDetail = await res.json();
        detailCacheRef.current.set(detail.id, detail);
        if (selectedRef.current !== eventId) return;
        setSelectedDetail(detail);
        readerScrollRef.current?.scrollTo({ top: 0, behavior: "smooth" });
      }
    } finally {
      if (selectedRef.current === eventId) setLoadingDetail(false);
    }
  }

  useEffect(() => {
    if (!localBookmarks || events.some((item) => item.id === selectedId)) return;
    if (events.length) void selectEvent(events[0].id);
    else {
      selectedRef.current = null;
      setSelectedId(null);
      setSelectedDetail(null);
      setLoadingDetail(false);
    }
  }, [localBookmarks, events, selectedId]);

  async function reloadData(overrides?: {
    tab?: ViewTab;
    q?: string;
    entity?: string;
    hours?: number | null;
    sort?: "heat" | "recent" | "importance";
  }) {
    const nextTab = overrides?.tab ?? viewTab;
    if (PUBLIC_SITE && nextTab === "bookmarked") return;
    const nextQ = overrides?.q ?? query;
    const nextEnt = overrides?.entity ?? entity;
    const nextHours = overrides && "hours" in overrides ? overrides.hours : hours;
    const nextSort = overrides?.sort ?? sort;

    setLoadingEvents(true);
    try {
      const params = new URLSearchParams({ sort: nextSort, limit: "40" });
      if (nextHours !== null) params.set("hours", String(nextHours));
      if (nextTab === "news") params.set("content_kind", "news");
      if (nextTab === "discourse") params.set("content_kind", "discourse");
      if (nextTab === "repos") params.set("credibility", "code_verified");
      if (!PUBLIC_SITE && nextTab === "bookmarked") params.set("bookmarked_only", "true");
      if (nextQ.trim()) params.set("q", nextQ.trim());
      if (nextEnt) params.set("entity", nextEnt);

      const [ovRes, evRes] = await Promise.all([
        apiFetch(`/api/events/overview?hours=${nextHours || 48}`, { cache: "no-store" }),
        apiFetch(`/api/events?${params.toString()}`, { cache: "no-store" }),
      ]);
      if (ovRes.ok) setOverview(await ovRes.json());
      if (evRes.ok) {
        const list: EventCard[] = await evRes.json();
        setEvents(list);
        if (list.length > 0 && !list.some((item) => item.id === selectedId)) {
          void selectEvent(list[0].id);
        }
      }
    } finally {
      setLoadingEvents(false);
    }
  }

  function handleDetailUpdated(next: EventDetail) {
    detailCacheRef.current.set(next.id, next);
    if (selectedRef.current === next.id) setSelectedDetail(next);
    setEvents((prev) =>
      prev.map((e) =>
        e.id === next.id
          ? {
              ...e,
              title_zh: next.title_zh,
              bookmarked: next.bookmarked,
              is_read: next.is_read,
              summary_zh: next.summary_zh,
              deep_brief_json: next.deep_brief_json,
              ai_analysis_json: next.ai_analysis_json,
            }
          : e
      )
    );
  }

  async function handleQuickToggle(eventId: string, patch: { bookmarked?: boolean; is_read?: boolean }) {
    if (PUBLIC_SITE) {
      const item = events.find((item) => item.id === eventId);
      if (item) saveReadingState(item, patch);
      return;
    }
    setEvents((prev) => prev.map((e) => (e.id === eventId ? { ...e, ...patch } : e)));
    if (selectedDetail && selectedDetail.id === eventId) {
      const updated = { ...selectedDetail, ...patch };
      detailCacheRef.current.set(eventId, updated);
      setSelectedDetail(updated);
    }
    await apiFetch(`/api/events/${eventId}/state`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
  }

  async function handleFetchAll() {
    setFetchingNow(true);
    setStatusBanner("正在抓取全网信源与最新讨论...");
    try {
      const res = await apiFetch("/api/sources/fetch-all", { method: "POST" });
      if (!res.ok) {
        setStatusBanner("抓取失败，请检查后端状态。");
        return;
      }
      const data = await res.json();
      detailCacheRef.current.clear();
      setStatusBanner(`已更新：检查 ${data.sources_processed} 个信源，新增 ${data.new_items} 条内容。`);
      await reloadData();
    } catch {
      setStatusBanner("无法连接后端服务。");
    } finally {
      setFetchingNow(false);
    }
  }

  function applyEntity(nextEntity: string) {
    const val = entity === nextEntity ? "" : nextEntity;
    setEntity(val);
    void reloadData({ entity: val });
  }

  async function loadPendingUpdates() {
    setPendingNew(0);
    detailCacheRef.current.clear();
    if (localBookmarks) {
      if (selectedId) await selectEvent(selectedId);
      return;
    }
    await reloadData();
    if (PUBLIC_SITE && selectedId && selectedId === selectedRef.current) await selectEvent(selectedId);
  }

  // Real-time push: backend SSE notifies when the worker ingests new items
  useEffect(() => {
    if (PUBLIC_SITE) {
      let last = initialOverview?.stats.total_items;
      const controller = new AbortController();
      async function checkUpdates() {
        if (document.hidden) return;
        try {
          const res = await apiFetch("/api/stream/status", { cache: "no-store", signal: controller.signal });
          if (!res.ok) throw new Error();
          const { raw_items } = await res.json();
          if (!Number.isFinite(raw_items)) throw new Error();
          if (last !== undefined && raw_items > last) {
            const delta = raw_items - last;
            setPendingNew((n) => n + delta);
          }
          last = raw_items;
          setLiveConnected(true);
        } catch {
          if (!controller.signal.aborted) setLiveConnected(false);
        }
      }
      void checkUpdates();
      const timer = window.setInterval(checkUpdates, 30000);
      document.addEventListener("visibilitychange", checkUpdates);
      return () => {
        controller.abort();
        window.clearInterval(timer);
        document.removeEventListener("visibilitychange", checkUpdates);
      };
    }
    if (!("EventSource" in window)) return;
    const es = new EventSource(`${ADMIN_BASE}/api/stream/events`);
    es.addEventListener("ready", () => setLiveConnected(true));
    es.addEventListener("update", (ev) => {
      try {
        const data = JSON.parse((ev as MessageEvent).data) as { new_items?: number };
        if (data.new_items) setPendingNew((n) => n + data.new_items!);
      } catch {
        /* ignore malformed payload */
      }
    });
    es.onerror = () => setLiveConnected(false);
    es.onopen = () => setLiveConnected(true);
    return () => es.close();
  }, []);

  // Keyboard reading shortcuts: J / K / S / M / O
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.metaKey || e.ctrlKey || e.altKey) {
        return;
      }
      const k = e.key.toLowerCase();
      if (k === "j" || k === "k") {
        if (events.length === 0) return;
        e.preventDefault();
        const curIdx = events.findIndex((item) => item.id === selectedId);
        const nextIdx =
          k === "j"
            ? Math.min(events.length - 1, curIdx < 0 ? 0 : curIdx + 1)
            : Math.max(0, curIdx <= 0 ? 0 : curIdx - 1);
        void selectEvent(events[nextIdx].id);
      } else if (k === "s" && selectedId) {
        e.preventDefault();
        const cur = events.find((item) => item.id === selectedId);
        if (cur) void handleQuickToggle(cur.id, { bookmarked: !cur.bookmarked });
      } else if (k === "m" && selectedId) {
        e.preventDefault();
        const cur = events.find((item) => item.id === selectedId);
        if (cur) void handleQuickToggle(cur.id, { is_read: !cur.is_read });
      } else if (k === "o" && selectedDetail?.primary_url) {
        e.preventDefault();
        window.open(selectedDetail.primary_url, "_blank", "noopener,noreferrer");
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  // Top 3 editorial focus headlines — lets the user grasp today's biggest stories in 3 seconds
  const spotlightEvents = events.slice(0, 3);
  const refreshing = PUBLIC_SITE ? loadingEvents : fetchingNow;

  return (
    <div className="space-y-4">
      {/* ==================== CALM SINGLE-BAR TODAY'S SPOTLIGHT ==================== */}
      <section className="rounded-2xl border border-line bg-surface px-4 py-3 shadow-card sm:px-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
            <span className="inline-flex shrink-0 items-center gap-1.5 text-xs font-bold text-accent-fg">
              <span className="h-2 w-2 rounded-full bg-accent" />
              今日必看
            </span>
            <div className="flex min-w-0 flex-wrap items-center gap-1.5">
              {spotlightEvents.map((ev, idx) => {
                const active = ev.id === selectedId;
                return (
                  <button
                    key={ev.id}
                    type="button"
                    onClick={() => void selectEvent(ev.id)}
                    className={`inline-flex max-w-[310px] items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition ${
                      active
                        ? "border-accent bg-accent-soft font-semibold text-accent-fg"
                        : "border-line bg-subtle/60 text-ink-2 hover:border-line-strong hover:text-ink"
                    }`}
                  >
                    <span className="font-mono-num text-[10px] font-bold opacity-65">0{idx + 1}</span>
                    <span className="truncate">{ev.title_zh || ev.title}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <span
              title={liveConnected ? "实时推送已连接" : "实时推送未连接（自动重连中）"}
              className="inline-flex items-center gap-1 text-[11px] text-ink-3"
            >
              <span className={`h-1.5 w-1.5 rounded-full ${liveConnected ? "bg-emerald-500" : "bg-stone-400"}`} />
              {liveConnected ? "实时" : "离线"}
            </span>
            <button
              type="button"
              disabled={refreshing}
              onClick={PUBLIC_SITE ? loadPendingUpdates : handleFetchAll}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-subtle/70 px-3 py-1.5 text-xs font-medium text-ink-2 transition hover:border-line-strong hover:text-ink disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
              {fetchingNow ? "抓取中..." : "刷新"}
            </button>

            <Link
              href="/studio"
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:opacity-90"
            >
              <PenTool className="h-3.5 w-3.5" />
              发帖工坊
            </Link>
          </div>
        </div>

        {pendingNew > 0 && !localBookmarks && (
          <button
            type="button"
            onClick={() => void loadPendingUpdates()}
            className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-xl border border-emerald-600/25 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-800 transition hover:bg-emerald-500/15 dark:text-emerald-300"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            有 {pendingNew} 条新内容，点击加载
          </button>
        )}

        {statusBanner && (
          <div className="mt-2.5 flex items-center justify-between rounded-xl border border-accent/25 bg-accent-soft px-3 py-1.5 text-xs text-accent-fg">
            <span>{statusBanner}</span>
            <button type="button" onClick={() => setStatusBanner(null)}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </section>

      {/* ==================== MASTER-DETAIL SPLIT-PANE READER ==================== */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[395px_minmax(0,1fr)] xl:grid-cols-[420px_minmax(0,1fr)]">
        {/* LEFT: UNCLUTTERED EDITORIAL LIST */}
        <section className="flex flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-card lg:sticky lg:top-[4.25rem] lg:h-[calc(100vh-5.5rem)]">
          {/* Calm 2-Row Filter Header */}
          <div className="shrink-0 space-y-2.5 border-b border-line px-3.5 py-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1">
                {(
                  [
                    ["all", "全部"],
                    ["news", "新闻"],
                    ["repos", "开源"],
                    ["discourse", "热议"],
                    ["bookmarked", "收藏"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => {
                      setViewTab(key);
                      if (PUBLIC_SITE && key === "bookmarked") {
                        setHours(null);
                        setQuery("");
                        setEntity("");
                      }
                      void reloadData({ tab: key });
                    }}
                    className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                      viewTab === key
                        ? "bg-accent-soft text-accent-fg"
                        : "text-ink-2 hover:bg-subtle hover:text-ink"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <select
                value={hours === null ? "all" : String(hours)}
                onChange={(e) => {
                  const val = e.target.value === "all" ? null : Number(e.target.value);
                  setHours(val);
                  void reloadData({ hours: val });
                }}
                className="rounded-lg border border-line bg-subtle/70 px-2 py-1 text-[11px] font-medium text-ink-2 focus:border-accent focus:outline-none"
              >
                <option value="24">24h</option>
                <option value="48">48h</option>
                <option value="168">7天</option>
                <option value="all">全部</option>
              </select>
            </div>

            <div className="flex items-center gap-1.5">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void reloadData();
                }}
                className="relative flex-1"
              >
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-ink-3" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="搜索关键词、模型或公司..."
                  className="w-full rounded-lg border border-line bg-subtle/60 py-1.5 pl-8 pr-2.5 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
                />
              </form>

              <select
                value={sort}
                onChange={(e) => {
                  const next = e.target.value as "heat" | "recent" | "importance";
                  setSort(next);
                  void reloadData({ sort: next });
                }}
                className="rounded-lg border border-line bg-subtle/60 px-2 py-1.5 text-[11px] font-medium text-ink-2 focus:border-accent focus:outline-none"
              >
                <option value="heat">按热度</option>
                <option value="recent">按最新</option>
                <option value="importance">按重要</option>
              </select>
            </div>

            {entity && (
              <div className="flex items-center justify-between rounded-lg bg-accent-soft/70 px-2.5 py-1 text-[11px] text-accent-fg">
                <span>正在看实体：#{entity}</span>
                <button type="button" onClick={() => applyEntity(entity)} className="font-semibold hover:underline">
                  清除
                </button>
              </div>
            )}
          </div>

          {/* Spacious, Calm Scannable Rows (4 Signals Only!) */}
          <div className="min-h-0 flex-1 divide-y divide-line/80 overflow-y-auto overscroll-contain">
            {loadingEvents ? (
              <div className="space-y-3 p-3.5">
                {[1, 2, 3, 4, 5].map((n) => (
                  <div key={n} className="h-20 animate-pulse rounded-xl bg-subtle/60" />
                ))}
              </div>
            ) : events.length === 0 ? (
              <div className="p-10 text-center">
                <ShieldCheck className="mx-auto h-7 w-7 text-ink-3" />
                <p className="mt-2 text-xs font-medium text-ink">当前筛选暂无内容</p>
              </div>
            ) : (
              events.map((ev) => {
                const isSelected = ev.id === selectedId;
                const cred = CREDIBILITY_META[ev.credibility_status] || CREDIBILITY_META.unverified;
                const primarySource = ev.source_names?.[0] || "AI HOT";
                const lead =
                  ev.ai_analysis_json?.one_liner_zh ||
                  ev.deep_brief_json?.one_liner_zh ||
                  ev.summary_zh ||
                  ev.summary;

                return (
                  <div
                    key={ev.id}
                    onClick={() => void selectEvent(ev.id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        void selectEvent(ev.id);
                      }
                    }}
                    className={`group relative cursor-pointer px-4 py-3.5 transition-colors ${
                      isSelected ? "bg-accent-soft/60" : "hover:bg-surface-hover"
                    } ${ev.is_read && !isSelected ? "opacity-65" : ""}`}
                  >
                    {isSelected && (
                      <span className="absolute bottom-2.5 left-0 top-2.5 w-[3px] rounded-r-full bg-accent" />
                    )}

                    {/* Line 1: Quiet Meta */}
                    <div className="flex items-center justify-between gap-2 text-[11px] text-ink-3">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${cred.dotClass}`} />
                        <span className="truncate font-medium text-ink-2">{primarySource}</span>
                      </div>
                      <span className="font-mono-num shrink-0">{formatRelativeTime(ev.last_activity_at)}</span>
                    </div>

                    {/* Line 2: Crisp Headline */}
                    <h3
                      className={`mt-1.5 line-clamp-2 text-[14px] font-semibold leading-snug ${
                        isSelected ? "text-accent-fg" : "text-ink group-hover:text-accent-fg"
                      }`}
                    >
                      {ev.title_zh || ev.title}
                    </h3>

                    {/* Line 3: 1-Line Focus Summary */}
                    {lead && (
                      <p className="mt-1 line-clamp-1 text-[12px] text-ink-2">{lead}</p>
                    )}

                    {/* Line 4: Minimal Signal Chips + Hover Actions */}
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 text-[10px]">
                        {ev.ai_analysis_json && (
                          <span className="inline-flex items-center gap-0.5 font-semibold text-accent-fg">
                            <Sparkles className="h-2.5 w-2.5" />
                            已精炼
                          </span>
                        )}
                        {ev.has_repo_intel && (
                          <span className="inline-flex items-center gap-0.5 text-teal-700 dark:text-teal-300">
                            <GitBranch className="h-2.5 w-2.5" />
                            开源
                          </span>
                        )}
                        {(ev.discussion_count || 0) > 0 && (
                          <span className="inline-flex items-center gap-0.5 text-amber-700 dark:text-amber-300">
                            <MessageSquareQuote className="h-2.5 w-2.5" />
                            {ev.discussion_count} 观点
                          </span>
                        )}
                        {!ev.ai_analysis_json && !ev.has_repo_intel && !(ev.discussion_count || 0) && (
                          <span className="text-ink-3">{cred.label}</span>
                        )}
                      </div>

                      <div
                        className={`flex items-center gap-1 transition-opacity ${
                          ev.bookmarked || ev.is_read ? "opacity-100" : "opacity-0 group-hover:opacity-100"
                        }`}
                        onClick={(e) => e.stopPropagation()}
                      >
                        <button
                          type="button"
                          onClick={() => void handleQuickToggle(ev.id, { bookmarked: !ev.bookmarked })}
                          className={`rounded p-1 ${
                            ev.bookmarked ? "text-amber-600" : "text-ink-3 hover:text-ink"
                          }`}
                          title="收藏"
                        >
                          <Bookmark className={`h-3 w-3 ${ev.bookmarked ? "fill-current" : ""}`} />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleQuickToggle(ev.id, { is_read: !ev.is_read })}
                          className={`rounded p-1 ${
                            ev.is_read ? "text-emerald-600" : "text-ink-3 hover:text-ink"
                          }`}
                          title="已读"
                        >
                          <Check className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </section>

        {/* RIGHT: SPACIOUS, 4-TAB LAYERED DEEP READER */}
        <section
          ref={readerScrollRef}
          className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-7 lg:h-[calc(100vh-5.5rem)] lg:overflow-y-auto"
        >
          {loadingDetail ? (
            <div className="space-y-4">
              <div className="h-5 w-40 animate-pulse rounded bg-subtle" />
              <div className="h-8 w-4/5 animate-pulse rounded bg-subtle" />
              <div className="h-20 animate-pulse rounded-xl bg-subtle/70" />
              <div className="h-44 animate-pulse rounded-xl bg-subtle/50" />
            </div>
          ) : selectedDetail ? (
            <EventReaderPane
              key={selectedDetail.id}
              event={selectedDetail}
              onEventUpdated={handleDetailUpdated}
              onSelectEventId={(id) => void selectEvent(id)}
              onSelectEntity={applyEntity}
              showStandaloneLink
            />
          ) : (
            <div className="flex h-full min-h-[380px] flex-col items-center justify-center text-center">
              <Sparkles className="h-8 w-8 text-accent/60" />
              <p className="font-editorial mt-3 text-lg font-bold text-ink">在左侧选择一条情报开始阅读</p>
              <p className="mt-1 text-xs text-ink-3">
                事实原文 · 社区正反观点 · 可一键复制的原创感悟，清晰分层互不干扰
              </p>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
