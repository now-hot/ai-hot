"use client";

import { useEffect, useRef, useState } from "react";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  ArrowRight, ArrowUpRight, ChevronDown, Languages, LoaderCircle, MessageSquare, PenLine,
  RefreshCw, Search, ThumbsUp,
} from "lucide-react";
import { CATEGORY_LABELS, CREDIBILITY_META, STANCE_META, formatRelativeTime } from "@/lib/api";
import { fetchJsonCached, seedCachedJson } from "@/lib/clientCache";
import type { CommunityChannel, DiscoursePost, DiscourseResponse } from "@/lib/types";

const channels = [["all", "全部"], ["x", "X 热榜"], ["forum", "论坛讨论"], ["social", "社交动态"], ["articles", "观点文章"]] as const;
const boardNames: Record<string, string> = {
  "xbangdan-topics": "X榜单 · 话题", "xbangdan-posts": "X榜单 · 热帖", "xpaiming-posts": "X排名 · 全球",
};
const boardStatuses = { ok: "已同步", restricted: "访问受限", waiting: "尚未同步", unavailable: "暂不可用", stale: "同步延迟" };
const filterStyle = "h-9 w-full truncate rounded-lg border border-line bg-surface px-1.5 text-xs text-ink-2 sm:px-2 sm:text-[13px]";
const clockTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

const compactCount = new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 1 });

function Discussion({ post }: { post: DiscoursePost }) {
  const [original, setOriginal] = useState(false);
  const translated = (post.title_zh && post.title_zh !== post.title)
    || (post.excerpt_zh && post.excerpt_zh !== post.excerpt)
    || post.top_comments.some(c => c.text_zh && c.text_zh !== c.text);
  const topic = post.source_slug === "xbangdan-topics";
  const rawHeading = (!original && post.title_zh) || post.title;
  const heading = rawHeading.replace(/\s+https?:\/\/.*$/is, "").trim() || rawHeading;
  const excerpt = (original && post.excerpt) || post.excerpt_zh || post.excerpt;

  return (
    <article className="min-w-0 space-y-4 pb-6 [overflow-wrap:anywhere] lg:space-y-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-ink-3">
        <span className="hidden font-medium text-accent-fg lg:block">{post.source_name}</span>
        {post.author && <span className="break-all">@{post.author}</span>}
        <span className="hidden lg:block">{formatRelativeTime(post.published_at)}</span>
        {!!post.reading_time_minutes && <span>{post.reading_time_minutes} 分钟阅读</span>}
        {translated && (
          <button type="button" className="ml-auto flex items-center gap-1 font-medium text-ink-2 hover:text-accent-fg"
            aria-pressed={original} onClick={() => setOriginal(!original)}>
            <Languages size={15} />{original ? "看译文" : "看原文"}
          </button>
        )}
      </div>
      <h2 className={`font-editorial text-lg font-bold leading-snug tracking-tight text-ink sm:text-2xl sm:leading-[1.45] ${original && post.title_zh !== post.title ? "" : "hidden lg:block"}`}>
        <a href={post.canonical_url} target="_blank" rel="noreferrer" className="hover:text-accent-fg">
          {heading}
        </a>
      </h2>
      {excerpt && excerpt.trim() !== heading.trim() && (
        <p className="whitespace-pre-line text-[15px] leading-[1.9] text-ink-2 sm:text-base">{excerpt}</p>
      )}
      {post.activity_sampled_at && post.recent_comments_1h != null && (
        <div className="border-l-2 border-accent pl-3 text-[13px] leading-6 text-ink-2">
          <p className="font-semibold tabular-nums">近 15 分钟 {post.recent_comments_15m ?? 0} 条 · 近 1 小时 {post.recent_comments_1h} 条</p>
          <p className="text-xs text-ink-3">截至 {clockTime.format(new Date(post.activity_sampled_at))}，从 Hacker News 最近 500 条评论中采样，实际数量可能更高。</p>
        </div>
      )}
      {post.channel === "x" && (
        <div className="space-y-2 border-l-2 border-accent pl-3 text-xs leading-5 text-ink-2">
          <p>原帖发布于 {formatRelativeTime(post.published_at)}{post.first_seen_at && " · 首次收录于 " + formatRelativeTime(post.first_seen_at)}</p>
          {post.board_snapshots?.map(snap => (
            <div key={snap.slug} className="flex flex-wrap items-baseline gap-x-3 tabular-nums">
              <span className="font-medium text-ink">{boardNames[snap.slug]}</span>
              {snap.impressions != null && <span>{compactCount.format(snap.impressions)} 曝光</span>}
              {snap.points != null && <span>{compactCount.format(snap.points)} 赞</span>}
              {snap.impressions_per_hour != null && <span>{compactCount.format(snap.impressions_per_hour)} 曝光/时</span>}
              {snap.impressions_delta != null && snap.compared_at && (
                <span title={"上次采样 " + new Date(snap.compared_at).toLocaleString("zh-CN")}>
                  较上次曝光 {snap.impressions_delta > 0 ? "+" : ""}{compactCount.format(snap.impressions_delta)}
                </span>
              )}
              <span className="text-ink-3">{formatRelativeTime(snap.observed_at)} 观测</span>
            </div>
          ))}
        </div>
      )}
      {post.entities.length > 0 && (
        <div className="flex flex-wrap gap-x-3 gap-y-2 text-xs text-ink-3">
          {post.entities.map(ent => (
            <Link key={ent} href={`/entities/${encodeURIComponent(ent)}`} className="hover:text-accent-fg">#{ent}</Link>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3 text-[13px] font-medium text-accent-fg">
        {post.event_id && <>
          <Link href={`/events/${post.event_id}`} className="inline-flex items-center gap-1 hover:underline">
            深度精读 <ArrowRight size={14} />
          </Link>
          <Link href={`/studio?event=${encodeURIComponent(post.event_id)}&skill=x-single-post`}
            className="inline-flex items-center gap-1 hover:underline"><PenLine size={14} />借观点写帖</Link>
        </>}
        {post.discussion_url && post.discussion_url !== post.canonical_url && (
          <a href={post.discussion_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-ink-2 hover:text-accent-fg">
            {topic ? "代表帖" : "原讨论区"} <ArrowUpRight size={14} />
          </a>
        )}
        <a href={post.canonical_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-ink-2 hover:text-accent-fg">
          {topic ? "查看话题" : "原文链接"} <ArrowUpRight size={14} />
        </a>
      </div>
      {post.top_comments.length > 0 && (
        <section className="border-t border-line pt-5">
          <h3 className="mb-4 text-sm font-semibold text-ink">精选评论 <span className="ml-1 text-xs text-ink-3">{post.top_comments.length}</span></h3>
          <div className="space-y-5">
            {post.top_comments.map((c, index) => (
              <div key={index} className="border-l-2 border-line pl-3 sm:pl-4">
                <div className="mb-1.5 flex flex-wrap items-center gap-2 text-xs">
                  <span className="break-all font-semibold text-ink">@{c.author}</span>
                  {c.stance && <span className={`rounded border px-1.5 py-0.5 text-[11px] ${STANCE_META[c.stance] || STANCE_META["社区观点"]}`}>{c.stance}</span>}
                  {!!c.replies && <span className="ml-auto text-ink-3">{c.replies} 回复</span>}
                </div>
                <p className="whitespace-pre-line text-sm leading-7 text-ink-2">{(original && c.text) || c.text_zh || c.text}</p>
              </div>
            ))}
          </div>
        </section>
      )}
      {post.related_events.length > 0 && (
        <section className="space-y-3 border-t border-line pt-5">
          <h3 className="text-sm font-semibold text-ink">关联事件</h3>
          {post.related_events.map(ev => (
            <Link key={ev.id} href={`/events/${ev.id}`} className="flex items-start justify-between gap-3 text-[13px] text-ink-2 hover:text-accent-fg">
              <span>{ev.title}</span>
              <span className="shrink-0 text-xs text-ink-3">{(CREDIBILITY_META[ev.credibility_status] || CREDIBILITY_META.unverified).label}</span>
            </Link>
          ))}
        </section>
      )}
    </article>
  );
}

export function DiscourseClient({ initialData, initialChannel = "all" }: {
  initialData: DiscourseResponse | null; initialChannel?: CommunityChannel;
}) {
  const [data, setData] = useState(initialData);
  const [channel, setChannel] = useState<CommunityChannel>(initialChannel);
  const [category, setCategory] = useState("");
  const [days, setDays] = useState("14");
  const [watching, setWatching] = useState(true);
  const [sourceSlug, setSourceSlug] = useState("");
  const [sort, setSort] = useState<"hot" | "recent">("hot");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(!initialData);
  const list = useRef<HTMLDivElement>(null);
  const params = new URLSearchParams({ sort, limit: "50", channel, days });
  if (category) params.set("category", category);
  if (sourceSlug) params.set("source_slug", sourceSlug);
  if (q.trim()) params.set("q", q.trim());
  const query = params.toString();
  const loaded = useRef({ query, revision });
  const posts = loaded.current.query === query ? data?.posts ?? [] : [];
  const current = posts.find(post => post.id === selected) ?? posts[0];
  const filtersOn = !!(q || sourceSlug || category || days !== "14");
  function resetFilters() {
    setQ(""); setSourceSlug(""); setCategory(""); setDays("14");
  }

  useEffect(() => {
    if (!watching) return;
    const tick = () => {
      if (!document.hidden) setRevision(v => v + 1);
    };
    const timer = window.setInterval(tick, 60000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [watching]);

  useEffect(() => {
    if (initialData) {
      seedCachedJson(`/api/discourse?${loaded.current.query}`, initialData);
    }
  }, []);

  useEffect(() => {
    if (loaded.current.query === query && loaded.current.revision === revision) {
      setLoading(false);
      setFailed(!data);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    const isManualRefresh = loaded.current.query === query && loaded.current.revision !== revision;
    const timer = window.setTimeout(async () => {
      try {
        const next = await fetchJsonCached<DiscourseResponse>(`/api/discourse?${query}`, {
          freshMs: 30_000,
          force: isManualRefresh,
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (loaded.current.query !== query) {
          setSelected(null);
          list.current?.scrollTo({ top: 0 });
        }
        loaded.current = { query, revision };
        setData(next);
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, query.includes("&q=") ? 240 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, revision, data]);

  return (
    <div className="flex min-w-0 flex-col max-sm:-my-3 lg:h-[calc(100dvh-120px)] lg:min-h-[520px]">
      <header className="mb-3 space-y-3 max-sm:-mx-4 max-sm:bg-surface max-sm:px-4 max-sm:py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-baseline gap-3">
            <h1 className="section-title">社区热议</h1>
            <span className="hidden text-xs tabular-nums text-ink-3 sm:block">
              {data?.as_of && clockTime.format(new Date(data.as_of)) + " 更新 · "}已载入 {posts.length} 条
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" aria-pressed={watching} aria-label="自动刷新" onClick={() => setWatching(v => !v)}
              title="每分钟检查一次站内数据，后台标签页暂停" className="flex min-h-9 items-center gap-2 text-xs font-medium text-ink-2 hover:text-accent-fg">
              <span className={"size-2 rounded-full " + (watching ? "bg-emerald-500" : "bg-line-strong")} />
              {watching ? "每分钟刷新" : "已暂停"}
            </button>
            <button type="button" className="tool-button" title="刷新讨论" aria-label="刷新讨论" disabled={loading} onClick={() => setRevision(v => v + 1)}>
              {loading ? <LoaderCircle size={16} className="animate-spin" /> : <RefreshCw size={16} />}
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <div role="group" aria-label="讨论频道" className="flex w-full items-center justify-between gap-2 border-b border-line sm:w-auto sm:justify-start sm:gap-6">
            {channels.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={channel === key} aria-label={label}
                onClick={() => { setChannel(key); setSourceSlug(""); }}
                className="flex min-h-10 items-center gap-1.5 whitespace-nowrap border-b-2 border-transparent text-xs font-medium text-ink-2 hover:text-accent-fg aria-pressed:border-accent aria-pressed:text-accent-fg min-[360px]:text-[13px] sm:text-sm">
                {label}
                {data?.channel_counts && <span className="hidden text-xs tabular-nums text-ink-3 sm:inline">{data.channel_counts[key] || 0}</span>}
              </button>
            ))}
          </div>
          <div className="flex w-full items-center gap-2 sm:w-auto">
            <label className="relative min-w-0 flex-1">
              <Search size={15} className="pointer-events-none absolute left-2.5 top-2.5 text-ink-3" />
              <input type="search" aria-label="搜索讨论" value={q} maxLength={160} onChange={e => setQ(e.target.value)}
                placeholder="搜索讨论或模型" className="h-9 w-full rounded-lg border border-line bg-surface pl-8 pr-2 text-[13px] placeholder:text-ink-3 sm:w-56" />
            </label>
            <div role="group" aria-label="排序" className="section-tabs shrink-0">
              {([["hot", "热门"], ["recent", "最新"]] as const).map(([value, label]) => (
                <button type="button" key={value} onClick={() => setSort(value)} aria-pressed={sort === value}
                  title={value === "hot" ? "综合近期互动、原帖时间和来源多样性" : "按原帖发布时间排列"} className="sm:px-4">
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="grid w-full grid-cols-[minmax(0,1.1fr)_1fr_1fr] gap-1.5 sm:w-auto sm:grid-cols-[188px_122px_114px]">
            <select aria-label="选择社区" value={sourceSlug} onChange={e => setSourceSlug(e.target.value)} className={filterStyle}>
              <option value="">全部来源</option>
              {sourceSlug && !data?.sources.some(s => s.slug === sourceSlug) && <option value={sourceSlug}>{boardNames[sourceSlug] || "所选来源"} · 0</option>}
              {data?.sources.map(src => <option key={src.slug} value={src.slug}>{src.name} · {src.total_items}</option>)}
            </select>
            <select aria-label="内容分类" value={category} onChange={e => setCategory(e.target.value)} className={filterStyle}>
              <option value="">全部分类</option>
              {Object.entries(CATEGORY_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
            <select aria-label="发布时间" value={days} onChange={e => setDays(e.target.value)} className={filterStyle}>
              <option value="1">近 24 小时</option>
              <option value="3">近 3 天</option>
              <option value="7">近 7 天</option>
              <option value="14">近 14 天</option>
            </select>
          </div>
          {filtersOn && <button type="button" className="min-h-8 px-1 text-xs text-accent-fg" onClick={resetFilters}>清除筛选</button>}
          {channel === "x" && <span className="text-xs leading-5 text-ink-3 sm:ml-auto">按原帖时间筛选，榜单数据可能滞后。</span>}
        </div>
        {channel === "x" && !!data?.boards?.length && (
          <div aria-label="榜单状态" className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line pt-3 text-xs text-ink-2">
            {data.boards.map(board => (
              <div key={board.slug} className="flex items-center gap-1.5">
                <button type="button" onClick={() => setSourceSlug(slug => slug === board.slug ? "" : board.slug)}
                  aria-pressed={sourceSlug === board.slug} className="font-medium hover:text-accent-fg aria-pressed:text-accent-fg aria-pressed:underline">
                  {boardNames[board.slug]} · {board.total_items}
                </button>
                <span className={board.status === "restricted" ? "text-amber-700 dark:text-amber-300" : "text-ink-3"}>
                  {board.status === "ok" && board.last_success_at ? formatRelativeTime(board.last_success_at) + " 同步" : boardStatuses[board.status]}
                </span>
                <a href={board.url} aria-label={"访问" + boardNames[board.slug]} target="_blank" rel="noreferrer"
                  className="p-1 text-ink-3 hover:text-accent-fg"><ArrowUpRight size={14} /></a>
              </div>
            ))}
          </div>
        )}
      </header>
      {failed && <div className="mb-4 flex items-center gap-3 text-sm text-ink-2" role="alert">
        {data && loaded.current.query === query ? "更新失败，仍显示上次结果。" : "讨论暂时无法加载。"}
        <button type="button" className="text-accent-fg" onClick={() => setRevision(v => v + 1)}>重试</button>
      </div>}
      {!posts.length && !failed && (
        <div className="border-t border-line py-16 text-center text-sm text-ink-3" role="status">
          {loading ? "正在加载讨论…" : filtersOn ? "没有符合条件的讨论" : "该时段暂无可展示的讨论"}
        </div>
      )}
      {current && (
        <div aria-busy={loading} className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(380px,37%)_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)] lg:gap-4 xl:gap-5">
          <div ref={list} className="page-panel mobile-sheet divide-y divide-line lg:overflow-y-auto lg:overscroll-contain">
            {posts.map((post, index) => {
              const active = post.id === current.id;
              const expanded = post.id === selected;
              return (
                <div key={post.id}>
                  <button type="button" onClick={() => setSelected(expanded && !window.matchMedia("(min-width:1024px)").matches ? null : post.id)}
                    aria-pressed={active} className={`group flex w-full items-start gap-3 border-l-[3px] py-4 pl-3 pr-4 text-left transition-colors hover:bg-surface-hover lg:gap-3 lg:px-4 ${active ? "border-transparent lg:border-accent lg:bg-accent-soft" : "border-transparent"}`}>
                    <span className={`brand-type mt-0.5 text-[14px] tabular-nums ${sort === "hot" && index < 3 ? "text-orange-700 dark:text-orange-300" : "text-ink-3"}`}>
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className={`text-[16px] font-semibold leading-6 text-ink [overflow-wrap:anywhere] group-hover:text-accent-fg ${active ? "lg:text-accent-fg" : ""} ${expanded ? "block lg:line-clamp-2" : "line-clamp-2"}`}>
                        {(post.title_zh || post.title).replace(/\s+https?:\/\/.*$/is, "").trim() || post.title_zh || post.title}
                      </span>
                      <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs tabular-nums text-ink-3">
                        <span className="truncate text-ink-2">{post.source_name}</span>
                        <span>{CATEGORY_LABELS[post.category] || "行业观察"}</span>
                        <span>{formatRelativeTime(post.published_at)}</span>
                        {!!post.recent_comments_1h && <span className="font-medium text-accent-fg">1 小时内 {post.recent_comments_1h}+ 条评论</span>}
                        {post.points != null && <span className="inline-flex items-center gap-1" title="社区得分"><ThumbsUp size={13} />{compactCount.format(post.points)}</span>}
                        {post.num_comments != null && <span className="inline-flex items-center gap-1" title="评论数"><MessageSquare size={13} />{compactCount.format(post.num_comments)}</span>}
                        {post.impressions != null && <span>{compactCount.format(post.impressions)} 曝光</span>}
                        {post.impressions_per_hour != null && <span>{compactCount.format(post.impressions_per_hour)} 曝光/时</span>}
                        {post.post_count != null && <span>{compactCount.format(post.post_count)} 帖</span>}
                        {post.participants != null && <span>{compactCount.format(post.participants)} 人参与</span>}
                      </span>
                    </span>
                    <ChevronDown size={16} className={`mt-1 shrink-0 text-ink-3 lg:hidden ${expanded ? "rotate-180" : ""}`} />
                  </button>
                  {expanded && <div className="px-4 lg:hidden"><Discussion post={post} /></div>}
                </div>
              );
            })}
          </div>
          <div key={current.id} className="page-panel hidden overflow-y-auto overscroll-contain px-7 pt-6 lg:block xl:px-10 xl:pt-8">
            <Discussion post={current} />
          </div>
        </div>
      )}
    </div>
  );
}
