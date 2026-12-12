"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, MessageSquare, MessageSquareText, PenTool, Search, ThumbsUp } from "lucide-react";
import { apiFetch, CREDIBILITY_META, STANCE_META, formatRelativeTime } from "@/lib/api";
import type { DiscourseResponse } from "@/lib/types";

export function DiscourseClient({ initialData }: { initialData: DiscourseResponse }) {
  const [data, setData] = useState<DiscourseResponse>(initialData);
  const [sourceSlug, setSourceSlug] = useState("");
  const [sort, setSort] = useState<"hot" | "recent">("hot");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(false);

  async function reload(overrides?: { sourceSlug?: string; sort?: "hot" | "recent"; q?: string }) {
    const nextSource = overrides?.sourceSlug ?? sourceSlug;
    const nextSort = overrides?.sort ?? sort;
    const nextQ = overrides?.q ?? q;

    setLoading(true);
    try {
      const params = new URLSearchParams({ sort: nextSort, limit: "50" });
      if (nextSource) params.set("source_slug", nextSource);
      if (nextQ.trim()) params.set("q", nextQ.trim());
      const res = await apiFetch(`/api/discourse?${params.toString()}`, { cache: "no-store" });
      if (res.ok) setData(await res.json());
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-600 dark:text-amber-300">
              <MessageSquareText className="h-4 w-4" />
              COMMUNITY DISCOURSE &amp; DEVELOPER REVIEWS
            </div>
            <h1 className="font-editorial mt-1 text-2xl font-bold text-ink">AI 圈观点热议与开发者深评广场</h1>
            <p className="mt-1 text-xs text-ink-2">
              聚合 Hacker News 高赞评论、Lobste.rs、Dev.to、smol.ai AINews (X/Discord 消化)、Reddit 与独立评测，并自动关联站内热点新闻事件
            </p>
          </div>

          <div className="flex rounded-xl border border-line bg-subtle p-0.5 text-xs">
            {(
              [
                ["hot", "热议优先"],
                ["recent", "最新发布"],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => {
                  setSort(val);
                  void reload({ sort: val });
                }}
                className={`rounded-lg px-3 py-1.5 font-medium transition ${
                  sort === val ? "bg-surface text-accent-fg shadow-card" : "text-ink-3 hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void reload();
            }}
            className="relative min-w-[220px] flex-1"
          >
            <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-ink-3" />
            <input
              type="text"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="搜索社区观点、模型吐槽、工具实测（回车筛选）..."
              className="w-full rounded-xl border border-line bg-subtle py-2 pl-8 pr-3 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
            />
          </form>

          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => {
                setSourceSlug("");
                void reload({ sourceSlug: "" });
              }}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                sourceSlug === ""
                  ? "border-sky-400/50 bg-accent-soft text-accent-fg"
                  : "border-line bg-subtle text-ink-2 hover:text-ink"
              }`}
            >
              全部社区
            </button>
            {data.sources.map((src) => (
              <button
                key={src.slug}
                type="button"
                onClick={() => {
                  setSourceSlug(src.slug);
                  void reload({ sourceSlug: src.slug });
                }}
                className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                  sourceSlug === src.slug
                    ? "border-sky-400/50 bg-accent-soft text-accent-fg"
                    : "border-line bg-subtle text-ink-2 hover:text-ink"
                }`}
              >
                {src.name}
                <span className="font-mono-num ml-1 text-[10px] opacity-65">{src.total_items}</span>
              </button>
            ))}
          </div>
        </div>
      </section>

      {loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-48 animate-pulse rounded-2xl border border-line bg-surface" />
          ))}
        </div>
      ) : data.posts.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line-strong bg-surface p-12 text-center text-xs text-ink-3">
          当前筛选下暂无社区观点帖，可点击「今日雷达 → 立即抓取全网信源」拉取最新讨论。
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {data.posts.map((post) => (
            <article
              key={post.id}
              className="flex flex-col justify-between rounded-2xl border border-line bg-surface p-4 shadow-card transition hover:border-line-strong hover:shadow-elevated"
            >
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-md border border-amber-300/80 bg-amber-50 px-2 py-0.5 font-semibold text-amber-800 dark:border-amber-500/35 dark:bg-amber-500/15 dark:text-amber-300">
                      {post.source_name}
                    </span>
                    {post.author && <span className="text-ink-3">@{post.author}</span>}
                  </div>
                  <div className="font-mono-num flex items-center gap-2.5 text-ink-3">
                    {post.points != null && (
                      <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-300">
                        <ThumbsUp className="h-3 w-3" />
                        {post.points}
                      </span>
                    )}
                    {post.num_comments != null && (
                      <span className="inline-flex items-center gap-1">
                        <MessageSquare className="h-3 w-3" />
                        {post.num_comments}
                      </span>
                    )}
                    <span>{formatRelativeTime(post.published_at)}</span>
                  </div>
                </div>

                <a
                  href={post.canonical_url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-2.5 block text-[15px] font-semibold leading-snug text-ink hover:text-accent-fg"
                >
                  {post.title_zh || post.title}
                </a>
                {post.title_zh && post.title_zh !== post.title && (
                  <p className="mt-0.5 text-[11px] text-ink-3">{post.title}</p>
                )}

                {(post.excerpt_zh || post.excerpt) && (
                  <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-ink-2">
                    {post.excerpt_zh || post.excerpt}
                  </p>
                )}

                {/* Real Developer Top Comments (HN / community excerpts with stance badges & Chinese translation) */}
                {post.top_comments.length > 0 && (
                  <div className="mt-3 space-y-2">
                    {post.top_comments.slice(0, 4).map((c, idx) => (
                      <div
                        key={idx}
                        className="rounded-xl border border-line bg-subtle/65 px-3 py-2.5 text-xs leading-relaxed text-ink-2"
                      >
                        <div className="mb-1 flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            {c.stance && (
                              <span
                                className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${
                                  STANCE_META[c.stance] || STANCE_META["社区观点"]
                                }`}
                              >
                                {c.stance}
                              </span>
                            )}
                            <span className="font-semibold text-ink">@{c.author}</span>
                          </div>
                          {c.replies ? (
                            <span className="font-mono-num text-[10px] text-ink-3">{c.replies} 回复</span>
                          ) : null}
                        </div>
                        <p className="text-ink">{c.text_zh || c.text}</p>
                      </div>
                    ))}
                  </div>
                )}

                {/* Auto-linked News Events */}
                {post.related_events.length > 0 && (
                  <div className="mt-3 space-y-1 rounded-xl border border-accent/25 bg-accent-soft/60 p-2.5">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-accent-fg">
                      关联站内热点事件
                    </div>
                    {post.related_events.map((ev) => {
                      const cred = CREDIBILITY_META[ev.credibility_status] || CREDIBILITY_META.unverified;
                      return (
                        <Link
                          key={ev.id}
                          href={`/events/${ev.id}`}
                          className="flex items-center justify-between gap-2 text-xs font-medium text-ink hover:text-accent-fg"
                        >
                          <span className="truncate">{ev.title}</span>
                          <span className="shrink-0 text-[10px] text-ink-3">{cred.label} →</span>
                        </Link>
                      );
                    })}
                  </div>
                )}
              </div>

              <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2.5">
                <div className="flex flex-wrap gap-1.5">
                  {post.entities.slice(0, 4).map((ent) => (
                    <Link
                      key={ent}
                      href={`/entities/${encodeURIComponent(ent)}`}
                      className="rounded-md bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink-2 hover:bg-accent-soft hover:text-accent-fg"
                    >
                      {ent}
                    </Link>
                  ))}
                </div>

                <div className="flex items-center gap-3 text-xs font-medium">
                  {post.event_id && (
                    <>
                      <Link
                        href={`/studio?event=${encodeURIComponent(post.event_id)}&skill=x-growth-content-engine`}
                        className="inline-flex items-center gap-1 rounded-lg border border-accent/35 bg-accent-soft px-2 py-0.5 font-semibold text-accent-fg transition hover:bg-accent hover:text-white"
                      >
                        <PenTool className="h-3 w-3" />
                        借观点写帖
                      </Link>
                      <Link
                        href={`/events/${post.event_id}`}
                        className="inline-flex items-center gap-1 font-semibold text-ink-2 hover:text-accent-fg"
                      >
                        深度精读 →
                      </Link>
                    </>
                  )}
                  {post.discussion_url && post.discussion_url !== post.canonical_url && (
                    <a
                      href={post.discussion_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-amber-700 hover:underline dark:text-amber-300"
                    >
                      查看原讨论区
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </a>
                  )}
                  <a
                    href={post.canonical_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-accent-fg hover:underline"
                  >
                    阅读原文
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </a>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
