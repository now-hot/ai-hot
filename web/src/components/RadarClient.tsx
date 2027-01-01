"use client";

import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { usePageNavigation } from "@/components/PageNavigation";
import {
  BadgeCheck,
  Bookmark,
  Check,
  ChevronDown,
  ChevronUp,
  Clock3,
  EyeOff,
  Keyboard,
  SlidersHorizontal,
  Maximize2,
  Minimize2,
  Layers3,
  Gauge,
  ArrowLeft,
  ArrowRight,
  Flame,
  AlignJustify,
  Rows2,
  Inbox,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { ADMIN_BASE, apiFetch, CATEGORY_LABELS, CREDIBILITY_META, PUBLIC_SITE, formatRelativeTime } from "@/lib/api";
import { clearClientCache, fetchJsonCached, getCachedJson, prefetchJson, seedCachedJson } from "@/lib/clientCache";
import { saveReadingState, useReadingState } from "@/lib/reading";
import type { EventCard, EventDetail } from "@/lib/types";
import { EventReaderPane } from "@/components/EventReaderPane";
import { buildEventsPath, DEFAULT_FEED, FEED_PAGE_SIZE, feedFromSearch, feedToSearch, type FeedTab } from "@/lib/eventsFeed";

type ViewTab = FeedTab;

const PAGE_SIZE = FEED_PAGE_SIZE;
const sections = [
  ["featured", "精选"],
  ["all", "全部"],
  ["official", "官方与代码"],
  ["bookmarked", "收藏"],
] as const;
const ordering = [
  ["heat", "热度", Flame], ["recent", "最新", Clock3], ["importance", "重要", Gauge],
] as const;

export function RadarClient({
  initialEvents,
  initialDetail = null,
  initialTime,
}: {
  initialEvents: EventCard[] | null;
  initialDetail?: EventDetail | null;
  initialTime: number;
}) {
  const [displayTime, setDisplayTime] = useState(initialTime);
  useEffect(() => {
    const timer = window.setInterval(() => setDisplayTime(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);
  const feedRequest = useRef<AbortController | null>(null);
  const appliedQuery = useRef("");
  const [feed, setEvents] = useState<EventCard[]>(initialEvents?.slice(0, PAGE_SIZE) ?? []);
  const [selectedId, setSelectedId] = useState<string | null>(initialEvents?.[0]?.id ?? null);
  const [selectedDetail, setSelectedDetail] = useState<EventDetail | null>(
    initialDetail && initialDetail.id === initialEvents?.[0]?.id ? initialDetail : null
  );
  const [loadingDetail, setLoadingDetail] = useState(
    Boolean(initialEvents?.[0]?.id && (!initialDetail || initialDetail.id !== initialEvents[0].id))
  );
  const [detailError, setDetailError] = useState(false);
  const [feedError, setFeedError] = useState(initialEvents === null);
  const [compact, setCompact] = useState(false);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [composing, setComposing] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  const [viewTab, setViewTab] = useState<ViewTab>("all");
  const [query, setQuery] = useState("");
  const [entity, setEntity] = useState("");
  const [firstPartyOnly, setFirstPartyOnly] = useState(false);
  const [hours, setHours] = useState<number | null>(48);
  const [sort, setSort] = useState<"heat" | "recent" | "importance">("heat");
  const [category, setCategory] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [focusMode, setFocusMode] = useState(false);
  const [grouped, setGrouped] = useState(false);
  const [catCounts, setCatCounts] = useState<Record<string, number>>({});
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState((initialEvents?.length ?? 0) > PAGE_SIZE);
  const [restoration, setRestoration] = useState<"idle" | "loading" | "ready">("idle");
  const restoring = restoration === "loading";
  const searchRef = useRef<HTMLInputElement>(null);
  const restoreScroll = useRef<{ y: number; id: string } | null>(null);
  const [loadingEvents, setLoadingEvents] = useState(false);
  const [fetchingNow, setFetchingNow] = useState(false);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);
  const [pendingNew, setPendingNew] = useState(0);
  const [liveConnected, setLiveConnected] = useState(false);
  const [autoRead, setAutoRead] = useState(true);
  // Public site: raw item counter at the last load, and the latest one seen.
  const liveBaseline = useRef<number | null>(null);
  const liveLatest = useRef<number | null>(null);
  const reading = useReadingState();
  const localBookmarks = PUBLIC_SITE && viewTab === "bookmarked";
  const baseEvents = useMemo(() => {
    if (!PUBLIC_SITE) return viewTab === "bookmarked" ? feed.filter(item => item.bookmarked) : feed;
    let list = feed;
    if (localBookmarks) {
      const current = new Map(feed.map((item) => [item.id, item]));
      const since = hours === null ? 0 : Date.now() - hours * 3600000;
      const search = query.trim().toLowerCase();
      list = [];
      for (const { card } of reading.values()) {
        if (!card) continue;
        const item = current.get(card.id) ?? card;
        if (Date.parse(item.last_activity_at) < since || (entity && !item.entities_json.some(name => name.toLowerCase().includes(entity.toLowerCase())))) continue;
        if (category && item.category !== category) continue;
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
  }, [feed, reading, viewTab, localBookmarks, hours, query, entity, category, sort, firstPartyOnly]);
  const categoryOrder = useMemo(() => Object.keys(CATEGORY_LABELS), []);
  const unreadCount = useMemo(() => baseEvents.filter((item) => !item.is_read).length, [baseEvents]);
  const visibleBase = useMemo(
    () => (unreadOnly ? baseEvents.filter((item) => !item.is_read || item.id === selectedId) : baseEvents),
    [baseEvents, unreadOnly, selectedId]
  );
  const events = useMemo(() => {
    if (!grouped || viewTab === "featured") return visibleBase;
    const rank = (c: string) => { const i = categoryOrder.indexOf(c); return i < 0 ? 999 : i; };
    return [...visibleBase].sort((a, b) => rank(a.category) - rank(b.category));
  }, [visibleBase, grouped, viewTab, categoryOrder]);
  useEffect(() => {
    if (category || entity || query) return;
    const counts: Record<string, number> = {};
    for (const item of feed) counts[item.category] = (counts[item.category] || 0) + 1;
    setCatCounts(counts);
  }, [feed, category, entity, query]);
  function groupHeader(ev: EventCard, index: number) {
    if (!grouped || viewTab === "featured") return null;
    if (index > 0 && events[index - 1].category === ev.category) return null;
    const total = events.filter(item => item.category === ev.category).length;
    return (
      <div className="z-10 flex items-center justify-between bg-subtle/95 lg:sticky lg:top-0 px-4 py-1.5 text-xs font-semibold text-ink-2 backdrop-blur sm:px-5">
        <span>{CATEGORY_LABELS[ev.category] || "其他"}</span>
        <span className="tabular-nums text-ink-3">{total} 条</span>
      </div>
    );
  }

  const detailCacheRef = useRef(
    new Map<string, EventDetail>(initialDetail ? [[initialDetail.id, initialDetail]] : [])
  );
  const detailRequest = useRef<AbortController | null>(null);
  const readerScrollRef = useRef<HTMLDivElement>(null);
  const selectedRef = useRef(selectedId);

  function prefetchEventDetail(eventId: string) {
    if (!eventId || detailCacheRef.current.has(eventId)) return;
    if (typeof window !== "undefined" && !window.matchMedia("(min-width: 1024px)").matches) return;
    prefetchJson(`/api/events/${encodeURIComponent(eventId)}?lite=true`, 30_000);
  }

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
    const path = `/api/events/${encodeURIComponent(eventId)}?lite=true`;
    const cached = detailCacheRef.current.get(eventId) ?? getCachedJson<EventDetail>(path, 45_000);
    if (cached) {
      detailCacheRef.current.set(eventId, cached);
      setLoadingDetail(false);
      setSelectedDetail(cached);
      return;
    }
    const controller = new AbortController();
    detailRequest.current = controller;
    setLoadingDetail(true);
    setSelectedDetail(null);
    try {
      const detail = await fetchJsonCached<EventDetail>(path, { freshMs: 30_000, signal: controller.signal });
      if (controller.signal.aborted || selectedRef.current !== eventId) return;
      detailCacheRef.current.set(detail.id, detail);
      setSelectedDetail(detail);
    } catch {
      if (!controller.signal.aborted) setDetailError(true);
    } finally {
      if (detailRequest.current === controller) setLoadingDetail(false);
    }
  }

  useEffect(() => {
    if (initialEvents) {
      seedCachedJson(buildEventsPath(DEFAULT_FEED, false), initialEvents);
    }
    if (initialDetail) {
      seedCachedJson(`/api/events/${encodeURIComponent(initialDetail.id)}?lite=true`, initialDetail);
    }
    try {
      setCompact(localStorage.getItem("aihot.compact") === "1");
      setAutoRead(localStorage.getItem("aihot.autoRead") !== "0");
    } catch { /* optional preference */ }
    const saved = window.history.state?.aihotFeed;
    if (saved) {
      setRestoration("loading");
      setViewTab(saved.tab);
      setQuery(saved.q);
      setSearchOpen(!!saved.q);
      setEntity(saved.entity);
      setCategory(saved.category);
      setFirstPartyOnly(saved.firstPartyOnly);
      setSort(saved.sort);
      setHours(saved.hours);
      selectedRef.current = saved.id;
      setSelectedId(saved.id);
      restoreScroll.current = saved;
      void reloadData(saved).finally(() => setRestoration("ready"));
    } else {
      // Filters from a shared or refreshed link.
      const fromUrl = feedFromSearch(new URLSearchParams(window.location.search));
      if (fromUrl) {
        if (fromUrl.category && !(fromUrl.category in CATEGORY_LABELS)) fromUrl.category = "";
        setRestoration("loading");
        setViewTab(fromUrl.tab);
        setQuery(fromUrl.q);
        setSearchOpen(!!fromUrl.q);
        setEntity(fromUrl.entity);
        setCategory(fromUrl.category);
        setFirstPartyOnly(fromUrl.firstPartyOnly);
        setSort(fromUrl.sort);
        setHours(fromUrl.hours);
        void reloadData(fromUrl).finally(() => setRestoration("ready"));
      }
    }
    const desktop = window.matchMedia("(min-width: 1024px)");
    function loadReader() {
      if (desktop.matches && selectedRef.current) {
        if (detailCacheRef.current.has(selectedRef.current) && selectedDetail?.id === selectedRef.current) return;
        void selectEvent(selectedRef.current);
      }
    }
    loadReader();
    desktop.addEventListener("change", loadReader);
    return () => {
      desktop.removeEventListener("change", loadReader);
      detailRequest.current?.abort();
      feedRequest.current?.abort();
    };
  }, []);

  // Keep the filters in the page URL so refresh and shared links show the same list.
  const urlSynced = useRef(false);
  useEffect(() => {
    if (!urlSynced.current) {
      urlSynced.current = true;
      return;
    }
    if (restoring) return;
    const search = feedToSearch({ tab: viewTab, sort, page: 0, category, hours, q: query, entity, firstPartyOnly });
    const { pathname, hash } = window.location;
    const next = `${pathname}${search ? `?${search}` : ""}${hash}`;
    if (next !== `${pathname}${window.location.search}${hash}`) window.history.replaceState(window.history.state, "", next);
  }, [viewTab, sort, category, hours, query, entity, firstPartyOnly, restoring]);

  // Quietly prefetch the next 2 articles on desktop so clicking or pressing J is 0ms instant
  useEffect(() => {
    if (!selectedId || !events.length) return;
    if (typeof window === "undefined" || !window.matchMedia("(min-width: 1024px)").matches) return;
    const idx = events.findIndex((item) => item.id === selectedId);
    if (idx < 0) return;
    const timer = window.setTimeout(() => {
      const next1 = events[idx + 1]?.id;
      const next2 = events[idx + 2]?.id;
      if (next1) prefetchEventDetail(next1);
      if (next2) prefetchEventDetail(next2);
    }, 600);
    return () => window.clearTimeout(timer);
  }, [selectedId, events]);

  useEffect(() => {
    // The first effect can still see the server-rendered list while the saved filters are loading.
    if (restoration !== "ready" || loadingEvents || !restoreScroll.current) return;
    const { y, id } = restoreScroll.current;
    const frame = requestAnimationFrame(() => {
      restoreScroll.current = null;
      setRestoration("idle");
      const { aihotFeed: _saved, ...state } = window.history.state ?? {};
      window.history.replaceState(state, "");
      window.scrollTo(0, y);
      const row = listRef.current?.querySelector<HTMLElement>(`[data-event-id="${CSS.escape(id)}"]`);
      if (row && (row.getBoundingClientRect().bottom < 104 || row.getBoundingClientRect().top > innerHeight)) {
        row.scrollIntoView({ block: "center" });
      }
    });
    return () => cancelAnimationFrame(frame);
  }, [loadingEvents, restoration, events]);

  useEffect(() => {
    if (viewTab !== "bookmarked" || loadingEvents || restoring || feedError) return;
    if (events.some(item => item.id === selectedId) || (!selectedId && !events.length)) return;
    void selectEvent(events[0]?.id ?? null);
  }, [viewTab, events, selectedId, loadingEvents, restoring, feedError]);

  async function reloadData(overrides?: {
    tab?: ViewTab;
    q?: string;
    entity?: string;
    category?: string;
    page?: number;
    hours?: number | null;
    sort?: "heat" | "recent" | "importance";
    firstPartyOnly?: boolean;
  }, preserveReader = false) {
    const nextTab = overrides?.tab ?? viewTab;
    const nextPage = overrides?.page ?? (preserveReader ? page : 0);
    if (preserveReader && feedRequest.current) return false;
    feedRequest.current?.abort();
    if (!preserveReader) setFeedError(false);
    if (PUBLIC_SITE && nextTab === "bookmarked") {
      feedRequest.current = null;
      setLoadingEvents(false);
      setPage(0);
      setHasMore(false);
      if (!restoreScroll.current && !preserveReader) void selectEvent(null);
      listRef.current?.scrollTo({ top: 0 });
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
      const nextCategory = overrides?.category ?? category;
      const url = buildEventsPath({
        tab: nextTab, sort: nextSort, page: nextPage, category: nextCategory, hours: nextHours ?? null,
        q: nextQ, entity: nextEnt, firstPartyOnly: nextFirstParty,
      }, !PUBLIC_SITE && nextTab === "bookmarked");
      const result = await fetchJsonCached<EventCard[]>(url, {
        freshMs: 18_000,
        force: preserveReader,
        signal: controller.signal,
      });
      if (!Array.isArray(result)) throw new Error();
      const list = result.slice(0, PAGE_SIZE);
      if (controller.signal.aborted) return false;
      const active = selectedRef.current;
      if (nextTab !== "featured" && preserveReader && active && !list.some((item) => item.id === active)) {
        const current = feed.find((item) => item.id === active);
        if (current) list.push(current);
      }
      setPage(nextPage);
      setHasMore(result.length > PAGE_SIZE);
      setEvents(list);
      setFeedError(false);
      if (!preserveReader) {
        listRef.current?.scrollTo({ top: 0 });
        if (overrides?.page !== undefined && !restoreScroll.current && window.innerWidth < 1024) window.scrollTo(0, 0);
      }
      if ((!preserveReader && !restoreScroll.current && active !== list[0]?.id) || !active || !list.some((item) => item.id === active)) {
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
    const item = events.find(e => e.id === eventId);
    if (!item) return;
    try {
      const response = await apiFetch(`/api/events/${eventId}/state`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      if (!response.ok) throw new Error();
    } catch {
      setStatusBanner("未能保存阅读状态，请稍后重试。");
      return;
    }
    setEvents(prev => prev.map(e => e.id === eventId ? { ...e, ...patch } : e));
    const cached = detailCacheRef.current.get(eventId);
    if (cached) {
      const updated = { ...cached, ...patch };
      detailCacheRef.current.set(eventId, updated);
      if (selectedRef.current === eventId) setSelectedDetail(updated);
    }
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
      clearClientCache("/api/events");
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
    if (PUBLIC_SITE) {
      setFetchingNow(true);
      setStatusBanner(null);
      const ok = await reloadData(undefined, true);
      setFetchingNow(false);
      if (!ok && !feedRequest.current) setStatusBanner("刷新失败，已保留原列表。");
      if (ok) {
        setLiveConnected(true);
        setPendingNew(0);
        liveBaseline.current = liveLatest.current;
      }
      return;
    }
    setPendingNew(0);
    detailCacheRef.current.clear();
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
      let checking = false;
      const controller = new AbortController();
      setLiveConnected(true);
      async function checkUpdates() {
        if (document.hidden || checking || feedRequest.current) return;
        checking = true;
        try {
          const res = await apiFetch("/api/stream/status", { cache: "default", signal: controller.signal });
          if (!res.ok) throw new Error();
          const statusPayload = await res.json();
          const counter = Number.isFinite(statusPayload?.recent_news_items)
            ? statusPayload.recent_news_items
            : statusPayload?.raw_items;
          if (controller.signal.aborted) return;
          if (!Number.isFinite(counter)) throw new Error();
          // Announce new fresh news items instead of reordering the list under the reader.
          liveLatest.current = counter;
          if (liveBaseline.current === null) liveBaseline.current = counter;
          else if (counter > liveBaseline.current) setPendingNew(counter - liveBaseline.current);
          else if (counter < liveBaseline.current) liveBaseline.current = counter;
          setLiveConnected(true);
        } catch {
          if (!controller.signal.aborted) setLiveConnected(false);
        } finally {
          checking = false;
        }
      }
      // Defer initial check so hydration and initial page interactions never contend with status polling
      const initTimer = window.setTimeout(checkUpdates, 20_000);
      const timer = window.setInterval(checkUpdates, 35_000);
      document.addEventListener("visibilitychange", checkUpdates);
      return () => {
        window.clearTimeout(initTimer);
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
      if (k === "escape" && shortcutsOpen) {
        setShortcutsOpen(false);
      } else if (k === "escape" && focusMode) {
        setFocusMode(false);
      } else if (e.key === "?") {
        e.preventDefault();
        setShortcutsOpen((v) => !v);
      } else if (k === "/") {
        e.preventDefault();
        setSearchOpen(true);
        requestAnimationFrame(() => searchRef.current?.focus());
      } else if (k === "f") {
        e.preventDefault();
        setFocusMode((v) => !v);
      } else if (k === "j" || k === "k") {
        if (events.length === 0) return;
        e.preventDefault();
        const curIdx = events.findIndex((item) => item.id === selectedId);
        const nextIdx =
          k === "j"
            ? Math.min(events.length - 1, curIdx < 0 ? 0 : curIdx + 1)
            : Math.max(0, curIdx <= 0 ? 0 : curIdx - 1);
        void selectEvent(events[nextIdx].id);
        listRef.current?.querySelectorAll("article")[nextIdx]?.scrollIntoView({ block: "nearest" });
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

  // Desktop reader: mark an article read after it has been open for 3 seconds.
  const latestToggle = useRef(handleQuickToggle);
  const eventsRef = useRef(events);
  useEffect(() => {
    latestToggle.current = handleQuickToggle;
    eventsRef.current = events;
  });
  const openDetailId = selectedDetail?.id;
  useEffect(() => {
    if (!autoRead || !openDetailId || openDetailId !== selectedId) return;
    const timer = window.setTimeout(() => {
      const card = eventsRef.current.find((item) => item.id === openDetailId);
      if (card && !card.is_read) void latestToggle.current(openDetailId, { is_read: true });
    }, 3000);
    return () => window.clearTimeout(timer);
  }, [autoRead, openDetailId, selectedId]);

  const router = usePageNavigation();
  function openArticle(id: string) {
    if (window.matchMedia("(max-width: 1023px)").matches) {
      window.history.replaceState({
        ...window.history.state,
        aihotFeed: { tab: viewTab, q: query, entity, category, hours, sort, firstPartyOnly, page, y: window.scrollY, id },
      }, "");
      router.push(`/events/${encodeURIComponent(id)}?from=feed`);
      return;
    }
    void selectEvent(id);
  }
  function changeSort(next: typeof sort) {
    if (next === sort && !feedError) return;
    setSort(next);
    void reloadData({ sort: next });
  }
  function switchTab(tab: ViewTab) {
    if (viewTab === tab && !feedError) return;
    setViewTab(tab);
    if (tab === "bookmarked" || viewTab === "bookmarked") {
      const nextHours = tab === "bookmarked" ? null : 48;
      setHours(nextHours);
      setQuery("");
      setEntity("");
      setCategory("");
      setFirstPartyOnly(false);
      void reloadData({ tab, hours: nextHours, q: "", entity: "", category: "", firstPartyOnly: false });
    } else {
      void reloadData({ tab });
    }
  }
  const refreshing = fetchingNow || loadingEvents;
  const position = events.findIndex(event => event.id === selectedId);
  const preview = events[position];
  const activeFilterCount = Number(Boolean(category)) + Number(Boolean(firstPartyOnly)) + Number(Boolean(entity)) + Number(Boolean(unreadOnly)) + Number(Boolean(grouped));
  const hasFilters = activeFilterCount > 0;
  const filtered = !!(query || hasFilters || hours !== (viewTab === "bookmarked" ? null : 48));
  const dateLabel = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", month: "long", day: "numeric", weekday: "short",
  }).format(displayTime);
  function stepBy(delta: number) {
    const index = position + delta;
    if (!events[index]) return;
    void selectEvent(events[index].id);
    listRef.current?.querySelectorAll("article")[index]?.scrollIntoView({ block: "nearest" });
  }
  function clearFilters() {
    const nextHours = viewTab === "bookmarked" ? null : 48;
    setQuery("");
    setEntity("");
    setCategory("");
    setUnreadOnly(false);
    setGrouped(false);
    setFiltersOpen(false);
    setFirstPartyOnly(false);
    setHours(nextHours);
    void reloadData({ q: "", entity: "", category: "", firstPartyOnly: false, hours: nextHours });
  }

  return (
    <div className={`-my-3 grid min-w-0 grid-cols-1 sm:my-0 lg:h-[calc(100dvh-120px)] lg:min-h-[520px] lg:gap-4 xl:gap-5 ${focusMode ? "lg:mx-auto lg:max-w-[1020px]" : "lg:grid-cols-[minmax(380px,37%)_minmax(0,1fr)]"}`}>
      <section aria-label="情报浏览" className={`page-panel mobile-sheet flex min-h-0 min-w-0 flex-col max-sm:border-t-0 ${focusMode ? "lg:hidden" : ""}`}>
        <div className="flex shrink-0 items-center justify-between gap-1 px-4 pt-2 sm:px-5 sm:pt-3.5">
          <div className="flex min-w-0 items-center gap-2.5">
            <h1 className="section-title whitespace-nowrap">今日情报</h1>
            <span className="flex items-center gap-1.5 text-xs text-ink-3 max-[360px]:hidden">
              <span role="status" aria-label={liveConnected ? "自动更新已连接" : "等待更新连接"} title={liveConnected ? "自动更新已连接" : "等待更新连接"}
                className={`h-1.5 w-1.5 rounded-full ${liveConnected ? "bg-emerald-500" : "bg-ink-3"}`} />
              <span suppressHydrationWarning>{dateLabel}</span>
            </span>
          </div>
          <div className="-mr-1.5 flex items-center gap-0.5">
            <button type="button" aria-expanded={searchOpen} aria-label="搜索当前列表" title="搜索当前列表"
              onClick={() => {
                if (searchOpen && !query) setSearchOpen(false);
                else {
                  setSearchOpen(true);
                  requestAnimationFrame(() => searchRef.current?.focus());
                }
              }} className="tool-button aria-expanded:bg-accent-soft aria-expanded:text-accent-fg">
              <Search size={17} />
            </button>
            <button type="button" className="tool-button aria-pressed:bg-accent-soft aria-pressed:text-accent-fg" aria-pressed={compact} aria-label="紧凑列表"
              title={compact ? "显示摘要" : "紧凑列表"} onClick={() => {
                try { localStorage.setItem("aihot.compact", compact ? "0" : "1"); } catch { /* keep in memory */ }
                setCompact(!compact);
              }}>
              {compact ? <Rows2 size={17} /> : <AlignJustify size={17} />}
            </button>
            {!localBookmarks && (
              <button type="button" title={PUBLIC_SITE ? "刷新列表" : "同步信源"} aria-label={PUBLIC_SITE ? "刷新列表" : "同步信源"}
                disabled={refreshing} onClick={PUBLIC_SITE ? loadPendingUpdates : handleFetchAll} className="tool-button disabled:opacity-50">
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
        <div className="shrink-0 border-b border-line">
          <nav aria-label="情报频道" className="flex min-w-0 items-center gap-5 border-b border-line px-4 sm:px-5">
            {sections.map(([key, label]) => (
              <button type="button" key={key} onClick={() => switchTab(key)} aria-pressed={viewTab === key}
                className="-mb-px inline-flex h-10 shrink-0 items-center gap-1 border-b-2 border-transparent px-0.5 text-[13.5px] font-medium text-ink-2 transition-colors hover:text-accent-fg aria-pressed:border-accent aria-pressed:font-bold aria-pressed:text-accent-fg">
                {key === "bookmarked" && <Bookmark size={13} className="max-[359px]:hidden" />}{label}
              </button>
            ))}
          </nav>
          <div className="flex flex-wrap items-center justify-between gap-1.5 bg-surface px-3 py-2 sm:px-4">
            {viewTab === "featured" ? <span className="pl-1.5 text-xs font-medium text-ink-2">编辑精选 · 兼顾不同来源与分类 · {events.length} 条</span> : (
              <div role="tablist" aria-label="情报排序" className="flex items-center gap-0.5 rounded-[10px] bg-subtle p-[3px] ring-1 ring-inset ring-line/80">
                {ordering.map(([key, label, Icon], index) => (
                  <button key={key} type="button" id={`sort-${key}`} role="tab" aria-selected={sort === key}
                    aria-controls="event-list" tabIndex={sort === key ? 0 : -1}
                    onClick={() => changeSort(key)}
                    onKeyDown={e => {
                      const count = ordering.length;
                      const next = e.key === "ArrowLeft" ? (index + count - 1) % count : e.key === "ArrowRight" ? (index + 1) % count
                        : e.key === "Home" ? 0 : e.key === "End" ? count - 1 : -1;
                      if (next < 0) return;
                      e.preventDefault();
                      const key = ordering[next][0];
                      document.getElementById(`sort-${key}`)?.focus();
                      changeSort(key);
                    }}
                    className="inline-flex min-h-7 items-center gap-1 rounded-[7px] px-2 text-xs font-medium text-ink-2 transition-colors hover:text-accent-fg aria-selected:bg-surface aria-selected:font-bold aria-selected:text-accent-fg aria-selected:shadow-sm min-[440px]:px-2.5">
                    <Icon size={13} className="max-[380px]:hidden" />{label}
                  </button>
                ))}
              </div>
            )}
            <div className="flex shrink-0 items-center gap-1">
              <label className="relative text-xs font-medium text-ink-2">
                <select value={hours === null ? "all" : String(hours)} aria-label="时间范围"
                  className="h-8 appearance-none rounded-md bg-transparent pl-1.5 pr-5 hover:bg-subtle" onChange={e => {
                    const val = e.target.value === "all" ? null : Number(e.target.value);
                    setHours(val);
                    void reloadData({ hours: val });
                  }}>
                  <option value="24">24 小时</option>
                  <option value="48">48 小时</option>
                  <option value="168">近 7 天</option>
                  <option value="all">{viewTab === "featured" ? "近 30 天" : "不限时间"}</option>
                </select>
                <ChevronDown size={13} className="pointer-events-none absolute right-1 top-1/2 -translate-y-1/2" />
              </label>
              <button type="button" aria-expanded={filtersOpen} title="分类与阅读筛选" aria-label="分类与阅读筛选" onClick={() => setFiltersOpen(!filtersOpen)}
                className={`inline-flex h-8 items-center gap-1 rounded-md px-2 text-xs font-medium hover:bg-subtle aria-expanded:text-accent-fg ${hasFilters ? "bg-accent-soft text-accent-fg" : "text-ink-2"}`}>
                <SlidersHorizontal size={14} />
                <span>筛选</span>
                {activeFilterCount > 0 && (
                  <span className="rounded-full bg-accent px-1.5 py-0.2 font-mono-num text-[10px] font-bold text-white">
                    {activeFilterCount}
                  </span>
                )}
              </button>
            </div>
          </div>
          {searchOpen && (
            <form className="relative mx-4 mb-2.5 sm:mx-5" onSubmit={e => { e.preventDefault(); void reloadData(); }}>
              <Search size={16} className="pointer-events-none absolute left-3 top-3 text-ink-3" />
              <input type="text" ref={searchRef} maxLength={160} value={query} onChange={e => setQuery(e.target.value)}
                onCompositionStart={() => setComposing(true)} onCompositionEnd={() => setComposing(false)}
                onKeyDown={e => {
                  if (e.key !== "Escape" || e.nativeEvent.isComposing) return;
                  setSearchOpen(false);
                  if (query) { setQuery(""); void reloadData({q: ""}); }
                }}
                aria-label="筛选情报" placeholder="搜索标题、摘要、模型或公司"
                className="h-9 w-full rounded-lg border border-line bg-subtle pl-9 pr-10 text-sm text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none" />
              <button type="button" aria-label={query ? "清空搜索" : "关闭搜索"} className="tool-button absolute right-0.5 top-0" onClick={() => {
                if (!query) setSearchOpen(false);
                else { setQuery(""); void reloadData({ q: "" }); searchRef.current?.focus(); }
              }}><X size={15} /></button>
            </form>
          )}
          {filtersOpen && (
            <div className="space-y-2.5 border-t border-line bg-subtle/45 px-4 py-3 sm:px-5">
              <div className="flex flex-wrap gap-1.5">
                <button type="button" aria-pressed={category === ""} onClick={() => { setCategory(""); void reloadData({ category: "" }); }}
                  className="inline-flex h-7 items-center gap-1 rounded-full border border-line bg-surface px-2.5 text-xs font-medium text-ink-2 aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-white">
                  全部分类
                </button>
                {Object.entries(CATEGORY_LABELS)
                  .filter(([value]) => (catCounts[value] || 0) > 0 || value === category)
                  .sort((a, b) => (catCounts[b[0]] || 0) - (catCounts[a[0]] || 0))
                  .map(([value, label]) => (
                    <button type="button" key={value} aria-pressed={category === value}
                      onClick={() => { const next = category === value ? "" : value; setCategory(next); void reloadData({ category: next }); }}
                      className="inline-flex h-7 items-center gap-1 rounded-full border border-line bg-surface px-2.5 text-xs font-medium text-ink-2 hover:text-accent-fg aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-white">
                      {label}{catCounts[value] ? <span className="tabular-nums opacity-75">{catCounts[value]}</span> : null}
                    </button>
                  ))}
              </div>
              <div className="flex flex-wrap items-center gap-2 pt-0.5 text-xs">
                <button type="button" aria-pressed={unreadOnly} onClick={() => setUnreadOnly((v) => !v)}
                  className="inline-flex h-7 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink-2 aria-pressed:border-accent/40 aria-pressed:bg-accent-soft aria-pressed:text-accent-fg">
                  <EyeOff size={12} />仅看未读{unreadCount < baseEvents.length ? ` (${unreadCount})` : ""}
                </button>
                {viewTab !== "featured" && (
                  <button type="button" aria-pressed={grouped} onClick={() => setGrouped(!grouped)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink-2 aria-pressed:border-accent/40 aria-pressed:bg-accent-soft aria-pressed:text-accent-fg">
                    <Layers3 size={12} />按分类分组
                  </button>
                )}
                {viewTab !== "official" && (
                  <button type="button" aria-pressed={firstPartyOnly} onClick={() => {
                    setFirstPartyOnly(!firstPartyOnly);
                    void reloadData({ firstPartyOnly: !firstPartyOnly });
                  }} className="inline-flex h-7 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink-2 aria-pressed:border-accent/40 aria-pressed:bg-accent-soft aria-pressed:text-accent-fg">
                    <BadgeCheck size={12} />仅官方确认
                  </button>
                )}
                <button type="button" aria-pressed={autoRead} title="在右侧阅读区打开 3 秒后自动标为已读" onClick={() => {
                  const next = !autoRead;
                  setAutoRead(next);
                  try { localStorage.setItem("aihot.autoRead", next ? "1" : "0"); } catch { /* keep in memory */ }
                }} className="inline-flex h-7 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink-2 aria-pressed:border-accent/40 aria-pressed:bg-accent-soft aria-pressed:text-accent-fg">
                  <Check size={12} />阅读后自动标为已读
                </button>
                {hasFilters && (
                  <button type="button" className="ml-auto font-medium text-accent-fg hover:underline" onClick={clearFilters}>
                    重置全部
                  </button>
                )}
              </div>
            </div>
          )}
          {hasFilters && !filtersOpen && (
            <div className="flex flex-wrap items-center gap-1.5 border-t border-line/60 px-4 py-1.5 text-xs sm:px-5">
              {entity && (
                <button type="button" aria-label={`取消主题筛选 ${entity}`} onClick={() => applyEntity(entity)}
                  className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-fg">
                  #{entity}<X size={12} />
                </button>
              )}
              {category && (
                <button type="button" onClick={() => { setCategory(""); void reloadData({ category: "" }); }}
                  className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-fg">
                  {CATEGORY_LABELS[category]}<X size={12} />
                </button>
              )}
              {firstPartyOnly && (
                <button type="button" onClick={() => { setFirstPartyOnly(false); void reloadData({ firstPartyOnly: false }); }}
                  className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-fg">
                  仅官方<X size={12} />
                </button>
              )}
              {unreadOnly && (
                <button type="button" onClick={() => setUnreadOnly(false)}
                  className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-fg">
                  仅未读<X size={12} />
                </button>
              )}
              {grouped && (
                <button type="button" onClick={() => setGrouped(false)}
                  className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-fg">
                  已分组<X size={12} />
                </button>
              )}
              <button type="button" onClick={clearFilters} className="ml-auto text-ink-3 hover:text-accent-fg">清空</button>
            </div>
          )}
        </div>
          <div ref={listRef} id="event-list" aria-label="情报列表" role={viewTab !== "featured" ? "tabpanel" : "region"} tabIndex={0}
            aria-labelledby={viewTab !== "featured" ? `sort-${sort}` : undefined} aria-busy={loadingEvents || restoring}
            className="min-h-0 flex-1 divide-y divide-line lg:overflow-y-auto lg:overscroll-contain">
            {loadingEvents || restoring ? (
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
                <p role="status">{feedError ? "情报加载失败" : viewTab === "bookmarked" && !filtered ? "还没有收藏的情报" : !filtered && viewTab === "all" ? "最近 48 小时暂无情报" : "没有符合条件的情报"}</p>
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
              const ranked = (viewTab === "featured" || sort === "heat") && viewTab !== "bookmarked" && !grouped;
              const rank = index + 1 + page * PAGE_SIZE;
              return (
                <Fragment key={ev.id}>{groupHeader(ev, index)}<article data-event-id={ev.id}
                  onMouseEnter={() => prefetchEventDetail(ev.id)}
                  onFocus={() => prefetchEventDetail(ev.id)}
                  className={`group relative px-4 transition-colors sm:px-5 ${compact ? "py-2.5" : "pb-1.5 pt-3.5"} ${selected ? "lg:bg-accent-soft" : "hover:bg-surface-hover"}`}>
                  {selected && <span className="absolute inset-y-0 left-0 hidden w-[3px] bg-accent lg:block" />}
                  <div className={`flex items-center gap-2 text-xs text-ink-3 ${compact ? "pr-[70px]" : ""}`}>
                    {ranked && <span className={`brand-type text-[14px] tabular-nums ${rank < 4 ? "text-orange-700 dark:text-orange-300" : "text-ink-3"}`}>{String(rank).padStart(2, "0")}</span>}
                    <span className="inline-flex min-w-0 items-center gap-1.5" title={`可信度：${cred.label}`}>
                      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${cred.dotClass}`} />
                      <span className="sr-only">可信度：{cred.label}，来源：</span>
                      <span className="truncate">{ev.source_names?.[0] || "AI HOT"}</span>
                    </span>
                    {ev.credibility_status === "official_confirmed" && <BadgeCheck aria-label="官方确认" size={14} className="shrink-0 text-emerald-700 dark:text-emerald-300" />}
                    <time className="ml-auto shrink-0 tabular-nums" dateTime={ev.last_activity_at}>{formatRelativeTime(ev.last_activity_at, displayTime)}</time>
                  </div>
                  <h2 className={`mt-1.5 font-semibold leading-[1.5] ${compact ? "text-[15px]" : "text-[16px]"} ${selected ? "text-ink lg:text-accent-fg" : ev.is_read ? "text-ink-3" : "text-ink group-hover:text-accent-fg"}`}>
                    <button type="button" aria-current={selected ? "true" : undefined} onClick={() => openArticle(ev.id)}
                      className="block w-full text-left after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-accent">
                      <span className="line-clamp-2 [overflow-wrap:anywhere]">{title}</span>
                    </button>
                  </h2>
                  {!compact && lead && !lead.startsWith(title) && !lead.startsWith(ev.title) && !title.includes(lead) && (
                    <p className="mt-1 line-clamp-2 text-[13px] leading-5 text-ink-2">{lead}</p>
                  )}
                  {!compact && viewTab === "featured" && ev.selection_reason && (
                    <p className="mt-1 line-clamp-1 text-xs leading-5 text-accent-fg">{ev.selection_reason}</p>
                  )}
                  <div className={compact ? "absolute right-2 top-1 sm:right-3" : "mt-1 flex items-center justify-between gap-1"}>
                    {!compact && (
                      <div className="flex min-w-0 items-center gap-2.5 text-xs text-ink-3">
                        <span className="inline-flex shrink-0 items-center gap-1 font-medium tabular-nums text-orange-700 dark:text-orange-300" title="热度">
                          <Flame size={13} /><span className="sr-only">热度</span>{Math.round(ev.heat_score)}
                        </span>
                        {ev.source_count > 0 && <span className="inline-flex shrink-0 items-center gap-1">
                          <Layers3 size={13} />{ev.source_count} 个来源
                        </span>}
                        <span className="truncate">{ev.has_repo_intel ? "开源项目" : CATEGORY_LABELS[ev.category] || cred.label}</span>
                        {!!ev.discussion_count && <span className="shrink-0 max-[419px]:hidden">{ev.discussion_count} 条讨论</span>}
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
                </article></Fragment>
              );
            })}
            {!loadingEvents && !feedError && !localBookmarks && (hasMore || page > 0) && (
              <div className="flex items-center justify-center gap-5 px-4 py-4 text-[13px]">
                <button type="button" disabled={page === 0} className="inline-flex h-9 items-center gap-1 text-accent-fg disabled:text-ink-3 disabled:opacity-60" onClick={() => void reloadData({ page: page - 1 })}>
                  <ArrowLeft size={15} />上一页
                </button>
                <span className="text-ink-2">第 {page + 1} 页</span>
                <button type="button" disabled={!hasMore} className="inline-flex h-9 items-center gap-1 text-accent-fg disabled:text-ink-3 disabled:opacity-60" onClick={() => void reloadData({ page: page + 1 })}>
                  下一页<ArrowRight size={15} />
                </button>
              </div>
            )}
          </div>
        </section>

        <section aria-label="情报阅读" className="page-panel hidden min-h-0 overflow-hidden lg:flex lg:flex-col">
          <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line px-5 py-2 text-[13px] xl:px-7">
            <div className="flex items-center gap-1.5">
              <button type="button" className="tool-button h-8 w-8 disabled:opacity-35" aria-label="上一篇" title="上一篇 (K)" aria-keyshortcuts="k"
                disabled={position <= 0 || loadingEvents} onClick={() => stepBy(-1)}><ChevronUp size={18} /></button>
              <button type="button" className="tool-button h-8 w-8 disabled:opacity-35" aria-label="下一篇" title="下一篇 (J)" aria-keyshortcuts="j"
                disabled={position + 1 >= events.length || loadingEvents} onClick={() => stepBy(1)}><ChevronDown size={18} /></button>
              <span className="ml-1 text-ink-3"><span className="font-semibold tabular-nums text-ink">{position >= 0 ? position + 1 : "—"}</span> / {events.length}</span>
              <span className="ml-3 hidden items-center gap-1 border-l border-line pl-4 text-xs text-ink-3 xl:inline-flex">
                <kbd className="kbd-key">J</kbd><kbd className="kbd-key">K</kbd> 切换
                <kbd className="kbd-key ml-2">S</kbd> 收藏
                <kbd className="kbd-key ml-2">F</kbd> 专注
              </span>
            </div>
            <div className="flex items-center gap-1">
              <button type="button" aria-expanded={shortcutsOpen} aria-label="快捷键指南" title="快捷键指南 (?)"
                onClick={() => setShortcutsOpen((v) => !v)}
                className={`tool-button h-8 w-8 ${shortcutsOpen ? "bg-accent-soft text-accent-fg" : ""}`}>
                <Keyboard size={15} />
              </button>
              <button type="button" aria-pressed={focusMode} className="inline-flex h-8 items-center gap-2 rounded-lg px-2.5 font-medium text-ink-2 hover:bg-subtle hover:text-accent-fg"
                onClick={() => setFocusMode(!focusMode)}>
                {focusMode ? <><Minimize2 size={15} />退出专注</> : <><Maximize2 size={15} />专注阅读</>}
              </button>
            </div>
          </div>
          {shortcutsOpen && (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-b border-line bg-subtle/80 px-5 py-2 text-xs text-ink-2 xl:px-7">
              <span><kbd className="kbd-key">J</kbd> / <kbd className="kbd-key">K</kbd> 下一篇 / 上一篇</span>
              <span><kbd className="kbd-key">S</kbd> 收藏</span>
              <span><kbd className="kbd-key">M</kbd> 标为已读</span>
              <span><kbd className="kbd-key">O</kbd> 打开原文</span>
              <span><kbd className="kbd-key">F</kbd> 专注模式</span>
              <span><kbd className="kbd-key">/</kbd> 列表搜索</span>
              <span><kbd className="kbd-key">Ctrl K</kbd> 全站搜索</span>
              <button type="button" onClick={() => setShortcutsOpen(false)} className="ml-auto text-ink-3 hover:text-ink">关闭</button>
            </div>
          )}
          <div ref={readerScrollRef} className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-7 pb-10 pt-5 xl:px-10 xl:pt-6">
            <div className="mx-auto h-full max-w-[810px]">
          {feedError || (!events.length && !selectedId) ? (
            <div className="grid h-full place-items-center text-sm text-ink-3">
              {feedError ? "暂时无法读取情报" : "暂无可阅读的情报"}
            </div>
          ) : loadingDetail || detailError ? (
            <div className="pt-2">
              <div className="text-sm text-ink-3">{preview?.source_names?.[0]}</div>
              <h2 className="mt-5 text-2xl font-bold leading-snug text-ink">{preview?.title_zh || preview?.title}</h2>
              {(preview?.summary_zh || preview?.summary) && (
                <p className="mt-4 break-words text-[15px] leading-7 text-ink-2">{preview?.summary_zh || preview?.summary}</p>
              )}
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
            </div>
          </div>
        </section>
    </div>
  );
}
