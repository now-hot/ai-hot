"use client";

import { useEffect, useRef, useState } from "react";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  ArrowRight, ArrowUpRight, ChevronDown, Languages, LoaderCircle, MessageSquare, PenLine,
  RefreshCw, Search, ThumbsUp,
} from "lucide-react";
import { apiFetch, CREDIBILITY_META, STANCE_META, formatRelativeTime } from "@/lib/api";
import type { DiscoursePost, DiscourseResponse } from "@/lib/types";

const compactCount = new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 1 });

function Discussion({ post }: { post: DiscoursePost }) {
  const [original, setOriginal] = useState(false);
  const translated = (post.title_zh && post.title_zh !== post.title)
    || (post.excerpt_zh && post.excerpt_zh !== post.excerpt)
    || post.top_comments.some(c => c.text_zh && c.text_zh !== c.text);
  const topic = post.source_slug === "xbangdan-topics";

  return (
    <article className="min-w-0 space-y-4 break-words pb-6">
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
      <h2 className={`text-lg font-bold leading-snug text-ink sm:text-xl ${original && post.title_zh !== post.title ? "" : "hidden lg:block"}`}>
        <a href={post.canonical_url} target="_blank" rel="noreferrer" className="hover:text-accent-fg">
          {(!original && post.title_zh) || post.title}
        </a>
      </h2>
      {(post.excerpt_zh || post.excerpt) && (
        <p className="whitespace-pre-line text-sm leading-7 text-ink-2">{(original && post.excerpt) || post.excerpt_zh || post.excerpt}</p>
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
          <Link href={`/studio?event=${encodeURIComponent(post.event_id)}&skill=x-growth-content-engine`}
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
                <p className="whitespace-pre-line text-[13px] leading-6 text-ink-2">{(original && c.text) || c.text_zh || c.text}</p>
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

export function DiscourseClient({ initialData }: { initialData: DiscourseResponse | null }) {
  const [data, setData] = useState(initialData);
  const [sourceSlug, setSourceSlug] = useState("");
  const [sort, setSort] = useState<"hot" | "recent">("hot");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(!initialData);
  const list = useRef<HTMLDivElement>(null);
  const params = new URLSearchParams({ sort, limit: "50" });
  if (sourceSlug) params.set("source_slug", sourceSlug);
  if (q.trim()) params.set("q", q.trim());
  const query = params.toString();
  const loaded = useRef({ query, revision });
  const posts = data?.posts ?? [];
  const current = posts.find(post => post.id === selected) ?? posts[0];

  useEffect(() => {
    if (loaded.current.query === query && loaded.current.revision === revision) {
      setLoading(false);
      setFailed(!data);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    const timer = window.setTimeout(async () => {
      try {
        const res = await apiFetch(`/api/discourse?${query}`, { cache: "no-store", signal: controller.signal });
        if (!res.ok) throw new Error();
        const next: DiscourseResponse = await res.json();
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
    }, query.includes("&q=") ? 260 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, revision, data]);

  return (
    <div className="flex flex-col lg:h-[calc(100dvh-9rem)] lg:min-h-[540px]">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-baseline gap-4">
          <h1 className="text-2xl font-bold text-ink">社区热议</h1>
          {data && <span className="text-xs tabular-nums text-ink-3">已载入 {posts.length} 条讨论</span>}
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:gap-3">
          <label className="relative w-full sm:w-48">
            <Search size={16} className="pointer-events-none absolute left-3 top-2.5 text-ink-3" />
            <input type="search" aria-label="搜索讨论" value={q} maxLength={160} onChange={e => setQ(e.target.value)}
              placeholder="搜索讨论、模型或工具" className="h-9 w-full rounded-lg border border-line bg-surface pl-9 pr-2 text-[13px] placeholder:text-ink-3" />
          </label>
          <select aria-label="选择社区" value={sourceSlug} onChange={e => setSourceSlug(e.target.value)}
            className="h-9 min-w-0 flex-1 truncate rounded-lg border border-line bg-surface px-2 text-xs text-ink-2 sm:w-44 sm:flex-none">
            <option value="">全部社区</option>
            {data?.sources.map(src => <option key={src.slug} value={src.slug}>{src.name} · {src.total_items}</option>)}
          </select>
          <div role="group" aria-label="排序" className="flex shrink-0 rounded-lg border border-line bg-subtle p-0.5">
            {([["hot", "热门"], ["recent", "最新"]] as const).map(([value, label]) => (
              <button type="button" key={value} onClick={() => setSort(value)} aria-pressed={sort === value}
                className={`h-[30px] rounded-md px-3 text-xs font-medium sm:px-4 ${sort === value ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2 hover:text-ink"}`}>
                {label}
              </button>
            ))}
          </div>
          <button type="button" className="tool-button" title="刷新讨论" aria-label="刷新讨论" disabled={loading} onClick={() => setRevision(v => v + 1)}>
            {loading ? <LoaderCircle size={16} className="animate-spin" /> : <RefreshCw size={16} />}
          </button>
        </div>
      </div>
      {failed && <div className="mb-4 flex items-center gap-3 text-sm text-ink-2" role="alert">
        {data ? "更新失败，仍显示上次结果。" : "讨论暂时无法加载。"}
        <button type="button" className="text-accent-fg" onClick={() => setRevision(v => v + 1)}>重试</button>
      </div>}
      {!posts.length && !failed && (
        <div className="border-t border-line py-16 text-center text-sm text-ink-3" role="status">
          {loading ? "正在加载讨论…" : sourceSlug || q ? "没有符合条件的讨论" : "暂无讨论"}
          {(sourceSlug || q) && !loading && <button type="button" onClick={() => { setQ(""); setSourceSlug(""); }} className="ml-3 text-accent-fg">清除筛选</button>}
        </div>
      )}
      {current && (
        <div aria-busy={loading} className="grid min-h-0 flex-1 grid-cols-1 border-t border-line lg:grid-cols-[43%_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)]">
          <div ref={list} className="min-w-0 divide-y divide-line lg:overflow-y-auto lg:border-r lg:border-line">
            {posts.map((post, index) => {
              const active = post.id === current.id;
              const expanded = post.id === selected;
              return (
                <div key={post.id}>
                  <button type="button" onClick={() => setSelected(expanded && !window.matchMedia("(min-width:1024px)").matches ? null : post.id)}
                    aria-pressed={active} className={`group flex w-full items-start gap-3 border-l-[3px] py-4 pl-1 pr-1 text-left transition-colors hover:bg-subtle lg:gap-4 lg:px-4 ${active ? "border-transparent lg:border-accent lg:bg-accent-soft" : "border-transparent"}`}>
                    <span className={`mt-0.5 text-[13px] font-semibold tabular-nums ${sort === "hot" && index < 3 ? "text-accent-fg" : "text-ink-3"}`}>
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className={`break-words text-[15px] font-semibold leading-[22px] text-ink group-hover:text-accent-fg ${expanded ? "block lg:line-clamp-2" : "line-clamp-2"}`}>
                        {post.title_zh || post.title}
                      </span>
                      <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs tabular-nums text-ink-3">
                        <span className="truncate text-ink-2">{post.source_name}</span>
                        <span>{formatRelativeTime(post.published_at)}</span>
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
                  {expanded && <div className="lg:hidden"><Discussion post={post} /></div>}
                </div>
              );
            })}
          </div>
          <div key={current.id} className="hidden min-w-0 overflow-y-auto pl-7 pr-3 pt-5 lg:block xl:pl-9">
            <Discussion post={current} />
          </div>
        </div>
      )}
    </div>
  );
}
