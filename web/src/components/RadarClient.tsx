"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { usePageNavigation } from "@/components/PageNavigation";
import {
  BadgeCheck,
  Bookmark,
  Check,
  ChevronDown,
  Flame,
  AlignJustify,
  Rows2,
  Inbox,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { ADMIN_BASE, apiFetch, CATEGORY_LABELS, CREDIBILITY_META, PUBLIC_SITE, formatRelativeTime } from "@/lib/api";
import { saveReadingState, useReadingState } from "@/lib/reading";
import type { EventCard, EventDetail } from "@/lib/types";
import { EventReaderPane } from "@/components/EventReaderPane";

type ViewTab = "all" | "featured" | "news" | "repos" | "discourse" | "bookmarked";

export function RadarClient({ initialEvents, initialTime }: { initialEvents: EventCard[] | null; initialTime: number }) {
  const [displayTime, setDisplayTime] = useState(initialTime);
  useEffect(() => {
    const timer = window.setInterval(() => setDisplayTime(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const feedRequest = useRef<AbortController | null>(null);
  const appliedQuery = useRef("");
  const [feed, setEvents] = useState<EventCard[]>(initialEvents ?? []);
  const [selectedId, setSelectedId] = useState<string | null>(initialEvents?.[0]?.id ?? null);
  const [selectedDetail, setSelectedDetail] = useState<EventDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(!!selectedId);
  const [detailError, setDetailError] = useState(false);
  const [feedError, setFeedError] = useState(initialEvents === null);
  const [compact, setCompact] = useState(false);
  const [composing, setComposing] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  const [viewTab, setViewTab] = useState<ViewTab>("all");
  const [query, setQuery] = useState("");
  const [entity, setEntity] = useState("");
  const [firstPartyOnly, setFirstPartyOnly] = useState(false);
  const [hours, setHours] = useState<number | null>(48);
  const [sort, setSort] = useState<"heat" | "recent" | "importance">("heat");
  const [hotEvents, setHotEvents] = useState<EventCard[]>(() =>
    (initialEvents ?? [])
      .filter((ev) => (ev.content_kind || "news") === "news")
      .slice()
      .sort((a, b) => b.heat_score - a.heat_score)
      .slice(0, 5)
  );
  const [hotCollapsed, setHotCollapsed] = useState(false);
  const hotRequest = useRef<AbortController | null>(null);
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
        if (firstPartyOnly && item.credibility_status !== "official_confirmed") continue;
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
  }, [feed, reading, localBookmarks, hours, query, entity, sort, firstPartyOnly]);

  const detailCacheRef = useRef(new Map<string, EventDetail>());
  const detailRequest = useRef<AbortController | null>(null);
  const readerScrollRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef(selectedId);

  async function selectEvent(eventId: string | null) {
    detailRequest.current?.abort();
    detailRequest.current = null;
    selectedRef.current = eventId;
    setSelectedId(eventId);
    setDetailError(false);
    if (!eventId || !window.matchMedia("(min-width: 1024px)").matches) {
      setSelectedDetail(null);
      setLoadingDetail(false);
      return;
    }
    readerScrollRef.current?.scrollTo({ top: 0 });
    const cached = detailCacheRef.current.get(eventId);
    if (cached) {
      setLoadingDetail(false);
      setSelectedDetail(cached);
      return;
    }
    const controller = new AbortController();
    detailRequest.current = controller;
    setLoadingDetail(true);
    setSelectedDetail(null);
    try {
      const res = await apiFetch(`/api/events/${eventId}`, { cache: "no-store", signal: controller.signal });
      if (!res.ok) throw new Error();
      const detail: EventDetail = await res.json();
      if (controller.signal.aborted || selectedRef.current !== eventId) return;
      detailCacheRef.current.set(detail.id, detail);
      setSelectedDetail(detail);
    } catch {
      if (!controller.signal.aborted) setDetailError(true);
    } finally {
      if (detailRequest.current === controller) setLoadingDetail(false);
    }
  }

  async function refreshHotStrip() {
    hotRequest.current?.abort();
    const controller = new AbortController();
    hotRequest.current = controller;
    try {
      const res = await apiFetch("/api/events?sort=heat&hours=48&limit=5&content_kind=news", {
        cache: "no-store",
        signal: controller.signal,
      });
      if (!res.ok) return;
      const list: EventCard[] = await res.json();
      if (!controller.signal.aborted && Array.isArray(list)) {
        setHotEvents(list.slice(0, 5));
      }
    } catch {
      // Preserve initialEvents-derived fallback when offline or aborted.
    } finally {
      if (hotRequest.current === controller) hotRequest.current = null;
    }
  }

  useEffect(() => {
    void refreshHotStrip();
    const desktop = window.matchMedia("(min-width: 1024px)");
    function loadReader() {
      if (desktop.matches && selectedRef.current) void selectEvent(selectedRef.current);
    }
    loadReader();
    desktop.addEventListener("change", loadReader);
    return () => {
      desktop.removeEventListener("change", loadReader);
      detailRequest.current?.abort();
      feedRequest.current?.abort();
      hotRequest.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!localBookmarks || events.some((item) => item.id === selectedId)) return;
    void selectEvent(events[0]?.id ?? null);
  }, [localBookmarks, events, selectedId]);

  async function reloadData(overrides?: {
    tab?: ViewTab;
    q?: string;
    entity?: string;
    hours?: number | null;
    sort?: "heat" | "recent" | "importance";
    firstPartyOnly?: boolean;
  }, preserveReader = false) {
    const nextTab = overrides?.tab ?? viewTab;
    if (preserveReader && feedRequest.current) return false;
    feedRequest.current?.abort();
    if (!preserveReader) setFeedError(false);
    if (PUBLIC_SITE && nextTab === "bookmarked") {
      feedRequest.current = null;
      setLoadingEvents(false);
      return true;
    }
    const controller = new AbortController();
    feedRequest.current = controller;
    const nextQ = preserveReader ? appliedQuery.current : overrides?.q ?? query;
    appliedQuery.current = nextQ;
    const nextEnt = overrides?.entity ?? entity;
    const nextHours = overrides && "hours" in overrides ? overrides.hours : hours;
    const nextSort = overrides?.sort ?? sort;
    const nextFirstParty = overrides && "firstPartyOnly" in overrides ? !!overrides.firstPartyOnly : firstPartyOnly;

    setLoadingEvents(!preserveReader);
    try {
      const params = new URLSearchParams(nextTab === "featured"
        ? { featured: "true", limit: "12" }
        : { sort: nextSort, limit: PUBLIC_SITE ? "45" : "40" });
      if (nextHours !== null) params.set("hours", String(nextHours));
      if (nextTab === "news") params.set("content_kind", "news");
      if (nextTab === "discourse") params.set("content_kind", "discourse");
      if (nextTab === "repos") params.set("credibility", "code_verified");
      if (!PUBLIC_SITE && nextTab === "bookmarked") params.set("bookmarked_only", "true");
      if (nextFirstParty) params.set("first_party_only", "true");
      if (nextQ.trim()) params.set("q", nextQ.trim());
      if (nextEnt) params.set("entity", nextEnt);

      const evRes = await apiFetch(`/api/events?${params}`, { cache: "no-store", signal: controller.signal });
      if (!evRes.ok) throw new Error();
      const list: EventCard[] = await evRes.json();
      if (controller.signal.aborted) return false;
      const active = selectedRef.current;
      if (nextTab !== "featured" && preserveReader && active && !list.some((item) => item.id === active)) {
        const current = feed.find((item) => item.id === active);
        if (current) list.push(current);
      }
      setEvents(list);
      setFeedError(false);
      if (!preserveReader) listRef.current?.scrollTo({ top: 0 });
      if (!active || !list.some((item) => item.id === active)) {
        void selectEvent(list[0]?.id ?? null);
      }
      return true;
    } catch {
      if (!controller.signal.aborted) {
        if (preserveReader) setLiveConnected(false);
        else setFeedError(true);
      }
      return false;
    } finally {
      if (feedRequest.current === controller) {
        feedRequest.current = null;
        setLoadingEvents(false);
      }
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
    if (PUBLIC_SITE) return;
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
      void refreshHotStrip();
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
    if (PUBLIC_SITE) {
      setFetchingNow(true);
      setStatusBanner(null);
      void refreshHotStrip();
      const ok = await reloadData(undefined, true);
      setFetchingNow(false);
      if (!ok && !feedRequest.current) setStatusBanner("刷新失败，已保留原列表。");
      if (ok) setLiveConnected(true);
      return;
    }
    setPendingNew(0);
    detailCacheRef.current.clear();
    void refreshHotStrip();
    await reloadData();
  }

  const latestReload = useRef(reloadData);
  useEffect(() => {
    latestReload.current = reloadData;
  });

  useEffect(() => {
    if (composing || localBookmarks || query === appliedQuery.current) return;
    const timer = window.setTimeout(() => {
      if (query !== appliedQuery.current) void latestReload.current({ q: query });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query, composing, localBookmarks]);

  // Real-time push: backend SSE notifies when the worker ingests new items
  useEffect(() => {
    if (PUBLIC_SITE) {
      let last: number | undefined;
      let lastEvents: number | undefined;
      let checking = false;
      const controller = new AbortController();
      async function checkUpdates() {
        if (document.hidden || checking || feedRequest.current) return;
        checking = true;
        try {
          const res = await apiFetch("/api/stream/status", { cache: "no-store", signal: controller.signal });
          if (!res.ok) throw new Error();
          const { raw_items, events } = await res.json();
          if (controller.signal.aborted) return;
          if (!Number.isFinite(raw_items)) throw new Error();
          if (last !== undefined && (last !== raw_items || lastEvents !== events)) {
            if (!(await latestReload.current(undefined, true))) return;
          }
          last = raw_items;
          lastEvents = events;
          setLiveConnected(true);
        } catch {
          if (!controller.signal.aborted) setLiveConnected(false);
        } finally {
          checking = false;
        }
      }
      void checkUpdates();
      const timer = window.setInterval(checkUpdates, 30000);
      document.addEventListener("visibilitychange", checkUpdates);
      return () => {
        controller.abort();
        feedRequest.current?.abort();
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
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.metaKey || e.ctrlKey || e.altKey ||
          e.defaultPrevented || e.isComposing || document.querySelector("dialog[open]") ||
          !window.matchMedia("(min-width: 1024px)").matches || feedError || loadingEvents) {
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
        listRef.current?.children[nextIdx]?.scrollIntoView({ block: "nearest" });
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

  const router = usePageNavigation();
  function openArticle(id: string) {
    if (window.matchMedia("(max-width: 1023px)").matches) {
      router.push(`/events/${encodeURIComponent(id)}?from=feed`);
      return;
    }
    void selectEvent(id);
  }
  function switchTab(tab: ViewTab) {
    setViewTab(tab);
    if (PUBLIC_SITE && (tab === "bookmarked" || localBookmarks)) {
      const nextHours = tab === "bookmarked" ? null : 48;
      setHours(nextHours);
      setQuery("");
      setEntity("");
      setFirstPartyOnly(false);
      void reloadData({ tab, hours: nextHours, q: "", entity: "", firstPartyOnly: false });
    } else {
      void reloadData({ tab });
    }
  }
  const refreshing = fetchingNow || loadingEvents;
  const preview = events.find(event => event.id === selectedId) ?? hotEvents.find(event => event.id === selectedId);
  const filtered = !!(query || entity || firstPartyOnly || hours !== (localBookmarks ? null : 48));
  function clearFilters() {
    const nextHours = localBookmarks ? null : 48;
    setQuery("");
    setEntity("");
    setFirstPartyOnly(false);
    setHours(nextHours);
    void reloadData({ q: "", entity: "", firstPartyOnly: false, hours: nextHours });
  }

  return (
    <div className="grid min-w-0 grid-cols-1 lg:h-[calc(100dvh-9rem)] lg:min-h-[480px] lg:grid-cols-[36%_minmax(0,1fr)] xl:grid-cols-[34%_minmax(0,1fr)]">
      <section className="flex min-h-0 min-w-0 flex-col lg:border-r lg:border-line lg:pr-6 xl:pr-8">
        <div className="mb-4 flex items-center justify-between">
          <h1 className="text-2xl font-bold leading-8 text-ink">今日情报</h1>
          <div className="flex items-center gap-2">
            <span role="status" className="inline-flex items-center gap-1.5 text-xs text-ink-3">
              <span className={`h-1.5 w-1.5 rounded-full ${liveConnected ? "bg-emerald-500" : "bg-ink-3"}`} />
              {liveConnected ? PUBLIC_SITE ? "自动更新" : "实时更新" : "未连接"}
            </span>
            <button type="button" className="tool-button" aria-pressed={compact} aria-label="紧凑列表"
              title={compact ? "显示摘要" : "紧凑列表"} onClick={() => setCompact(!compact)}>
              {compact ? <Rows2 size={16} /> : <AlignJustify size={16} />}
            </button>
            {!localBookmarks && (
              <button
                type="button"
                title={PUBLIC_SITE ? "刷新列表" : "同步信源"}
                aria-label={PUBLIC_SITE ? "刷新列表" : "同步信源"}
                disabled={refreshing}
                onClick={PUBLIC_SITE ? loadPendingUpdates : handleFetchAll}
                className="tool-button disabled:opacity-50"
              >
                <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
              </button>
            )}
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
          <div role="status" className="mb-3 flex items-center justify-between rounded-lg border border-accent/25 bg-accent-soft px-3 py-1.5 text-xs text-accent-fg">
            <span>{statusBanner}</span>
            <button type="button" aria-label="关闭提示" onClick={() => setStatusBanner(null)}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
          <div className="flex shrink-0 flex-col-reverse gap-3 border-b border-line">
            <div className="flex items-center justify-between gap-1">
              <div className="flex min-w-0 items-center gap-2.5 overflow-x-auto sm:gap-5 lg:gap-3.5 xl:gap-5">
                {(
                  [
                    ["all", "全部"],
                    ["featured", "精选"],
                    ["news", "新闻"],
                    ["repos", "开源"],
                    ["discourse", "热议"],
                    ["bookmarked", "收藏"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => switchTab(key)}
                    aria-pressed={viewTab === key}
                    className={`shrink-0 border-b-2 pb-2.5 pt-1.5 text-[13px] font-medium transition-colors ${
                      viewTab === key
                        ? "border-accent font-semibold text-accent-fg"
                        : "border-transparent text-ink-2 hover:text-accent-fg"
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
                aria-label="时间范围" className="mb-1.5 shrink-0 bg-transparent text-xs font-medium text-ink-2"
              >
                <option value="24">24h</option>
                <option value="48">48h</option>
                <option value="168">7天</option>
                <option value="all">{viewTab === "featured" ? "30天" : "全部"}</option>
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
                <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-ink-3" />
                <input
                  type="text" maxLength={160}
                  onCompositionStart={() => setComposing(true)}
                  onCompositionEnd={() => setComposing(false)}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  aria-label="筛选情报" placeholder="搜索标题、模型或公司"
                  className="h-10 w-full rounded-lg border border-line bg-subtle/75 pl-9 pr-9 text-[13px] text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
                />
                {query && (
                  <button type="button" aria-label="清空搜索" title="清空搜索" className="tool-button absolute right-0.5 top-0.5"
                    onClick={() => { setQuery(""); void reloadData({ q: "" }); }}><X size={15} /></button>
                )}
              </form>

              <button
                type="button"
                aria-pressed={firstPartyOnly}
                title="仅看官方一手发布"
                onClick={() => {
                  const next = !firstPartyOnly;
                  setFirstPartyOnly(next);
                  void reloadData({ firstPartyOnly: next });
                }}
                className={`inline-flex h-10 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition-colors ${
                  firstPartyOnly
                    ? "border-emerald-600/35 bg-emerald-500/10 text-emerald-800 dark:border-emerald-400/35 dark:bg-emerald-500/15 dark:text-emerald-300"
                    : "border-line bg-canvas text-ink-2 hover:border-line-strong hover:text-ink"
                }`}
              >
                <BadgeCheck size={14} className="shrink-0" />
                <span>一手官方</span>
              </button>

              {viewTab !== "featured" && <select
                value={sort}
                onChange={(e) => {
                  const next = e.target.value as "heat" | "recent" | "importance";
                  setSort(next);
                  void reloadData({ sort: next });
                }}
                aria-label="排序" className="h-10 rounded-lg border border-line bg-canvas px-2 text-[13px] font-medium text-ink-2 focus:border-accent focus:outline-none"
              >
                <option value="heat">按热度</option>
                <option value="recent">按最新</option>
                <option value="importance">按重要</option>
              </select>}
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

          {(viewTab === "all" || viewTab === "featured") && !filtered && hotEvents.length > 0 && (
            <div aria-label="48h 热点榜" className="shrink-0 border-b border-line bg-subtle/40 px-2 py-2 sm:px-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-ink">
                  <Flame size={13} className="shrink-0 text-amber-500" />
                  <span>48h 热点榜</span>
                  <span className="font-normal text-ink-3">Top {hotEvents.length}</span>
                </div>
                <button
                  type="button"
                  aria-expanded={!hotCollapsed}
                  onClick={() => setHotCollapsed((v) => !v)}
                  className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] font-medium text-ink-3 transition-colors hover:bg-subtle hover:text-ink"
                >
                  <span>{hotCollapsed ? "展开" : "收起"}</span>
                  <ChevronDown size={13} className={`transition-transform ${hotCollapsed ? "-rotate-90" : ""}`} />
                </button>
              </div>
              {!hotCollapsed && (
                <ol className="mt-1.5 space-y-0.5">
                  {hotEvents.map((ev, idx) => {
                    const selected = ev.id === selectedId;
                    const title = ev.title_zh || ev.title;
                    const sourceCount = Math.max(1, ev.source_count || ev.source_names?.length || 1);
                    return (
                      <li key={ev.id}>
                        <button
                          type="button"
                          onClick={() => openArticle(ev.id)}
                          aria-current={selected ? "true" : undefined}
                          className={`group flex w-full min-w-0 items-center gap-2 rounded-md px-1.5 py-1 text-left transition-colors ${
                            selected
                              ? "lg:bg-accent-soft lg:text-accent-fg"
                              : "text-ink hover:bg-surface hover:text-accent-fg"
                          }`}
                        >
                          <span
                            className={`w-4 shrink-0 font-mono-num text-[11px] font-semibold ${
                              idx < 3 ? "text-accent-fg" : "text-ink-3"
                            }`}
                          >
                            0{idx + 1}
                          </span>
                          <span className="min-w-0 flex-1 truncate text-xs font-medium">
                            {title}
                          </span>
                          <span className="shrink-0 rounded bg-surface px-1.5 py-0.5 text-[11px] font-medium tabular-nums text-ink-3 ring-1 ring-inset ring-line/70">
                            {sourceCount} 源
                          </span>
                          <span
                            title={`热度 ${Math.round(ev.heat_score)}`}
                            className="inline-flex w-8 shrink-0 items-center justify-end gap-0.5 text-[11px] font-medium tabular-nums text-ink-3"
                          >
                            <Flame size={10} className="shrink-0 text-amber-500/90" />
                            {Math.round(ev.heat_score)}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ol>
              )}
            </div>
          )}

          <div ref={listRef} aria-label="情报列表" aria-busy={loadingEvents}
            className="min-h-0 flex-1 divide-y divide-line lg:overflow-y-auto lg:overscroll-contain">
            {loadingEvents ? (
              <div role="status" aria-label="正在加载情报" className="space-y-6 px-3 py-5 motion-safe:animate-pulse">
                {[1, 2, 3, 4, 5].map(n => (
                  <div key={n} className="space-y-3">
                    <div className="h-2.5 w-1/3 rounded bg-line" />
                    <div className="h-4 w-full rounded bg-subtle" />
                    {!compact && <div className="h-3 w-3/4 rounded bg-subtle" />}
                  </div>
                ))}
              </div>
            ) : feedError || !events.length ? (
              <div className="flex flex-col items-center gap-3 py-12 text-sm text-ink-2">
                <Inbox size={26} className="text-ink-3" />
                <p role="status">{feedError ? "情报加载失败" : localBookmarks && !filtered ? "还没有收藏的情报" : !filtered && viewTab === "all" ? "最近 48 小时暂无情报" : "没有符合条件的情报"}</p>
                {feedError || filtered ? (
                  <button type="button" onClick={feedError ? () => void reloadData() : clearFilters}
                    className="font-medium text-accent-fg hover:underline">{feedError ? "重试" : "重置筛选"}</button>
                ) : viewTab === "all" ? (
                  <button type="button" onClick={() => {
                    setHours(null);
                    void reloadData({ hours: null });
                  }} className="text-accent-fg hover:underline">查看历史情报</button>
                ) : (
                  <button type="button" onClick={() => switchTab("all")} className="text-accent-fg hover:underline">查看全部情报</button>
                )}
              </div>
            ) : events.map((ev, index) => {
              const selected = ev.id === selectedId;
              const cred = CREDIBILITY_META[ev.credibility_status] ?? CREDIBILITY_META.unverified;
              const title = ev.title_zh || ev.title;
              const lead = ev.ai_analysis_json?.one_liner_zh || ev.deep_brief_json?.one_liner_zh || ev.summary_zh || ev.summary;
              return (
                <article key={ev.id}
                  className={`group relative px-2 sm:px-3.5 ${compact ? "py-2.5" : "pb-2 pt-3.5"} ${selected ? "lg:bg-accent-soft" : "hover:bg-subtle"}`}>
                  {selected && <span className="absolute inset-y-0 left-0 hidden w-[3px] bg-accent lg:block" />}
                  <div className={`flex items-center justify-between gap-2 text-xs text-ink-3 ${compact ? "pr-16" : ""}`}>
                    <span className="flex min-w-0 items-center gap-1.5">
                      {(viewTab === "featured" || sort === "heat") && index < 3 && !localBookmarks && <span className="mr-1 font-semibold tabular-nums text-accent-fg">0{index + 1}</span>}
                      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${cred.dotClass}`} />
                      <span className="truncate">{ev.source_names?.[0] || "AI HOT"}</span>
                    </span>
                    <time className="shrink-0 tabular-nums" dateTime={ev.last_activity_at}>{formatRelativeTime(ev.last_activity_at, displayTime)}</time>
                  </div>
                  <h3 className={`mt-1 font-semibold leading-relaxed ${compact ? "text-sm" : "text-[15px]"} ${selected ? "text-ink lg:text-accent-fg" : ev.is_read ? "text-ink-3" : "text-ink group-hover:text-accent-fg"}`}>
                    <button type="button" aria-current={selected ? "true" : undefined} onClick={() => openArticle(ev.id)}
                      className="w-full text-left after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-accent">
                      <span className="line-clamp-2 break-words">{title}</span>
                    </button>
                  </h3>
                  {viewTab === "featured" && ev.selection_reason && (
                    <p className="mt-1 text-xs leading-5 text-accent-fg">{ev.selection_reason}</p>
                  )}
                  {!compact && lead && lead !== title && (
                    <p className="mt-1 line-clamp-1 break-words text-[13px] leading-5 text-ink-2">{lead}</p>
                  )}
                  <div className={compact ? "absolute right-1 top-0.5 sm:right-2" : "mt-1 flex items-center justify-between gap-2"}>
                    {!compact && (
                      <div className="flex min-w-0 items-center gap-2 truncate text-xs text-ink-3">
                        <span className="truncate">{ev.has_repo_intel ? "开源项目" : CATEGORY_LABELS[ev.category] || cred.label}</span>
                        {!!ev.discussion_count && <span className="shrink-0">· {ev.discussion_count} 观点</span>}
                        {ev.ai_analysis_json && <span className="truncate text-accent-fg">已精炼</span>}
                      </div>
                    )}
                    <div className="relative flex shrink-0">
                      <button type="button" onClick={() => void handleQuickToggle(ev.id, { bookmarked: !ev.bookmarked })}
                        aria-pressed={ev.bookmarked} aria-label="收藏情报" title={ev.bookmarked ? "取消收藏" : "收藏"}
                        className={`tool-button h-8 w-8 ${ev.bookmarked ? "text-amber-600 dark:text-amber-400" : "text-ink-3 hover:text-accent-fg"}`}>
                        <Bookmark size={15} className={ev.bookmarked ? "fill-current" : ""} />
                      </button>
                      <button type="button" onClick={() => void handleQuickToggle(ev.id, { is_read: !ev.is_read })}
                        aria-pressed={ev.is_read} aria-label="标记已读" title={ev.is_read ? "标为未读" : "标为已读"}
                        className={`tool-button h-8 w-8 ${ev.is_read ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300" : "text-ink-3 hover:text-accent-fg"}`}>
                        <Check size={16} />
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </section>

        <section
          ref={readerScrollRef}
          className="hidden min-w-0 overflow-y-auto pb-6 lg:block lg:pl-8 xl:pl-12 xl:pr-4"
        >
          {feedError || (!events.length && !selectedId) ? (
            <div className="grid h-full place-items-center text-sm text-ink-3">
              {feedError ? "暂时无法读取情报" : "暂无可阅读的情报"}
            </div>
          ) : loadingDetail || detailError ? (
            <div className="pt-2">
              <div className="text-sm text-ink-3">{preview?.source_names?.[0]}</div>
              <h2 className="mt-5 text-2xl font-bold leading-snug text-ink">{preview?.title_zh || preview?.title}</h2>
              <p className="mt-4 break-words text-[15px] leading-7 text-ink-2">{preview?.summary_zh || preview?.summary}</p>
              {detailError && selectedId ? (
                <div role="alert" className="mt-6 flex items-center gap-3 border-t border-line pt-5 text-sm text-ink-2">
                  完整内容暂时无法加载
                  <button type="button" onClick={() => void selectEvent(selectedId)}
                    className="flex items-center gap-1.5 font-medium text-accent-fg"><RefreshCw size={14} />重试</button>
                </div>
              ) : (
                <div role="status" aria-label="正在加载详情" className="mt-6 space-y-4 motion-safe:animate-pulse">
                  <div className="h-5 w-40 rounded bg-line" />
                  <div className="h-4 w-4/5 rounded bg-subtle" />
                  <div className="h-4 rounded bg-subtle" />
                </div>
              )}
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
          ) : null}
        </section>
    </div>
  );
}
