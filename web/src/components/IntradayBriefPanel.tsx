"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import {
  ArrowUpRight,
  Check,
  CheckCheck,
  Clock,
  Copy,
  Flame,
  History,
  Layers,
  LoaderCircle,
  PenLine,
  RefreshCw,
  Sparkles,
  Users,
  Wand2,
} from "lucide-react";
import {
  QuickRemixDrawer,
  intradayItemToRemixPost,
} from "@/components/QuickRemixDrawer";
import { ADMIN_BASE, CREDIBILITY_META, formatRelativeTime } from "@/lib/api";
import { fetchJsonCached, seedCachedJson } from "@/lib/clientCache";
import { saveStudioBriefSnapshot, type StudioBriefGeneratedDraft } from "@/lib/eventDraftBundle";
import type { ExpressPostItem, IntradayBriefItem, IntradayBriefResponse } from "@/lib/types";
import { intradayMaterial, intradayStory } from "@/app/digest/issue";

const SEEN_BRIEF_KEY = "aihot.brief.seen.v1";
const PROFILE_STORAGE_KEY = "aihot.profile.v1";
const BRIEF_PROFILES = [
  { id: "news", label: "新闻速览版" },
  { id: "creator", label: "创作者选题版" },
  { id: "research", label: "研究工程版" },
] as const;
type BriefProfileId = (typeof BRIEF_PROFILES)[number]["id"];

export function IntradayBriefPanel({
  initialIntraday,
  initialDate,
}: {
  initialIntraday: IntradayBriefResponse | null;
  initialDate: string;
}) {
  const { push } = usePageNavigation();
  const [data, setData] = useState<IntradayBriefResponse | null>(initialIntraday);
  const [briefDate, setBriefDate] = useState<string>(
    initialDate || initialIntraday?.brief_date || ""
  );
  const [slot, setSlot] = useState<string>(initialIntraday?.active_slot || "live");
  const [profile, setProfile] = useState<BriefProfileId>("news");
  const [onlyNew, setOnlyNew] = useState(false);
  const [activeGroup, setActiveGroup] = useState<string>("all");
  const [loading, setLoading] = useState(false);
  const [copiedSummary, setCopiedSummary] = useState(false);
  const [error, setError] = useState("");
  const roundRequest = useRef<AbortController | null>(null);
  const [seenIds, setSeenIds] = useState<string[]>([]);
  const [hasSeenRecord, setHasSeenRecord] = useState(false);
  const [remixPosts, setRemixPosts] = useState<ExpressPostItem[]>([]);

  const activeDateKey = data?.brief_date || briefDate || "today";

  // Load reader's last-read event IDs for this date from localStorage
  useEffect(() => {
    try {
      const raw = JSON.parse(localStorage.getItem(SEEN_BRIEF_KEY) || "{}");
      const arr = raw?.[activeDateKey];
      if (Array.isArray(arr)) {
        setSeenIds(arr.filter((x): x is string => typeof x === "string"));
        setHasSeenRecord(true);
      } else {
        setSeenIds([]);
        setHasSeenRecord(false);
      }
    } catch {
      setSeenIds([]);
      setHasSeenRecord(false);
    }
  }, [activeDateKey]);

  function markCurrentRead() {
    if (!data?.brief.event_ids?.length) return;
    const nextIds = Array.from(new Set([...seenIds, ...data.brief.event_ids]));
    setSeenIds(nextIds);
    setHasSeenRecord(true);
    setOnlyNew(false);
    try {
      const raw = JSON.parse(localStorage.getItem(SEEN_BRIEF_KEY) || "{}");
      const updated = { ...(raw && typeof raw === "object" ? raw : {}), [activeDateKey]: nextIds };
      localStorage.setItem(SEEN_BRIEF_KEY, JSON.stringify(updated));
    } catch {
      // Ignore storage quota
    }
  }

  async function fetchRound(nextDate: string, nextSlot: string, nextProfile: BriefProfileId = profile, force = false) {
    roundRequest.current?.abort();
    const controller = new AbortController();
    roundRequest.current = controller;
    setError("");
    setLoading(true);
    try {
      const params = new URLSearchParams({ round_slot: nextSlot, profile: nextProfile });
      if (nextDate) params.set("date", nextDate);
      const json = await fetchJsonCached<IntradayBriefResponse>(
        `/api/editions/intraday?${params.toString()}`,
        { freshMs: 30_000, force, signal: controller.signal }
      );
      if (controller.signal.aborted) return;
      setData(json);
      setBriefDate(json.brief_date);
      setSlot(json.active_slot);
      setProfile(nextProfile);
      setActiveGroup("all");
      if (data?.brief_date !== json.brief_date) setOnlyNew(false);
    } catch {
      if (controller.signal.aborted) return;
      setBriefDate(data?.brief_date || nextDate);
      setError(data ? "更新失败，仍显示切换前的日报。请重试。" : "未能加载日报。");
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  async function copyQuickBulletin() {
    if (!brief) return;
    const origin = window.location.origin;
    const lines: string[] = [
      `【AI HOT 每日速览 · ${brief.brief_date}（${brief.round_label}）】`,
      "",
      "一、今日头条",
      ...brief.headlines.map(
        (h, i) => `${i + 1}. ${h.title}${h.summary ? ` — ${h.summary.slice(0, 90)}` : ""}\n   ${origin}/events/${h.event_id}`
      ),
    ];
    if (brief.storylines.length > 0) {
      lines.push("", "二、行业主线");
      for (const sl of brief.storylines.slice(0, 3)) {
        lines.push(`· ${sl.title}（${sl.items.length} 条）：${sl.items.slice(0, 2).map((x) => x.title).join("；")}`);
      }
    }
    lines.push("", `完整日报：${origin}/digest?date=${brief.brief_date}`);
    const payload = lines.join("\n");
    try {
      await navigator.clipboard.writeText(payload);
      setCopiedSummary(true);
      window.setTimeout(() => setCopiedSummary(false), 2000);
    } catch {
      window.prompt("请手动复制速览", payload);
    }
  }

  function handleSelectProfile(nextProfile: BriefProfileId) {
    try {
      localStorage.setItem(PROFILE_STORAGE_KEY, nextProfile);
    } catch {
      // ignore storage errors
    }
    void fetchRound(briefDate, slot, nextProfile);
  }

  useEffect(() => {
    if (initialIntraday) {
      const params = new URLSearchParams({ round_slot: initialIntraday.active_slot, profile: "news" });
      if (initialDate) params.set("date", initialDate);
      seedCachedJson(`/api/editions/intraday?${params.toString()}`, initialIntraday);
    }
    let saved: BriefProfileId = "news";
    try {
      const raw = localStorage.getItem(PROFILE_STORAGE_KEY);
      if (raw === "creator" || raw === "research") saved = raw;
    } catch {
      // ignore
    }
    if (!initialIntraday || saved !== "news") {
      setProfile(saved);
      void fetchRound(briefDate, slot, saved);
    }
    return () => roundRequest.current?.abort();
  }, []);

  const seenSet = useMemo(() => new Set(seenIds), [seenIds]);
  const brief = useMemo(() => {
    if (!data) return;
    return {
      ...data.brief,
      headlines: data.brief.headlines.map(intradayStory),
      storylines: data.brief.storylines.map(s => ({ ...s, items: s.items.map(intradayStory) })),
      quick_scan: data.brief.quick_scan.map(g => ({ ...g, items: g.items.map(intradayStory) })),
    };
  }, [data]);

  function isItemUnreadOrNew(item: IntradayBriefItem): boolean {
    if (hasSeenRecord) return !seenSet.has(item.event_id);
    return item.is_new;
  }

  const unreadCount = useMemo(() => {
    if (!brief) return 0;
    const allItems = [
      ...brief.headlines,
      ...brief.storylines.flatMap((s) => s.items),
      ...brief.quick_scan.flatMap((g) => g.items),
    ];
    return allItems.filter((it) => isItemUnreadOrNew(it)).length;
  }, [brief, hasSeenRecord, seenSet]);

  function sendItemsToStudio(
    items: ReturnType<typeof intradayStory>[],
    title: string,
    skillSlug?: string,
    extras?: {
      reflection?: string;
      instruction?: string;
      generatedDraft?: StudioBriefGeneratedDraft;
    }
  ) {
    if (!items.length || loading) return;
    const effectiveSkill = skillSlug || (profile === "creator" ? "x-single-post" : "wechat-deep-article");
    const material = intradayMaterial(items, title, window.location.origin);
    const creatorNotes = items
      .map((it) => it.profile_view?.studio_seed)
      .filter((s): s is string => Boolean(s))
      .join("\n\n---\n\n");
    const enrichedMaterial = creatorNotes
      ? { ...material, text: `${creatorNotes}\n\n${material.text}` }
      : material;
    try {
      const key = saveStudioBriefSnapshot({
        ...enrichedMaterial,
        sourceLabel: "每日日报选题",
        reflection: (extras?.reflection || "").trim(),
        instruction: (extras?.instruction || "").trim(),
        relatedEventIds: items.map((it) => it.event_id).filter(Boolean).slice(0, 6),
        generatedDraft: extras?.generatedDraft,
        admin: Boolean(ADMIN_BASE),
      });
      push(`/studio?brief=${encodeURIComponent(key)}&skill=${encodeURIComponent(effectiveSkill)}`);
    } catch {
      setError("此标签页无法暂存素材，请复制原文后到发帖工坊粘贴。");
    }
  }

  if (!brief) {
    return (
      <div className="py-12 text-center text-sm text-ink-3">
        {loading ? "正在汇总当日多轮情报日报…" : error || "暂无当日日报数据"}
        {error && !loading && <button type="button" className="ml-2 text-accent-fg" onClick={() => void fetchRound(briefDate, "live")}>重试</button>}
      </div>
    );
  }

  const headlines = onlyNew ? brief.headlines.filter(isItemUnreadOrNew) : brief.headlines;
  const storylines = brief.storylines
    .map((sl) => ({
      ...sl,
      items: onlyNew ? sl.items.filter(isItemUnreadOrNew) : sl.items,
    }))
    .filter((sl) => sl.items.length > 0);
  const quickGroups = brief.quick_scan
    .filter((g) => activeGroup === "all" || g.group_key === activeGroup)
    .map((g) => ({
      ...g,
      items: onlyNew ? g.items.filter(isItemUnreadOrNew) : g.items,
    }))
    .filter((g) => g.items.length > 0);

  return (
    <div className="space-y-6 pt-3">
      {/* Clean Single-Box Round & Lens Toolbar */}
      <div className="rounded-xl border border-line bg-subtle/55 p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2 max-md:w-full">
            <div role="group" aria-label="日报更新轮次"
              className="section-tabs max-w-full max-md:grid max-md:w-full max-md:grid-cols-2 max-md:[&>button]:min-w-0 max-md:[&>button]:px-1.5 max-md:[&>button]:py-1.5 max-md:[&_span]:text-xs">
              <button
                type="button"
                aria-pressed={slot === "live"}
                onClick={() => void fetchRound(briefDate, "live")}
              >
                实时汇总 <span>({brief.stats.retained_count})</span>
              </button>
              {(data?.rounds || []).map((r) => (
                <button
                  key={r.slot}
                  type="button"
                  aria-pressed={slot === r.slot}
                  onClick={() => void fetchRound(briefDate, r.slot)}
                >
                  {r.label} <span>({r.total_count}{r.added_count > 0 ? ` · +${r.added_count}` : ""})</span>
                </button>
              ))}
            </div>

            <input
              type="date"
              aria-label="选择日报日期"
              value={briefDate || brief.brief_date}
              onChange={(e) => {
                const next = e.target.value;
                setBriefDate(next);
                void fetchRound(next, "live");
              }}
              className="h-8 rounded-lg border border-line bg-surface px-2.5 text-xs text-ink-2"
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <div role="group" aria-label="简报档案视角" className="inline-flex rounded-lg border border-line bg-surface p-0.5">
              {BRIEF_PROFILES.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  disabled={loading}
                  aria-pressed={profile === opt.id}
                  onClick={() => handleSelectProfile(opt.id)}
                  className={`rounded-md px-2 py-1 font-medium transition ${
                    profile === opt.id ? "bg-accent text-white" : "text-ink-3 hover:text-ink"
                  }`}
                >
                  {opt.label.replace(/版$/, "")}
                </button>
              ))}
            </div>
            {(hasSeenRecord || brief.has_baseline_round) && (
              <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink">
                <input
                  type="checkbox"
                  checked={onlyNew}
                  onChange={(e) => setOnlyNew(e.target.checked)}
                  className="accent-accent"
                />
                只看新增 ({unreadCount})
              </label>
            )}
            <button
              type="button"
              onClick={() => void copyQuickBulletin()}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 font-medium text-ink-2 transition hover:border-accent hover:text-accent-fg"
              title="复制纯文本速览，可直接粘贴到飞书/微信群"
            >
              {copiedSummary ? <Check size={13} className="text-emerald-600" /> : <Copy size={13} />}
              {copiedSummary ? "已复制" : "复制速览"}
            </button>
            <button
              type="button"
              onClick={markCurrentRead}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2 font-medium text-ink-3 transition hover:border-accent hover:text-accent-fg"
              title="标记当前已读，下次可直接只看新增"
            >
              <CheckCheck size={13} />
              <span className="hidden xl:inline">标已读</span>
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => void fetchRound(briefDate, slot, profile, true)}
              className="tool-button h-8 w-8 border border-line bg-surface"
              title="刷新本轮日报"
            >
              {loading ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            </button>
          </div>
        </div>
        {error && <p role="alert" className="mt-2 text-sm text-ink-2">{error}</p>}
      </div>

      {/* LAYER 1: 今日头条 (Headlines) */}
      {headlines.length > 0 && (
        <section aria-label="第一层：今日头条" className="space-y-3.5">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-bold text-ink sm:text-lg">
              <Flame size={18} className="text-orange-600 dark:text-orange-400" />
              第一层 · 今日头条
              <span className="text-xs font-normal text-ink-3 max-sm:hidden">直接锁定最值得优先阅读的核心变化与关键数字</span>
            </h2>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            {headlines.map((item, idx) => {
              const cred = CREDIBILITY_META[item.credibility_status] || CREDIBILITY_META.unverified;
              const isNew = isItemUnreadOrNew(item);
              return (
                <article
                  key={item.event_id}
                  id={`brief-${item.event_id}`}
                  className="flex flex-col justify-between rounded-xl border border-line-strong bg-surface p-4 shadow-card sm:p-5"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="rounded bg-accent px-2 py-0.5 font-mono-num font-bold text-white">
                        头条 0{idx + 1}
                      </span>
                      {isNew && (
                        <span className="rounded border border-emerald-600/30 bg-emerald-500/10 px-1.5 py-0.5 font-bold text-emerald-700 dark:text-emerald-300">
                          NEW 新增
                        </span>
                      )}
                      <span className={`rounded border px-2 py-0.5 font-medium ${cred.badgeClass}`}>
                        {cred.label}
                      </span>
                      <span className="text-ink-3">{item.category_label}</span>
                      <span suppressHydrationWarning className="ml-auto text-ink-3">{formatRelativeTime(item.published_at)}</span>
                    </div>

                    <h3 className="mt-2.5 text-[17px] font-bold leading-snug text-ink sm:text-[19px]">
                      <Link href={`/events/${item.event_id}`} className="hover:text-accent-fg">
                        {item.title}
                      </Link>
                    </h3>

                    {item.summary && (
                      <p className="mt-2 text-sm leading-7 text-ink-2">{item.summary}</p>
                    )}

                    {item.hard_signals.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {item.hard_signals.map((sig) => (
                          <span
                            key={sig}
                            className="rounded-md border border-accent/25 bg-accent-soft/70 px-2 py-0.5 font-mono-num text-xs font-semibold text-accent-fg"
                          >
                            {sig}
                          </span>
                        ))}
                      </div>
                    )}

                    <p className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink-3">
                      <span>{item.selection_reason}（{item.source_count} 个信源）</span>
                      <span>·</span>
                      <span className="inline-flex items-center gap-1">
                        <Users size={11} />
                        {item.affected_audience}
                      </span>
                    </p>

                    {profile === "creator" && item.profile_view?.topic_hook && (
                      <div className="mt-2.5 space-y-1 rounded-lg border border-accent/25 bg-accent-soft/45 p-3 text-xs leading-5 text-ink-2">
                        <p>
                          <strong className="text-accent-fg">选题钩子：</strong>
                          {item.profile_view.topic_hook}
                        </p>
                        {item.profile_view.angles && item.profile_view.angles.length > 0 && (
                          <p>
                            <strong className="text-ink">切入角度：</strong>
                            {item.profile_view.angles.slice(0, 2).join(" ｜ ")}
                          </p>
                        )}
                        {item.profile_view.controversy_points && item.profile_view.controversy_points.length > 0 && (
                          <p>
                            <strong className="text-ink">争议焦点：</strong>
                            {item.profile_view.controversy_points[0]}
                          </p>
                        )}
                      </div>
                    )}

                    {profile === "research" && item.profile_view?.technical_details && (
                      <div className="mt-2.5 space-y-1 rounded-lg border border-sky-500/25 bg-sky-500/5 p-3 text-xs leading-5 text-ink-2">
                        <p>
                          <strong className="text-ink">技术细节：</strong>
                          {item.profile_view.technical_details[0]}
                        </p>
                        {item.profile_view.papers_and_repos && item.profile_view.papers_and_repos.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                            <strong className="text-ink">论文/仓库：</strong>
                            {item.profile_view.papers_and_repos.slice(0, 3).map((ref) => (
                              <a
                                key={ref.url}
                                href={ref.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-0.5 text-accent-fg hover:underline"
                              >
                                {ref.label.slice(0, 36)}
                                <ArrowUpRight size={11} />
                              </a>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {item.prior_context && item.prior_context.length > 0 && (
                      <div className="mt-2.5 rounded-lg border border-line bg-surface px-3 py-2 text-xs text-ink-2">
                        <span className="mr-1.5 inline-flex items-center gap-1 font-semibold text-ink">
                          <History size={12} className="text-accent-fg" />
                          近 30 天前情：
                        </span>
                        {item.prior_context.slice(0, 2).map((p, pIdx) => (
                          <span key={p.event_id}>
                            {pIdx > 0 ? "；" : ""}
                            <span className="font-mono-num text-[11px] text-ink-3">{p.date} </span>
                            <Link href={`/events/${encodeURIComponent(p.event_id)}`} className="hover:text-accent-fg hover:underline">
                              {p.title}
                            </Link>
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Clean Source + Studio Footer */}
                  <footer className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs">
                    <a
                      href={item.primary_url || item.eventPath}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 font-medium text-ink-2 hover:text-accent-fg"
                    >
                      {item.source_name} 原文 <ArrowUpRight size={13} />
                    </a>

                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() =>
                          setRemixPosts([
                            intradayItemToRemixPost(
                              item,
                              typeof window !== "undefined" ? window.location.origin : ""
                            ),
                          ])
                        }
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-line-strong bg-surface px-2.5 font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
                      >
                        <Wand2 size={12} />
                        一键二创
                      </button>
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => sendItemsToStudio([item], item.title)}
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-accent/35 bg-accent-soft px-2.5 font-semibold text-accent-fg hover:brightness-95"
                      >
                        <PenLine size={12} />
                        写这条
                      </button>
                    </div>
                  </footer>
                </article>
              );
            })}
          </div>
        </section>
      )}

      {/* LAYER 2: 行业主线 (Storylines) */}
      {storylines.length > 0 && (
        <section aria-label="第二层：行业主线" className="space-y-3.5">
          <h2 className="flex items-center gap-2 text-base font-bold text-ink sm:text-lg">
            <Layers size={18} className="text-accent-fg" />
            第二层 · 行业主线
            <span className="text-xs font-normal text-ink-3 max-sm:hidden">将多条分散动态串联成结构化趋势脉络</span>
          </h2>

          <div className="grid gap-4">
            {storylines.map((sl) => (
              <div key={sl.id} className="rounded-xl border border-line bg-surface p-4 sm:p-5">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line pb-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-base font-bold text-ink">{sl.title}</h3>
                      <span className="rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-ink-2">
                        串联 {sl.items.length} 条相关进展
                      </span>
                      {sl.new_count > 0 && (
                        <span className="rounded border border-emerald-600/30 bg-emerald-500/10 px-1.5 py-0.5 text-[11px] font-bold text-emerald-700 dark:text-emerald-300">
                          +{sl.new_count} 新增
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs leading-6 text-ink-2 sm:text-[13px]">{sl.synthesis}</p>
                  </div>
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => sendItemsToStudio(sl.items, sl.title)}
                    className="inline-flex h-8 shrink-0 items-center gap-1 rounded-lg border border-line-strong bg-subtle px-3 text-xs font-semibold text-ink hover:border-accent hover:text-accent-fg"
                  >
                    <Sparkles size={13} />
                    整条主线写综述
                  </button>
                </div>

                <div className="mt-3 divide-y divide-line">
                  {sl.items.map((it) => {
                    const isNew = isItemUnreadOrNew(it);
                    return (
                      <div key={it.event_id} className="flex flex-wrap items-start justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {isNew && (
                              <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700 dark:text-emerald-300">
                                NEW
                              </span>
                            )}
                            <Link
                              href={`/events/${it.event_id}`}
                              className="text-sm font-semibold text-ink hover:text-accent-fg"
                            >
                              {it.title}
                            </Link>
                          </div>
                          {it.summary && (
                            <p className="mt-0.5 line-clamp-2 text-xs leading-5 text-ink-2">{it.summary}</p>
                          )}
                        </div>

                        <div className="flex shrink-0 items-center gap-2.5 text-xs">
                          <a
                            href={it.primary_url || it.eventPath}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-0.5 text-ink-3 hover:text-ink"
                          >
                            原文 <ArrowUpRight size={12} />
                          </a>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* LAYER 3: 分类速查 (Categorized Quick Scan) */}
      <section aria-label="第三层：分类速查" className="space-y-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold text-ink sm:text-lg">
            第三层 · 分类速查
            <span className="ml-2 text-xs font-normal text-ink-3 max-sm:hidden">按关注领域快速扫读其余有效情报</span>
          </h2>
          <div className="flex flex-wrap gap-1.5 text-xs">
            <button
              type="button"
              aria-pressed={activeGroup === "all"}
              onClick={() => setActiveGroup("all")}
              className={`rounded-full border px-2.5 py-1 ${
                activeGroup === "all"
                  ? "border-accent bg-accent text-white font-semibold"
                  : "border-line bg-subtle text-ink-2"
              }`}
            >
              全部领域
            </button>
            {brief.quick_scan.map((g) => (
              <button
                key={g.group_key}
                type="button"
                aria-pressed={activeGroup === g.group_key}
                onClick={() => setActiveGroup(activeGroup === g.group_key ? "all" : g.group_key)}
                className={`rounded-full border px-2.5 py-1 ${
                  activeGroup === g.group_key
                    ? "border-accent bg-accent text-white font-semibold"
                    : "border-line bg-subtle text-ink-2 hover:text-ink"
                }`}
              >
                {g.group_label} ({g.count})
              </button>
            ))}
          </div>
        </div>

        {quickGroups.length === 0 ? (
          <p className="rounded-xl border border-line py-10 text-center text-xs text-ink-3">
            {onlyNew ? "没有更多未读/新增的速查条目。" : "当前领域暂无更多速查条目。"}
          </p>
        ) : (
          <div className="space-y-4">
            {quickGroups.map((grp) => (
              <div key={grp.group_key} className="rounded-xl border border-line bg-surface p-4">
                <div className="mb-2.5 flex items-center justify-between border-b border-line pb-2">
                  <h3 className="text-sm font-bold text-ink">
                    {grp.group_label}
                    <span className="ml-2 font-mono-num text-xs font-normal text-ink-3">{grp.items.length} 条</span>
                  </h3>
                </div>
                <div className="divide-y divide-line/70">
                  {grp.items.map((it) => {
                    const isNew = isItemUnreadOrNew(it);
                    return (
                      <div
                        key={it.event_id}
                        className="flex flex-wrap items-baseline justify-between gap-2 py-2.5 text-sm first:pt-0 last:pb-0"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {isNew && (
                              <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700 dark:text-emerald-300">
                                NEW
                              </span>
                            )}
                            <span className="rounded bg-subtle px-1.5 py-0.5 text-[11px] text-ink-3">
                              {it.credibility_label}
                            </span>
                            <Link
                              href={`/events/${it.event_id}`}
                              className="font-semibold text-ink hover:text-accent-fg"
                            >
                              {it.title}
                            </Link>
                          </div>
                          {it.summary && (
                            <p className="mt-1 line-clamp-2 text-xs leading-5 text-ink-2">{it.summary}</p>
                          )}
                        </div>
                        <div className="flex shrink-0 items-center gap-2.5 text-xs">
                          <button
                            type="button"
                            disabled={loading}
                            onClick={() => sendItemsToStudio([it], it.title, "x-single-post")}
                            className="text-ink-2 hover:text-accent-fg"
                          >
                            写稿
                          </button>
                          <a
                            href={it.primary_url || it.eventPath}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-ink-3 hover:text-ink"
                          >
                            原文 ↗
                          </a>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <QuickRemixDrawer
        posts={remixPosts}
        initialPlatform={profile === "creator" ? "x_thread" : "wechat"}
        onClose={() => setRemixPosts([])}
        onOpenStudio={(selected, skillSlug, extras) => {
          const matched = headlines.filter((h) =>
            selected.some((p) => p.event_id === h.event_id)
          );
          sendItemsToStudio(
            matched.length ? matched : headlines.slice(0, 1),
            selected[0]?.event_title || "日报头条二创",
            skillSlug,
            extras
          );
        }}
      />
    </div>
  );
}
