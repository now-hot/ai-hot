"use client";

import { useEffect, useRef, useState } from "react";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  ArrowRight,
  BookOpen,
  Clock,
  Newspaper,
  PenLine,
  Search,
  Sparkles,
  Zap,
} from "lucide-react";
import { CATEGORY_LABELS, CREDIBILITY_META, apiFetch, formatRelativeTime } from "@/lib/api";
import type { DeepInsightListResponse } from "@/lib/types";

export function InsightsListClient({
  initialData,
  initialCategory = "",
  initialQuery = "",
}: {
  initialData: DeepInsightListResponse | null;
  initialCategory?: string;
  initialQuery?: string;
}) {
  const [data, setData] = useState<DeepInsightListResponse | null>(initialData);
  const [category, setCategory] = useState(initialCategory);
  const [q, setQ] = useState(initialQuery);
  const [loading, setLoading] = useState(false);

  const params = new URLSearchParams({ limit: "24", days: "21" });
  if (category) params.set("category", category);
  if (q.trim()) params.set("q", q.trim());
  const queryKey = params.toString();
  const initialRef = useRef(queryKey);

  useEffect(() => {
    if (initialData && initialRef.current === queryKey) return;
    const controller = new AbortController();
    setLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const res = await apiFetch(`/api/insights?${queryKey}`, {
          cache: "no-store",
          signal: controller.signal,
        });
        if (res.ok && !controller.signal.aborted) {
          setData(await res.json());
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, q.trim() ? 220 : 0);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [queryKey]);

  const items = data?.items ?? [];

  return (
    <div className="space-y-5">
      <header className="page-panel p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="section-title">
              <BookOpen className="h-5 w-5 text-teal-600 dark:text-teal-400" />
              深度解读
            </h1>
            <p className="mt-1 text-xs leading-5 text-ink-2 sm:text-[13px]">
              打通「一手速递 → 多源核查 → 五段式完整长文 → 发帖工坊编辑发布」，所有数字与引语严格锚定原始出处。
            </p>
          </div>

          <label className="relative w-full sm:w-72">
            <Search size={15} className="pointer-events-none absolute left-3 top-2.5 text-ink-3" />
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="搜索解读主题、公司或模型…"
              className="h-9 w-full rounded-lg border border-line-strong bg-surface pl-9 pr-3 text-xs text-ink placeholder:text-ink-3"
            />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap gap-1.5 border-t border-line pt-3.5 text-xs">
          <button
            type="button"
            aria-pressed={category === ""}
            onClick={() => setCategory("")}
            className={`rounded-full border px-3 py-1 font-medium transition ${
              category === ""
                ? "border-accent bg-accent text-white font-semibold"
                : "border-line bg-subtle text-ink-2 hover:text-ink"
            }`}
          >
            全部专题
          </button>
          {Object.entries(CATEGORY_LABELS).map(([k, label]) => (
            <button
              key={k}
              type="button"
              aria-pressed={category === k}
              onClick={() => setCategory(category === k ? "" : k)}
              className={`rounded-full border px-3 py-1 font-medium transition ${
                category === k
                  ? "border-accent bg-accent text-white font-semibold"
                  : "border-line bg-subtle text-ink-2 hover:border-line-strong hover:text-ink"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </header>

      {items.length === 0 ? (
        <div className="page-panel py-16 text-center text-sm text-ink-3">
          {loading ? "正在加载深度解读文章…" : "当前筛选条件下暂无深度解读文章。"}
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {items.map((card) => {
            const cred = CREDIBILITY_META[card.credibility_status] || CREDIBILITY_META.unverified;
            return (
              <article
                key={card.event_id}
                className="page-panel flex flex-col justify-between p-5 transition hover:border-line-strong"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className={`rounded border px-2 py-0.5 font-medium ${cred.badgeClass}`}>
                      {cred.label}
                    </span>
                    <span className="rounded bg-subtle px-2 py-0.5 text-ink-2">
                      {card.category_label}
                    </span>
                    {card.mode === "ai_article" && (
                      <span className="inline-flex items-center gap-0.5 rounded border border-accent/30 bg-accent-soft px-2 py-0.5 font-semibold text-accent-fg">
                        <Sparkles size={11} />
                        AI 精撰长文
                      </span>
                    )}
                    {card.in_daily_brief && (
                      <Link
                        href="/digest"
                        className="inline-flex items-center gap-1 rounded border border-amber-500/35 bg-amber-500/10 px-2 py-0.5 font-semibold text-amber-800 dark:text-amber-300"
                      >
                        <Newspaper size={11} />
                        入选日报
                      </Link>
                    )}
                    <span className="ml-auto inline-flex items-center gap-1 text-ink-3">
                      <Clock size={12} />约 {card.reading_minutes} 分钟
                    </span>
                  </div>

                  <h2 className="mt-3 font-editorial text-lg font-bold leading-snug text-ink sm:text-xl">
                    <Link href={`/insights/${card.event_id}`} className="hover:text-accent-fg">
                      {card.title}
                    </Link>
                  </h2>

                  <p className="mt-2 line-clamp-3 text-sm leading-6 text-ink-2">{card.subtitle}</p>

                  {card.key_numbers.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {card.key_numbers.slice(0, 4).map((sig) => (
                        <span
                          key={sig}
                          className="rounded border border-line bg-subtle px-2 py-0.5 font-mono-num text-[11px] font-semibold text-ink-2"
                        >
                          {sig}
                        </span>
                      ))}
                    </div>
                  )}

                  {card.toc.length > 0 && (
                    <div className="mt-3.5 rounded-lg bg-subtle/70 p-2.5 text-xs text-ink-2">
                      <div className="mb-1 font-semibold text-ink-3">章节提纲：</div>
                      <div className="flex flex-wrap gap-x-3 gap-y-1">
                        {card.toc.map((sec, idx) => (
                          <span key={sec.id}>
                            {idx + 1}. {sec.heading}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                <footer className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-ink-3">
                  <div className="flex flex-wrap items-center gap-3">
                    <span>{card.source_count} 个核查信源</span>
                    {card.express_count > 0 && (
                      <span className="inline-flex items-center gap-1 text-accent-fg">
                        <Zap size={12} />
                        {card.express_count} 条一手速递
                      </span>
                    )}
                    <span>{formatRelativeTime(card.last_activity_at)}</span>
                  </div>

                  <div className="flex items-center gap-3 font-semibold">
                    <Link
                      href={`/studio?event=${encodeURIComponent(card.event_id)}&skill=wechat-deep-article`}
                      className="inline-flex items-center gap-1 text-ink-2 hover:text-accent-fg"
                    >
                      <PenLine size={13} />
                      去工坊二创
                    </Link>
                    <Link
                      href={`/insights/${card.event_id}`}
                      className="inline-flex items-center gap-1 text-accent-fg hover:underline"
                    >
                      阅读全文 <ArrowRight size={13} />
                    </Link>
                  </div>
                </footer>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
