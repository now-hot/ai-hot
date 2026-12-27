"use client";

import { PageLink as Link } from "@/components/PageNavigation";
import { ShareEventControl } from "@/components/ShareEventControl";
import { ArrowUpRight, Bookmark, Check, Flame, Layers, MessageSquareText, Sparkles } from "lucide-react";
import { CATEGORY_LABELS, CREDIBILITY_META, PUBLIC_SITE, formatRelativeTime, importanceStars } from "@/lib/api";
import { saveReadingState, useReadingState } from "@/lib/reading";
import type { EventCard } from "@/lib/types";

export function EventCardItem({
  event,
  compact = false,
  onSelectEntity,
  onToggleState,
}: {
  event: EventCard;
  compact?: boolean;
  onSelectEntity?: (entity: string) => void;
  onToggleState?: (eventId: string, patch: { bookmarked?: boolean; is_read?: boolean }) => void;
}) {
  const cred = CREDIBILITY_META[event.credibility_status] || CREDIBILITY_META.unverified;
  const catLabel = CATEGORY_LABELS[event.category] || event.category;
  const displayTitle = event.title_zh || event.title;
  const rawSummary = (event.summary_zh || event.summary || "").trim();
  const displaySummary =
    rawSummary && rawSummary.toLowerCase() !== displayTitle.trim().toLowerCase() && rawSummary.toLowerCase() !== event.title.trim().toLowerCase()
      ? rawSummary
      : "";
  const isDiscourse = event.content_kind === "discourse";
  const flags = useReadingState().get(event.id);
  const bookmarked = PUBLIC_SITE ? !!flags?.bookmarked : event.bookmarked;
  const isRead = PUBLIC_SITE ? !!flags?.is_read : event.is_read;
  function toggle(patch: { bookmarked?: boolean; is_read?: boolean }) {
    if (PUBLIC_SITE) saveReadingState(event, patch);
    else onToggleState?.(event.id, patch);
  }

  return (
    <article
      className={`group rounded-2xl border border-line bg-surface p-4 shadow-card transition hover:border-line-strong hover:shadow-elevated ${
        isRead && !compact ? "opacity-80" : ""
      }`}
    >
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium ${cred.badgeClass}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
            {cred.label}
          </span>
          {isDiscourse && (
            <span className="inline-flex items-center gap-1 rounded-md border border-amber-300/80 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:border-amber-500/35 dark:bg-amber-500/15 dark:text-amber-300">
              <MessageSquareText className="h-3 w-3" />
              观点帖
            </span>
          )}
          <span className="rounded-md border border-line bg-subtle px-2 py-0.5 text-[11px] text-ink-2">
            {catLabel}
          </span>
          {event.ai_analysis_json && (
            <span className="inline-flex items-center gap-1 rounded-md border border-violet-300/80 bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-700 dark:border-violet-500/30 dark:bg-violet-500/15 dark:text-violet-300">
              <Sparkles className="h-3 w-3" />
              多视角 AI 已读
            </span>
          )}
        </div>

        <div className="font-mono-num flex items-center gap-2 text-[11px] text-ink-3">
          <span
            title={`重要度 ${Math.round(event.importance_score)}/100`}
            className="tracking-tight text-amber-500 dark:text-amber-400"
          >
            {importanceStars(event.importance_score)}
          </span>
          <span
            title="当前热度"
            className="inline-flex items-center gap-0.5 text-amber-600 dark:text-amber-300"
          >
            <Flame className="h-3 w-3" />
            {Math.round(event.heat_score)}
          </span>
          <span>{formatRelativeTime(event.last_activity_at)}</span>

          {(PUBLIC_SITE || onToggleState) && !compact && (
            <div className="ml-1 flex items-center gap-1">
              <button
                type="button"
                onClick={() => toggle({ bookmarked: !bookmarked })}
                title={bookmarked ? "取消收藏" : "收藏 / 标记深读"}
                aria-pressed={bookmarked}
                className={`rounded-md p-1 transition ${
                  bookmarked
                    ? "bg-amber-100 text-amber-700 dark:bg-amber-500/20 dark:text-amber-300"
                    : "text-ink-3 hover:bg-subtle hover:text-ink"
                }`}
              >
                <Bookmark className={`h-3.5 w-3.5 ${bookmarked ? "fill-current" : ""}`} />
              </button>
              <button
                type="button"
                onClick={() => toggle({ is_read: !isRead })}
                aria-pressed={isRead}
                title={isRead ? "标为未读" : "标为已读"}
                className={`rounded-md p-1 transition ${
                  isRead
                    ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300"
                    : "text-ink-3 hover:bg-subtle hover:text-ink"
                }`}
              >
                <Check className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </div>
      </div>

      <Link href={`/events/${event.id}`} className="block">
        <h3
          className={`font-semibold leading-snug text-ink transition-colors group-hover:text-accent-fg ${
            compact ? "text-sm" : "text-[16px]"
          }`}
        >
          {displayTitle}
        </h3>
        {event.title_zh && event.title_zh !== event.title && !compact && (
          <p className="mt-0.5 text-xs text-ink-3">{event.title}</p>
        )}
      </Link>

      {displaySummary && (
        <p className={`mt-2 leading-relaxed text-ink-2 ${compact ? "line-clamp-2 text-xs" : "line-clamp-3 text-sm"}`}>
          {displaySummary}
        </p>
      )}

      {event.ai_analysis_json?.core_change && !compact && (
        <div className="mt-2.5 rounded-xl border border-violet-200 bg-violet-50/70 px-3 py-2 text-xs text-violet-900 dark:border-violet-500/25 dark:bg-violet-500/10 dark:text-violet-200">
          <span className="mr-1.5 font-semibold text-violet-700 dark:text-violet-300">AI 核心变化:</span>
          {event.ai_analysis_json.core_change}
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {(event.entities_json || []).slice(0, 5).map((ent) =>
            onSelectEntity ? (
              <button
                key={ent}
                type="button"
                onClick={() => onSelectEntity(ent)}
                className="rounded-md bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink-2 transition hover:bg-accent-soft hover:text-accent-fg"
              >
                {ent}
              </button>
            ) : (
              <Link
                key={ent}
                href={`/entities/${encodeURIComponent(ent)}`}
                className="rounded-md bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink-2 transition hover:bg-accent-soft hover:text-accent-fg"
              >
                {ent}
              </Link>
            )
          )}
        </div>

        <div className="flex items-center gap-3 text-[11px] text-ink-3">
          {!compact && <ShareEventControl event={event} compact />}
          <span className="inline-flex items-center gap-1">
            <Layers className="h-3 w-3" />
            {event.source_count} 源 · {event.item_count} 条
          </span>
          {event.primary_url && (
            <a
              href={event.primary_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 font-medium text-ink-2 hover:text-accent-fg"
            >
              原文
              <ArrowUpRight className="h-3 w-3" />
            </a>
          )}
        </div>
      </div>
    </article>
  );
}
