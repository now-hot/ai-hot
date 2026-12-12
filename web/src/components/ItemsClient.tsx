"use client";

import { useState } from "react";
import { ArrowUpRight, Search } from "lucide-react";
import { apiFetch, CATEGORY_LABELS, ROLE_LABELS, formatRelativeTime } from "@/lib/api";
import type { RawItem } from "@/lib/types";

export function ItemsClient({ initialItems }: { initialItems: RawItem[] }) {
  const [items, setItems] = useState<RawItem[]>(initialItems);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [loading, setLoading] = useState(false);

  async function searchItems(nextQ = q, nextCat = category) {
    setLoading(true);
    try {
      const params = new URLSearchParams({ limit: "80" });
      if (nextQ.trim()) params.set("q", nextQ.trim());
      if (nextCat) params.set("category", nextCat);
      const res = await apiFetch(`/api/items?${params.toString()}`, { cache: "no-store" });
      if (res.ok) setItems(await res.json());
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-ink">实时原始资讯流</h1>
          <p className="text-xs text-ink-2">未经 AI 改写的全部多渠道采集记录，附发布时间与系统首次发现时间</p>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void searchItems();
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-ink-3" />
            <input
              type="text"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="筛选关键词..."
              className="rounded-xl border border-line bg-surface py-1.5 pl-8 pr-3 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:outline-none"
            />
          </div>
          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              void searchItems(q, e.target.value);
            }}
            className="rounded-xl border border-line bg-surface px-2.5 py-1.5 text-xs text-ink focus:outline-none"
          >
            <option value="">全部分类</option>
            {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </form>
      </div>

      {loading ? (
        <div className="h-64 animate-pulse rounded-2xl border border-line bg-surface" />
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line-strong bg-surface p-10 text-center text-xs text-ink-3">
          暂无采集记录，请前往「今日雷达」或「信源主题包」触发抓取。
        </div>
      ) : (
        <div className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface shadow-card">
          {items.map((item) => (
            <div key={item.id} className="p-4 transition hover:bg-surface-hover">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded px-1.5 py-0.5 font-semibold ${
                      item.content_kind === "discourse"
                        ? "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300"
                        : "bg-accent-soft text-accent-fg"
                    }`}
                  >
                    {ROLE_LABELS[item.credibility_tier] || item.credibility_tier}
                  </span>
                  <span className="font-semibold text-ink">{item.source_name}</span>
                  <span className="rounded border border-line bg-subtle px-1.5 py-0.5 text-ink-2">
                    {CATEGORY_LABELS[item.category] || item.category}
                  </span>
                </div>
                <span className="font-mono-num">
                  发布 {formatRelativeTime(item.published_at)} · 入库 {formatRelativeTime(item.first_seen_at)}
                </span>
              </div>

              <a
                href={item.canonical_url}
                target="_blank"
                rel="noreferrer"
                className="mt-1.5 inline-flex items-center gap-1 text-sm font-semibold text-ink hover:text-accent-fg"
              >
                {item.title_zh || item.title}
                <ArrowUpRight className="h-3.5 w-3.5 shrink-0" />
              </a>
              {item.title_zh && item.title_zh !== item.title && (
                <p className="text-[11px] text-ink-3">{item.title}</p>
              )}

              {(item.excerpt_zh || item.excerpt) && (
                <p className="mt-1 line-clamp-2 text-xs text-ink-2">{item.excerpt_zh || item.excerpt}</p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
