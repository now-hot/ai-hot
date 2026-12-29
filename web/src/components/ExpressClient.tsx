"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import {
  ArrowUpRight,
  BookmarkPlus,
  Check,
  ChevronDown,
  Copy,
  Eye,
  Flame,
  Heart,
  Languages,
  Layers3,
  Link2,
  LoaderCircle,
  MessageCircle,
  Newspaper,
  Plug,
  Plus,
  RefreshCw,
  Repeat2,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Star,
  Upload,
  UserPlus,
  Users,
  Wand2,
  X,
  Zap,
} from "lucide-react";
import { AuthorAvatar } from "@/components/AuthorAvatar";
import { usePersonalAI } from "@/components/PersonalAI";
import { QuickRemixDrawer, type RemixPlatformKey } from "@/components/QuickRemixDrawer";
import { WritingPreview } from "@/components/WritingPreview";
import {
  ADMIN_BASE,
  PUBLIC_SITE,
  apiFetch,
  formatCompactNumber,
  formatRelativeTime,
} from "@/lib/api";
import { clearClientCache, fetchJsonCached, seedCachedJson } from "@/lib/clientCache";
import { saveStudioBriefSnapshot, type StudioBriefGeneratedDraft } from "@/lib/eventDraftBundle";
import type {
  ExpressAskResponse,
  ExpressPostItem,
  ExpressResponse,
  MonitoredAccountItem,
  MonitoredAccountsResponse,
} from "@/lib/types";

const FOLLOWS_KEY = "aihot.express.follows.v1";
const BASKET_KEY = "aihot.express.basket.v1";
const PAGE_BATCH = 30;

const ROLE_TABS = [
  { key: "all", label: "全部" },
  { key: "company", label: "公司" },
  { key: "founder", label: "创始人" },
  { key: "researcher", label: "研究员" },
  { key: "developer", label: "开发者" },
  { key: "blogger", label: "博主" },
  { key: "investor", label: "投资人" },
  { key: "cn_creator", label: "中文创作者" },
] as const;

const EXPRESS_CATEGORIES = [
  { key: "opinion", label: "观点访谈" },
  { key: "research_eval", label: "研究评测" },
  { key: "product_launch", label: "产品发布" },
  { key: "tutorial", label: "实操教程" },
  { key: "safety_policy", label: "安全监管" },
  { key: "new_model", label: "新模型" },
  { key: "business", label: "商业动态" },
  { key: "enterprise", label: "企业落地" },
  { key: "funding", label: "创业投资" },
  { key: "compute_chip", label: "算力芯片" },
] as const;

const ROLE_BADGE_STYLE: Record<string, string> = {
  company: "border-emerald-600/25 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
  founder: "border-indigo-600/25 bg-indigo-500/10 text-indigo-800 dark:text-indigo-300",
  researcher: "border-teal-600/25 bg-teal-500/10 text-teal-800 dark:text-teal-300",
  developer: "border-sky-600/25 bg-sky-500/10 text-sky-800 dark:text-sky-300",
  blogger: "border-amber-600/25 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  investor: "border-purple-600/25 bg-purple-500/10 text-purple-800 dark:text-purple-300",
  cn_creator: "border-rose-600/25 bg-rose-500/10 text-rose-800 dark:text-rose-300",
};

const PLATFORM_LABELS: Record<string, string> = {
  x: "X 原帖",
  bluesky: "Bluesky",
  official: "官方公告",
  github: "GitHub 发布",
  blog: "一手专栏",
};

function matchesPostQuery(post: ExpressPostItem, needle: string): boolean {
  if (!needle) return true;
  const nl = needle.toLowerCase();
  if (
    post.author_handle.toLowerCase().includes(nl) ||
    post.author_name.toLowerCase().includes(nl) ||
    post.author_org.toLowerCase().includes(nl) ||
    post.original_text.toLowerCase().includes(nl) ||
    post.translated_text.toLowerCase().includes(nl)
  ) {
    return true;
  }
  if (post.entities.some((e) => e.toLowerCase().includes(nl))) return true;
  if (post.tags.some((t) => t.toLowerCase().includes(nl))) return true;
  if (
    post.propagations.some(
      (pr) =>
        pr.account_handle.toLowerCase().includes(nl) || pr.account_name.toLowerCase().includes(nl)
    )
  ) {
    return true;
  }
  return false;
}

function ExpressCard({
  post,
  displayTime,
  followed,
  inBasket,
  onToggleFollow,
  onFilterAuthor,
  onFilterCategory,
  onQuickRemix,
  onToggleBasket,
}: {
  post: ExpressPostItem;
  displayTime: number;
  followed: boolean;
  inBasket: boolean;
  onToggleFollow: (handle: string) => void;
  onFilterAuthor: (handle: string) => void;
  onFilterCategory: (cat: string) => void;
  onQuickRemix: (posts: ExpressPostItem[], platform?: RemixPlatformKey) => void;
  onToggleBasket: (post: ExpressPostItem) => void;
}) {
  const [showOriginal, setShowOriginal] = useState(false);
  const [expandedText, setExpandedText] = useState(false);
  const [showPropagation, setShowPropagation] = useState(false);
  const [copiedCard, setCopiedCard] = useState(false);

  const zhText = (post.translated_text || post.original_text || "").trim();
  // X-style folding: clamp body to a few lines and offer 「显示更多」 only when it actually overflows.
  const bodyRef = useRef<HTMLParagraphElement>(null);
  const [overflowing, setOverflowing] = useState(false);
  useEffect(() => {
    const el = bodyRef.current;
    if (!el || expandedText) return;
    const check = () => setOverflowing(el.scrollHeight - el.clientHeight > 2);
    check();
    const ro = new ResizeObserver(check);
    ro.observe(el);
    return () => ro.disconnect();
  }, [zhText, expandedText]);
  const [quoteExpanded, setQuoteExpanded] = useState(false);
  const mediaCount = post.media.length;
  const hasVideo = post.media.some((m) => m.type === "video");
  const reposters = post.reposted_by || [];

  async function copyDispatch() {
    const text = `${post.author_name} (@${post.author_handle}):\n${zhText}\n\n来源：${post.canonical_url}`;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedCard(true);
      window.setTimeout(() => setCopiedCard(false), 1800);
    } catch {
      window.prompt("请手动复制速递", text);
    }
  }

  return (
    <article
      id={`express-${post.post_id}`}
      className="page-panel min-w-0 p-4 transition-colors hover:border-line-strong sm:p-5"
    >
      {/* Multi-account merged propagation banner */}
      {reposters.length > 0 && !post.forced_reposter && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-accent/20 bg-accent-soft/55 px-3 py-1.5 text-xs text-ink-2">
          <span className="inline-flex flex-wrap items-center gap-1.5 font-medium text-accent-fg">
            <Repeat2 size={14} className="shrink-0" />
            <span>
              {reposters
                .slice(0, 3)
                .map((r) => r.account_name)
                .join("、")}
              {reposters.length > 3 ? ` 等 ${reposters.length} 位关注账号` : `（${reposters.length} 位监测账号）`}
              转发 · 传播中
            </span>
          </span>
          <button
            type="button"
            onClick={() => setShowPropagation((v) => !v)}
            className="text-xs font-semibold text-accent-fg hover:underline"
          >
            {showPropagation ? "收起传播详情" : "查看传播详情"}
          </button>
        </div>
      )}

      {/* Unmerged single reposter banner when merge_reposts=false */}
      {post.forced_reposter && post.forced_reposter.action_type !== "post" && (
        <div className="mb-2.5 flex items-center gap-1.5 text-xs font-medium text-ink-3">
          <Repeat2 size={13} className="text-accent-fg" />
          <span>
            {post.forced_reposter.account_name} (@{post.forced_reposter.account_handle}) 转发于{" "}
            {formatRelativeTime(post.forced_reposter.acted_at, displayTime)}
          </span>
        </div>
      )}

      {showPropagation && reposters.length > 0 && (
        <div className="mb-3.5 space-y-1.5 rounded-lg border border-line bg-subtle p-3 text-xs">
          <div className="font-semibold text-ink">监测账号传播轨迹（已自动合并去重，仅翻译一次原帖）</div>
          {post.propagations.map((pr, idx) => (
            <div key={`${pr.account_handle}-${idx}`} className="flex flex-wrap items-center gap-2 text-ink-2">
              <button
                type="button"
                onClick={() => onFilterAuthor(pr.account_handle)}
                className="font-semibold text-ink hover:text-accent-fg"
              >
                {pr.account_name} (@{pr.account_handle})
              </button>
              <span className="rounded border border-line bg-surface px-1.5 py-0.5 text-[11px] text-ink-3">
                {pr.account_role_label}
              </span>
              <span className="text-ink-3">
                {pr.action_type === "repost" ? "转发" : pr.action_type === "quote" ? "引用点评" : "原始发布"} ·{" "}
                {formatRelativeTime(pr.acted_at, displayTime)}
              </span>
              {pr.comment_text_zh && (
                <span className="basis-full border-l-2 border-accent pl-2 text-ink-2">{pr.comment_text_zh}</span>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Author header */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <AuthorAvatar src={post.author_avatar} name={post.author_name || post.author_handle} size="md" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => onFilterAuthor(post.author_handle)}
                className="truncate text-[15px] font-bold text-ink hover:text-accent-fg"
              >
                {post.author_name}
              </button>
              <span
                className={`rounded border px-1.5 py-0.5 text-[11px] font-medium ${
                  ROLE_BADGE_STYLE[post.author_role] || ROLE_BADGE_STYLE.blogger
                }`}
              >
                {post.author_role_label}
              </span>
              {post.is_official && (
                <span className="inline-flex items-center gap-0.5 rounded border border-emerald-600/30 bg-emerald-500/10 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-800 dark:text-emerald-300">
                  <ShieldCheck size={11} />
                  官方
                </span>
              )}
              <span suppressHydrationWarning className="text-xs text-ink-3">
                · {formatRelativeTime(post.published_at, displayTime)}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-ink-3">
              <button
                type="button"
                onClick={() => onFilterAuthor(post.author_handle)}
                className="hover:text-accent-fg"
              >
                @{post.author_handle}
              </button>
              {post.author_org && <span>· {post.author_org}</span>}
              <span className="rounded bg-subtle px-1.5 py-0.5 text-[11px]">
                {PLATFORM_LABELS[post.platform] || post.platform}
              </span>
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={() => onToggleFollow(post.author_handle)}
          aria-pressed={followed}
          title={followed ? "取消关注该作者" : "加入我的关注"}
          className={`inline-flex h-8 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition-colors ${
            followed
              ? "border-accent bg-accent-soft text-accent-fg"
              : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink"
          }`}
        >
          <Star size={13} className={followed ? "fill-current" : ""} />
          <span className="hidden sm:inline">{followed ? "已关注" : "关注"}</span>
        </button>
      </div>

      {/* Translated body */}
      <div className="mt-3.5 space-y-2.5">
        <p
          ref={bodyRef}
          className={`whitespace-pre-line break-words text-[15px] leading-[1.75] text-ink [overflow-wrap:anywhere] ${
            expandedText ? "" : "line-clamp-[8]"
          }`}
        >
          {zhText}
        </p>
        {(overflowing || expandedText) && (
          <button
            type="button"
            onClick={() => setExpandedText((v) => !v)}
            className="text-[13px] font-medium text-accent-fg hover:underline"
          >
            {expandedText ? "收起" : "显示更多"}
          </button>
        )}

        {/* Inline English original expansion */}
        {showOriginal && post.has_distinct_original && (
          <div className="rounded-lg border border-line bg-subtle p-3.5 text-[13.5px] leading-7 text-ink-2">
            <div className="mb-1 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-ink-3">
              <span>Original Text · 原始英文内容</span>
              <button type="button" onClick={() => setShowOriginal(false)} className="hover:text-ink">
                收起
              </button>
            </div>
            <p className="whitespace-pre-line">{post.original_text}</p>
          </div>
        )}
      </div>

      {/* Text-first feed: media is not rendered, only a one-line hint linking to the original post */}
      {mediaCount > 0 && (
        <a
          href={post.canonical_url}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-2 inline-flex items-center gap-1 text-xs text-ink-3 hover:text-accent-fg"
        >
          {hasVideo ? "原帖含视频" : `原帖含 ${mediaCount} 张图`} · 去原帖查看
          <ArrowUpRight size={12} />
        </a>
      )}

      {/* Quoted original post */}
      {post.quoted_post && (
        <div className="mt-3 rounded-xl border border-line bg-subtle/75 p-3.5 text-[13.5px] leading-relaxed text-ink-2">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-ink">
              引用 {post.quoted_post.author_name} (@{post.quoted_post.author_handle})
            </span>
            {post.quoted_post.url && (
              <a
                href={post.quoted_post.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-0.5 text-ink-3 hover:text-accent-fg"
              >
                原引帖 <ArrowUpRight size={12} />
              </a>
            )}
          </div>
          <p className={`whitespace-pre-line [overflow-wrap:anywhere] ${quoteExpanded ? "" : "line-clamp-4"}`}>
            {showOriginal
              ? post.quoted_post.text
              : post.quoted_post.text_zh || post.quoted_post.text}
          </p>
          {(post.quoted_post.text_zh || post.quoted_post.text).length > 140 && (
            <button
              type="button"
              onClick={() => setQuoteExpanded((v) => !v)}
              className="mt-1 text-xs font-medium text-accent-fg hover:underline"
            >
              {quoteExpanded ? "收起" : "显示更多"}
            </button>
          )}
        </div>
      )}

      {/* Taxonomy & Three-Stage Linkage Badges (Express <-> Brief <-> Deep Read) */}
      <div className="mt-3.5 flex flex-wrap items-center gap-2 text-xs">
        <button
          type="button"
          onClick={() => onFilterCategory(post.express_category)}
          className="rounded-md border border-line bg-subtle px-2 py-0.5 font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
        >
          #{post.express_category_label}
        </button>

        {post.is_viral && post.viral_reason && (
          <span className="inline-flex items-center gap-1 rounded-md border border-orange-500/30 bg-orange-500/10 px-2 py-0.5 font-semibold text-orange-700 dark:text-orange-300">
            <Flame size={11} />
            {post.viral_reason}
          </span>
        )}

        {post.in_daily_brief && (
          <Link
            href="/digest"
            className="inline-flex items-center gap-1 rounded-md border border-amber-500/35 bg-amber-500/10 px-2 py-0.5 font-semibold text-amber-800 hover:brightness-95 dark:text-amber-300"
          >
            <Newspaper size={12} />
            已入选日报
          </Link>
        )}

        {post.event_id && (
          <Link
            href={`/events/${post.event_id}`}
            className="inline-flex items-center gap-1 rounded-md border border-line bg-subtle px-2 py-0.5 font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
            title={post.event_title || "查看关联事件"}
          >
            关联事件
          </Link>
        )}

        {post.entities.slice(0, 4).map((ent) => (
          <Link
            key={ent}
            href={`/entities/${encodeURIComponent(ent)}`}
            className="text-ink-3 hover:text-accent-fg"
          >
            #{ent}
          </Link>
        ))}
      </div>

      {/* Metrics + Source check + 1-Click Creation Footer */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3 text-xs text-ink-3">
        <div className="flex flex-wrap items-center gap-3.5 tabular-nums">
          {post.metrics.reposts != null && (
            <span className="inline-flex items-center gap-1" title="转发数">
              <Repeat2 size={13} />
              {formatCompactNumber(post.metrics.reposts)}
            </span>
          )}
          {post.metrics.likes != null && (
            <span className="inline-flex items-center gap-1" title="喜欢数">
              <Heart size={13} />
              {formatCompactNumber(post.metrics.likes)}
            </span>
          )}
          {post.metrics.replies != null && (
            <span className="inline-flex items-center gap-1" title="评论/回复数">
              <MessageCircle size={13} />
              {formatCompactNumber(post.metrics.replies)}
            </span>
          )}
          {post.metrics.views != null && post.metrics.views > 0 && (
            <span className="inline-flex items-center gap-1" title="浏览/曝光">
              <Eye size={13} />
              {formatCompactNumber(post.metrics.views)}
            </span>
          )}

          {post.has_distinct_original && (
            <button
              type="button"
              onClick={() => setShowOriginal((v) => !v)}
              aria-pressed={showOriginal}
              className="inline-flex items-center gap-1 font-medium text-ink-2 hover:text-accent-fg"
            >
              <Languages size={13} />
              {showOriginal ? "收起原文" : "看原文"}
            </button>
          )}
          <a
            href={post.canonical_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-0.5 font-medium text-ink-2 hover:text-accent-fg"
          >
            {post.platform === "x" ? "看原推" : "看原帖"}
            <ArrowUpRight size={13} />
          </a>
        </div>

        {/* Streamlined 3-Action Creation Footer: Copy · Topic Basket · 1-Click Remix */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => void copyDispatch()}
            className="inline-flex h-7 items-center gap-1 rounded-md border border-line bg-surface px-2 text-xs font-medium text-ink-2 transition hover:border-line-strong hover:text-ink"
            title="复制中文速递与原帖链接"
          >
            {copiedCard ? <Check size={12} className="text-emerald-600" /> : <Copy size={12} />}
            {copiedCard ? "已复制" : "复制"}
          </button>
          <button
            type="button"
            onClick={() => onToggleBasket(post)}
            aria-pressed={inBasket}
            title="加入个人选题库，支持多条速递合并二创"
            className={`inline-flex h-7 items-center gap-1 rounded-md border px-2 text-xs font-medium transition ${
              inBasket
                ? "border-accent bg-accent-soft text-accent-fg"
                : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink"
            }`}
          >
            {inBasket ? <Check size={12} /> : <BookmarkPlus size={12} />}
            {inBasket ? "已入选题" : "+ 选题"}
          </button>
          <button
            type="button"
            onClick={() => onQuickRemix([post], "x_thread")}
            className="inline-flex h-7 items-center gap-1 rounded-md border border-accent/50 bg-accent-soft px-2.5 text-xs font-semibold text-accent-fg transition hover:bg-accent hover:text-white"
            title="选择平台（X 串帖 / 单帖 / 小红书 / 公众号），一键复制二创提示词、AI 直出或带入工坊"
          >
            <Wand2 size={12} />
            一键二创
          </button>
        </div>
      </div>
    </article>
  );
}

export function ExpressClient({
  initialData,
  initialAccounts,
  initialDate = "today",
  initialRole = "all",
  initialCategory = "",
  initialQuery = "",
  initialHandle = "",
  initialPostId = "",
  initialTime,
}: {
  initialData: ExpressResponse | null;
  initialAccounts: MonitoredAccountsResponse | null;
  initialDate?: string;
  initialRole?: string;
  initialCategory?: string;
  initialQuery?: string;
  initialHandle?: string;
  initialPostId?: string;
  initialTime?: number;
}) {
  const { push } = usePageNavigation();
  const personalAI = usePersonalAI();

  const [displayTime, setDisplayTime] = useState(
    () => initialTime ?? ((initialData?.as_of ? Date.parse(initialData.as_of) : 0) || Date.now())
  );
  useEffect(() => {
    const timer = window.setInterval(() => setDisplayTime(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const [data, setData] = useState<ExpressResponse | null>(initialData);
  const [accountsData, setAccountsData] = useState<MonitoredAccountsResponse | null>(initialAccounts);
  const [dateMode, setDateMode] = useState<string>(initialDate);
  const [customDate, setCustomDate] = useState<string>(
    /^\d{4}-\d{2}-\d{2}$/.test(initialDate) ? initialDate : ""
  );
  const [sort, setSort] = useState<"latest" | "hot" | "rising">("latest");
  const [role, setRole] = useState<string>(initialRole);
  const [onlyFollowed, setOnlyFollowed] = useState(false);
  const [category, setCategory] = useState<string>(initialCategory);
  const [authorFilter, setAuthorFilter] = useState<string>(initialHandle);
  const [inputValue, setInputValue] = useState<string>(initialQuery);
  const [searchFocused, setSearchFocused] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(
    Boolean(initialCategory || /^\d{4}-\d{2}-\d{2}$/.test(initialDate))
  );

  const [aiOnly, setAiOnly] = useState(true);
  const [mergeReposts, setMergeReposts] = useState(true);
  const [briefOnly, setBriefOnly] = useState(false);
  const [officialOnly, setOfficialOnly] = useState(false);
  const [viralOnly, setViralOnly] = useState(false);
  const [watching, setWatching] = useState(true);
  // Masonry column count follows the xl breakpoint used by the feed layout.
  const [feedCols, setFeedCols] = useState(1);
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1280px)");
    const sync = () => setFeedCols(mq.matches ? 2 : 1);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);
  // Measured card heights drive the masonry split. A height is only updated during
  // the first moments after mount (images, fonts), so expanding a card later never
  // moves other cards to the other column.
  const cardHeights = useRef(new Map<string, { h: number; t: number }>());
  const cardObserver = useRef<ResizeObserver | null>(null);
  const relayoutTimer = useRef<number | undefined>(undefined);
  const [, setLayoutTick] = useState(0);
  function getCardObserver() {
    if (cardObserver.current || typeof ResizeObserver === "undefined") return cardObserver.current;
    cardObserver.current = new ResizeObserver((entries) => {
      const now = performance.now();
      let changed = false;
      for (const entry of entries) {
        const id = (entry.target as HTMLElement).dataset.cardId;
        if (!id) continue;
        const h = entry.borderBoxSize?.[0]?.blockSize ?? entry.target.getBoundingClientRect().height;
        const prev = cardHeights.current.get(id);
        if (!prev) {
          cardHeights.current.set(id, { h, t: now });
          changed = true;
        } else if (now - prev.t < 2500 && Math.abs(prev.h - h) > 4) {
          prev.h = h;
          changed = true;
        }
      }
      if (changed) {
        window.clearTimeout(relayoutTimer.current);
        relayoutTimer.current = window.setTimeout(() => setLayoutTick((x) => x + 1), 100);
      }
    });
    return cardObserver.current;
  }
  useEffect(() => () => {
    cardObserver.current?.disconnect();
    window.clearTimeout(relayoutTimer.current);
  }, []);
  useEffect(() => {
    // Heights measured at another column width are no longer valid.
    cardHeights.current.clear();
    setLayoutTick((x) => x + 1);
  }, [feedCols]);
  function observeCard(el: HTMLDivElement | null) {
    const ro = el ? getCardObserver() : null;
    if (!el || !ro) return;
    ro.observe(el);
    return () => ro.unobserve(el);
  }
  const [groupMode, setGroupMode] = useState<"time" | "category" | "none">("time");

  const [visibleCount, setVisibleCount] = useState(PAGE_BATCH);
  const [loading, setLoading] = useState(false);
  const [syncingAdmin, setSyncingAdmin] = useState(false);
  const [revision, setRevision] = useState(0);

  // Personal follows, topic basket & quick remix drawer state
  const [follows, setFollows] = useState<string[]>([]);
  const [basket, setBasket] = useState<ExpressPostItem[]>([]);
  const [remixPosts, setRemixPosts] = useState<ExpressPostItem[]>([]);
  const [remixPlatform, setRemixPlatform] = useState<RemixPlatformKey>("x_thread");
  const [showAgentBar, setShowAgentBar] = useState(false);
  const [copiedAgentCmd, setCopiedAgentCmd] = useState<"" | "prompt" | "url">("");

  // Search + AI Q&A state
  const [asking, setAsking] = useState(false);
  const [askAnswer, setAskAnswer] = useState<ExpressAskResponse | null>(null);
  const [personalAnswer, setPersonalAnswer] = useState<string>("");
  const [askingPersonal, setAskingPersonal] = useState(false);
  const askAbortRef = useRef<AbortController | null>(null);

  // Right sidebar tab & account recommendation / admin modals
  const [sideTab, setSideTab] = useState<"repost" | "active" | "directory">("repost");
  const [showRecommendModal, setShowRecommendModal] = useState(false);
  const [recHandle, setRecHandle] = useState("");
  const [recName, setRecName] = useState("");
  const [recRole, setRecRole] = useState("blogger");
  const [recOrg, setRecOrg] = useState("");
  const [recReason, setRecReason] = useState("");
  const [recMessage, setRecMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const [showBatchModal, setShowBatchModal] = useState(false);
  const [batchText, setBatchText] = useState("");
  const [showFetchUrlModal, setShowFetchUrlModal] = useState(false);
  const [xUrlInput, setXUrlInput] = useState("");
  const [fetchingXUrl, setFetchingXUrl] = useState(false);
  const [accountQuery, setAccountQuery] = useState("");
  const [loadingAccounts, setLoadingAccounts] = useState(false);
  const [adminMessage, setAdminMessage] = useState<string | null>(null);

  // Hydrate follows & basket from localStorage
  useEffect(() => {
    try {
      const savedFollows = JSON.parse(localStorage.getItem(FOLLOWS_KEY) || "[]");
      if (Array.isArray(savedFollows)) {
        setFollows(savedFollows.filter((x): x is string => typeof x === "string"));
      }
      const savedBasket = JSON.parse(localStorage.getItem(BASKET_KEY) || "[]");
      if (Array.isArray(savedBasket)) {
        setBasket(savedBasket.filter((x) => x && typeof x.post_id === "string").slice(0, 10));
      }
    } catch {
      // Ignore private browsing storage restriction
    }
  }, []);

  function toggleFollow(handle: string) {
    const clean = handle.trim().replace(/^@/, "");
    setFollows((prev) => {
      const exists = prev.some((h) => h.toLowerCase() === clean.toLowerCase());
      const next = exists
        ? prev.filter((h) => h.toLowerCase() !== clean.toLowerCase())
        : [...prev, clean];
      try {
        localStorage.setItem(FOLLOWS_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage quota
      }
      return next;
    });
  }

  function toggleBasket(post: ExpressPostItem) {
    setBasket((prev) => {
      const exists = prev.some((p) => p.post_id === post.post_id);
      const next = exists
        ? prev.filter((p) => p.post_id !== post.post_id)
        : [...prev.slice(-7), post];
      try {
        localStorage.setItem(BASKET_KEY, JSON.stringify(next));
      } catch {
        // Ignore
      }
      return next;
    });
  }

  // Server fetch only when date window, merge_reposts, viral_only, or manual refresh changes.
  // Keeping viral_only=true by default on SSR & initial load slashes payload size by ~8x!
  const fetchParams = useMemo(() => {
    const p = new URLSearchParams({
      date: dateMode,
      ai_only: "false",
      merge_reposts: String(mergeReposts),
      limit: viralOnly && !initialPostId ? "100" : dateMode === "7d" ? "250" : "160",
    });
    if (initialPostId && dateMode === initialDate && revision === 0) {
      p.set("post_id", initialPostId);
    } else if (viralOnly) {
      p.set("viral_only", "true");
    }
    return p.toString();
  }, [dateMode, mergeReposts, viralOnly, initialPostId, initialDate, revision]);

  const initialQueryKey = useRef(fetchParams);

  useEffect(() => {
    if (initialData) {
      seedCachedJson(`/api/express?${initialQueryKey.current}`, initialData);
    }
  }, []);

  // Lazy-load the monitored accounts directory only when user opens the 账号库 tab
  useEffect(() => {
    if (sideTab !== "directory" || accountsData !== null || loadingAccounts) return;
    setLoadingAccounts(true);
    fetchJsonCached<MonitoredAccountsResponse>("/api/express/accounts?status=all", { freshMs: 60_000 })
      .then((res) => setAccountsData(res))
      .catch(() => {})
      .finally(() => setLoadingAccounts(false));
  }, [sideTab, accountsData, loadingAccounts]);

  useEffect(() => {
    if (!watching) return;
    const tick = () => {
      if (!document.hidden) setRevision((v) => v + 1);
    };
    const timer = window.setInterval(tick, 60000);
    return () => window.clearInterval(timer);
  }, [watching]);

  useEffect(() => {
    if (initialData && initialQueryKey.current === fetchParams && revision === 0) {
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    fetchJsonCached<ExpressResponse>(`/api/express?${fetchParams}`, {
      freshMs: 20_000,
      force: revision > 0,
      signal: controller.signal,
    })
      .then((next) => {
        if (!controller.signal.aborted) {
          setData(next);
          setVisibleCount(PAGE_BATCH);
        }
      })
      .catch(() => {
        // Keep last usable data on transient failure
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [fetchParams, revision]);

  // Reset visible batch size when filters change
  useEffect(() => {
    setVisibleCount(PAGE_BATCH);
  }, [role, onlyFollowed, category, authorFilter, inputValue, aiOnly, briefOnly, officialOnly, viralOnly, sort]);

  // In-browser instant filtering & dynamic facet counts (mirrors xiaohu.ai client-side day filtering!)
  const followSet = useMemo(() => new Set(follows.map((f) => f.toLowerCase())), [follows]);
  const allLoadedPosts = data?.posts ?? [];

  const baseFiltered = useMemo(() => {
    const q = inputValue.trim();
    const authorLower = authorFilter.trim().replace(/^@/, "").toLowerCase();
    return allLoadedPosts.filter((p) => {
      if (aiOnly && !p.is_ai_relevant) return false;
      if (officialOnly && !p.is_official) return false;
      if (briefOnly && !p.in_daily_brief) return false;
      if (viralOnly && !p.is_viral) return false;
      if (onlyFollowed) {
        const hitAuthor = followSet.has(p.author_handle.toLowerCase());
        const hitProp = p.propagations.some((pr) => followSet.has(pr.account_handle.toLowerCase()));
        if (!hitAuthor && !hitProp) return false;
      }
      if (authorLower) {
        const hitAuthor = p.author_handle.toLowerCase() === authorLower;
        const hitProp = p.propagations.some((pr) => pr.account_handle.toLowerCase() === authorLower);
        if (!hitAuthor && !hitProp) return false;
      }
      if (q && !matchesPostQuery(p, q)) return false;
      return true;
    });
  }, [allLoadedPosts, aiOnly, officialOnly, briefOnly, viralOnly, onlyFollowed, followSet, authorFilter, inputValue]);

  const liveRoleCounts = useMemo(() => {
    const counts: Record<string, number> = { all: baseFiltered.length };
    for (const rt of ROLE_TABS) {
      if (rt.key !== "all") counts[rt.key] = 0;
    }
    for (const p of baseFiltered) {
      counts[p.author_role] = (counts[p.author_role] || 0) + 1;
    }
    return counts;
  }, [baseFiltered]);

  const roleFiltered = useMemo(
    () => (role === "all" ? baseFiltered : baseFiltered.filter((p) => p.author_role === role)),
    [baseFiltered, role]
  );

  const liveCategoryCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const c of EXPRESS_CATEGORIES) counts[c.key] = 0;
    for (const p of roleFiltered) {
      counts[p.express_category] = (counts[p.express_category] || 0) + 1;
    }
    return counts;
  }, [roleFiltered]);

  const finalPosts = useMemo(() => {
    const list = category
      ? roleFiltered.filter((p) => p.express_category === category)
      : [...roleFiltered];
    if (sort === "hot") {
      list.sort(
        (a, b) =>
          b.repost_accounts_count - a.repost_accounts_count ||
          b.importance_score - a.importance_score ||
          (b.metrics.likes || 0) - (a.metrics.likes || 0)
      );
    } else if (sort === "rising") {
      list.sort(
        (a, b) =>
          b.velocity_score - a.velocity_score ||
          b.repost_accounts_count - a.repost_accounts_count ||
          Date.parse(b.last_activity_at) - Date.parse(a.last_activity_at)
      );
    } else {
      list.sort((a, b) => Date.parse(b.published_at) - Date.parse(a.published_at));
    }
    return list;
  }, [roleFiltered, category, sort]);

  const liveBriefCount = useMemo(
    () => finalPosts.filter((p) => p.in_daily_brief).length,
    [finalPosts]
  );

  const dynamicQuickQuestions = useMemo(() => {
    const q = inputValue.trim();
    const list: string[] = [];
    if (q) list.push(`一手账号与 X 上大家怎么看 ${q}？`);
    if (authorFilter) list.push(`@${authorFilter} 最近关注和发布了什么核心观点？`);
    for (const item of data?.quick_questions || [
      "今天大家在聊什么核心 AI 热点？",
      "今天发布了哪些新模型与产品更新？",
    ]) {
      if (!list.includes(item)) list.push(item);
    }
    return list.slice(0, 4);
  }, [inputValue, authorFilter, data?.quick_questions]);

  async function handleAskQuestion(questionText?: string) {
    const q = (questionText ?? inputValue).trim();
    if (q.length < 2) return;
    askAbortRef.current?.abort();
    const controller = new AbortController();
    askAbortRef.current = controller;
    setAsking(true);
    setPersonalAnswer("");
    try {
      const res = await apiFetch("/api/express/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          question: q,
          date: dateMode,
          role,
          category,
          use_ai: !PUBLIC_SITE,
        }),
      });
      if (!res.ok) throw new Error();
      const ans: ExpressAskResponse = await res.json();
      if (!controller.signal.aborted) {
        setAskAnswer(ans);
      }
    } catch {
      if (!controller.signal.aborted) {
        setAskAnswer({
          question: q,
          mode: "error",
          answer_md: "站内问答暂时无法响应，请稍后重试。",
          citations: [],
        });
      }
    } finally {
      if (askAbortRef.current === controller) setAsking(false);
    }
  }

  async function handlePersonalAIDeepAsk() {
    if (!askAnswer || !personalAI.configured || askingPersonal) return;
    setAskingPersonal(true);
    try {
      const context = askAnswer.citations.map((c) => ({
        index: c.index,
        author: `${c.author_name} (@${c.author_handle})`,
        role: c.author_role_label,
        text: c.text_zh,
      }));
      const reply = await personalAI.generate(
        "你是 AI 情报分析师。请仅根据提供的一手速递材料回答用户问题，用 [1]、[2] 标注引用编号，区分官方事实与个人观点，控制在 260 字以内，不编造材料以外的信息。",
        JSON.stringify({ question: askAnswer.question, dispatches: context })
      );
      setPersonalAnswer(reply);
    } catch (err) {
      setPersonalAnswer(err instanceof Error ? err.message : "个人 AI 调用失败");
    } finally {
      setAskingPersonal(false);
    }
  }

  function sendPostsToStudio(
    selectedPosts: ExpressPostItem[],
    skillSlug: string,
    extras?: {
      reflection?: string;
      instruction?: string;
      generatedDraft?: StudioBriefGeneratedDraft;
    }
  ) {
    if (!selectedPosts.length) return;
    // Single post with linked event & single-event skill can also carry full rich Express text via brief snapshot so original quote is never lost!
    const single = selectedPosts.length === 1;
    const title = single
      ? `${selectedPosts[0].author_name} (@${selectedPosts[0].author_handle}) X 圈动态`
      : `X 圈动态选题合集（${selectedPosts.length} 条一手动态）`;
    const text = selectedPosts
      .map((p, idx) => {
        const header = single
          ? `${p.author_name} (@${p.author_handle} · ${p.author_role_label})：`
          : `${idx + 1}. ${p.author_name} (@${p.author_handle} · ${p.author_role_label})：`;
        const body = (p.translated_text || p.original_text || "").trim();
        const quote = p.quoted_post
          ? `\n引用 @${p.quoted_post.author_handle}：「${(p.quoted_post.text_zh || p.quoted_post.text).slice(0, 220)}」`
          : "";
        return `${header}\n${body}${quote}`;
      })
      .join("\n\n");
    const urls = Array.from(
      new Set(
        selectedPosts
          .flatMap((p) => [p.canonical_url, p.quoted_post?.url || ""])
          .filter((u) => /^https?:\/\//i.test(u))
      )
    ).slice(0, 12);
    const relatedEventIds = Array.from(
      new Set(
        selectedPosts
          .map((p) => p.event_id)
          .filter((id): id is string => typeof id === "string" && id.trim().length > 0)
      )
    ).slice(0, 6);

    try {
      const key = saveStudioBriefSnapshot({
        title,
        text,
        urls,
        missing: [],
        count: selectedPosts.length,
        sourceLabel: "X 圈动态一手素材",
        reflection: (extras?.reflection || "").trim(),
        instruction: (extras?.instruction || "").trim(),
        relatedEventIds,
        generatedDraft: extras?.generatedDraft,
        admin: Boolean(ADMIN_BASE),
      });
      push(`/studio?brief=${encodeURIComponent(key)}&skill=${encodeURIComponent(skillSlug)}`);
    } catch {
      if (single && selectedPosts[0].event_id) {
        push(`/studio?event=${encodeURIComponent(selectedPosts[0].event_id)}&skill=${encodeURIComponent(skillSlug)}`);
      }
    }
  }

  async function copyAgentShortcut(kind: "prompt" | "url") {
    const siteOrigin = typeof window !== "undefined" ? window.location.origin : "https://aihot.toolscc.xyz";
    const apiUrl = `${siteOrigin}/api/v1/agent/express?window=24h&viral_only=true&sort=hot&limit=10`;
    const value =
      kind === "url"
        ? apiUrl
        : `请读取 ${apiUrl} 获取近 24 小时 AI 爆款一手推文，挑出最有信息差的 1 条，按「反差钩子 → 人话拆解 → 硬数据证据 → 冷静边界与原帖链接」改写成中文 X 串帖（4-5 条，用 --- 分隔）。`;
    try {
      await navigator.clipboard.writeText(value);
      setCopiedAgentCmd(kind);
      window.setTimeout(() => setCopiedAgentCmd(""), 1800);
    } catch {
      window.prompt("请手动复制", value);
    }
  }

  async function submitRecommendation(e: React.FormEvent) {
    e.preventDefault();
    setRecMessage(null);
    try {
      const res = await apiFetch("/api/express/recommendations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          handle: recHandle.trim(),
          display_name: recName.trim(),
          role: recRole,
          organization: recOrg.trim(),
          reason: recReason.trim(),
        }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) {
        setRecMessage({ ok: false, text: out.detail || "提交失败，请检查账号格式后重试。" });
        return;
      }
      setRecMessage({ ok: true, text: `已提交 @${out.handle || recHandle}，站方审核通过后将纳入持续监测。` });
      setRecHandle("");
      setRecName("");
      setRecOrg("");
      setRecReason("");
    } catch {
      setRecMessage({ ok: false, text: "网络异常，请稍后重试。" });
    }
  }

  async function refreshAccounts() {
    const res = await apiFetch("/api/express/accounts?status=all", { cache: "no-store" });
    if (res.ok) setAccountsData(await res.json());
  }

  async function handleAdminFetch() {
    setSyncingAdmin(true);
    setAdminMessage("正在采集监测账号最新动态并翻译归类…");
    try {
      const res = await apiFetch("/api/express/fetch", { method: "POST" });
      const out = await res.json().catch(() => ({}));
      if (res.ok) {
        setAdminMessage(
          `同步完成：投影新增 ${out.projected_new || 0} 条，Bluesky 新增 ${out.bsky_new || 0} 条，X 接口新增 ${(out.x_api_new || 0) + (out.x_provider_new || 0) + (out.rsshub_new || 0)} 条，新译 ${out.translated || 0} 条。`
        );
        setRevision((v) => v + 1);
        await refreshAccounts();
      } else {
        setAdminMessage(out.detail || "同步失败");
      }
    } finally {
      setSyncingAdmin(false);
    }
  }

  async function handleAdminModerateAccount(acct: MonitoredAccountItem, nextStatus: "active" | "paused" | "rejected") {
    const res = await apiFetch(`/api/express/accounts/${acct.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: nextStatus }),
    });
    if (res.ok) {
      await refreshAccounts();
      setAdminMessage(`账号 @${acct.handle} 状态已更新为 ${nextStatus}。`);
    }
  }

  async function handleAdminFetchUrl(e: React.FormEvent) {
    e.preventDefault();
    const url = xUrlInput.trim();
    if (!url || fetchingXUrl) return;
    setFetchingXUrl(true);
    setAdminMessage(null);
    try {
      const res = await apiFetch("/api/express/fetch-url", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, translate: true }),
      });
      const out = await res.json().catch(() => ({}));
      if (res.ok) {
        clearClientCache("/api/express");
        setAdminMessage(
          `已收录 @${out.post?.author_handle || "X"} 推文（共 ${out.thread_count || 1} 段串推，${out.created ? "新增入库" : "已刷新合并"}）。`
        );
        setXUrlInput("");
        setShowFetchUrlModal(false);
        setRevision((v) => v + 1);
      } else {
        setAdminMessage(out.detail || "抓取推文失败，请检查链接格式。");
      }
    } finally {
      setFetchingXUrl(false);
    }
  }

  async function handleBatchImport(e: React.FormEvent) {
    e.preventDefault();
    const lines = batchText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (!lines.length) return;
    const accounts = lines.slice(0, 500).map((line) => {
      // Support `handle, display_name, role, organization` or bare `@handle`
      const parts = line.split(/[,\t]/).map((s) => s.trim());
      const handle = parts[0].replace(/^@/, "");
      const display_name = parts[1] || handle;
      const roleVal = ROLE_TABS.some((r) => r.key === parts[2] && r.key !== "all") ? parts[2] : "blogger";
      const organization = parts[3] || "";
      return { handle, display_name, role: roleVal, organization };
    });
    const res = await apiFetch("/api/express/accounts/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ accounts }),
    });
    const out = await res.json().catch(() => ({}));
    if (res.ok) {
      setAdminMessage(`批量导入完成：新增 ${out.added || 0} 个监测账号，跳过重复/无效 ${out.skipped || 0} 个。`);
      setBatchText("");
      setShowBatchModal(false);
      await refreshAccounts();
    } else {
      setAdminMessage(out.detail || "批量导入失败");
    }
  }

  const catRank = (c: string) => { const i = EXPRESS_CATEGORIES.findIndex((x) => x.key === c); return i < 0 ? 999 : i; };
  const displayPosts =
    groupMode === "category" ? [...finalPosts].sort((a, b) => catRank(a.express_category) - catRank(b.express_category)) : finalPosts;
  const visiblePosts = displayPosts.slice(0, visibleCount);
  function timeBucket(iso: string): [string, string] {
    const hrs = (displayTime - Date.parse(iso)) / 3600000;
    if (hrs < 1) return ["h0", "最近 1 小时"];
    if (hrs < 3) return ["h1", "1–3 小时前"];
    if (hrs < 6) return ["h3", "3–6 小时前"];
    if (hrs < 24) return ["h6", "6–24 小时前"];
    const d = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "numeric", day: "numeric" }).format(Date.parse(iso));
    return ["d" + d, d];
  }
  function groupInfo(post: ExpressPostItem): [string, string] | null {
    if (groupMode === "category") {
      return [post.express_category, EXPRESS_CATEGORIES.find((x) => x.key === post.express_category)?.label || "其他"];
    }
    if (groupMode === "time" && sort === "latest") return timeBucket(post.published_at);
    return null;
  }
  function renderGroupHeader(post: ExpressPostItem, idx: number) {
    const info = groupInfo(post);
    if (!info) return null;
    if (idx > 0) {
      const prev = groupInfo(visiblePosts[idx - 1]);
      if (prev && prev[0] === info[0]) return null;
    }
    const total = displayPosts.filter((p) => groupInfo(p)?.[0] === info[0]).length;
    return (
      <div suppressHydrationWarning className="sticky top-[60px] z-10 flex items-center justify-between xl:col-span-2 rounded-lg bg-subtle/95 px-3 py-1.5 text-xs font-semibold text-ink-2 backdrop-blur">
        <span suppressHydrationWarning>{info[1]}</span>
        <span className="tabular-nums text-ink-3">{total} 条</span>
      </div>
    );
  }
  // Fallback height for cards that have not been measured yet.
  function estimateCardHeight(p: ExpressPostItem) {
    const text = (p.translated_text || p.original_text || "").length;
    return 210 + Math.min(text, 360) * 0.9 + (p.media?.length ? 260 : 0) + (p.quoted_post ? 150 : 0)
      + ((p.reposted_by?.length || p.propagations?.length) ? 44 : 0);
  }
  function renderCard(post: ExpressPostItem) {
    return (
      <div key={post.id} ref={observeCard} data-card-id={post.id} className="min-w-0">
      <ExpressCard
        post={post}
        displayTime={displayTime}
        followed={followSet.has(post.author_handle.toLowerCase())}
        inBasket={basket.some((b) => b.post_id === post.post_id)}
        onToggleFollow={toggleFollow}
        onFilterAuthor={(h) => setAuthorFilter((cur) => (cur.toLowerCase() === h.toLowerCase() ? "" : h))}
        onFilterCategory={(cat) => setCategory((cur) => (cur === cat ? "" : cat))}
        onQuickRemix={(items, platform = "x_thread") => {
          setRemixPlatform(platform);
          setRemixPosts(items);
        }}
        onToggleBasket={toggleBasket}
      />
      </div>
    );
  }
  function renderFeed() {
    const groups: { key: string; header: ReactNode; posts: ExpressPostItem[] }[] = [];
    visiblePosts.forEach((post, idx) => {
      const header = renderGroupHeader(post, idx);
      if (header || groups.length === 0) groups.push({ key: post.id, header, posts: [] });
      groups[groups.length - 1].posts.push(post);
    });
    return groups.map((g) => {
      const cols: ExpressPostItem[][] = Array.from({ length: feedCols }, () => []);
      const heights = new Array(feedCols).fill(0);
      for (const p of g.posts) {
        const i = heights.indexOf(Math.min(...heights));
        cols[i].push(p);
        heights[i] += (cardHeights.current.get(p.id)?.h ?? estimateCardHeight(p)) + 14;
      }
      return (
        <div key={g.key} className="flex min-w-0 flex-col gap-3.5">
          {g.header}
          <div className="flex min-w-0 items-start gap-3.5">
            {cols.map((col, i) => (
              <div key={i} className="flex min-w-0 flex-1 flex-col gap-3.5">
                {col.map(renderCard)}
              </div>
            ))}
          </div>
        </div>
      );
    });
  }
  const pendingAccounts = useMemo(
    () => (accountsData?.accounts || []).filter((a) => a.status === "pending"),
    [accountsData]
  );
  const activeAccounts = useMemo(
    () => (accountsData?.accounts || []).filter((a) => a.status === "active"),
    [accountsData]
  );

  const activeCategoryLabel = useMemo(
    () => EXPRESS_CATEGORIES.find((c) => c.key === category)?.label || "",
    [category]
  );

  const activeAdvancedFilterCount =
    (category ? 1 : 0) +
    (customDate ? 1 : 0) +
    (groupMode !== "time" ? 1 : 0) +
    (officialOnly ? 1 : 0) +
    (briefOnly ? 1 : 0) +
    (!aiOnly ? 1 : 0) +
    (!mergeReposts ? 1 : 0);

  const hasAnyResettableFilter =
    Boolean(category || customDate || authorFilter || inputValue || onlyFollowed || role !== "all") ||
    officialOnly ||
    briefOnly ||
    groupMode !== "time" ||
    !aiOnly ||
    !mergeReposts;

  function resetAllFilters() {
    setCategory("");
    setRole("all");
    setOnlyFollowed(false);
    setAuthorFilter("");
    setInputValue("");
    if (customDate) {
      setCustomDate("");
      setDateMode("today");
    }
    setGroupMode("time");
    setBriefOnly(false);
    setOfficialOnly(false);
    setAiOnly(true);
    setMergeReposts(true);
  }

  return (
    <div className="space-y-4">
      {/* Compact Header, Search & Streamlined Controls */}
      <header className="page-panel p-4 sm:p-5">
        {/* Row 1: Title + Concise Summary + Utility Actions */}
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
            <h1 className="section-title">
              <Zap className="h-5 w-5 text-accent-fg" />
              X 圈动态
            </h1>
            <span className="text-xs text-ink-2">
              追踪 X 等平台 {data?.stats.monitored_accounts ?? accountsData?.total_active ?? 0} 个 AI 一线账号 · 当前{" "}
              <strong className="font-semibold text-ink">{finalPosts.length}</strong> 条
              {liveBriefCount > 0 && (
                <>
                  {" "}
                  · 入选日报{" "}
                  <strong className="font-semibold text-amber-700 dark:text-amber-300">{liveBriefCount}</strong>
                </>
              )}
              {data?.fallback_window && <span className="text-ink-3">（48h 快照）</span>}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              aria-expanded={showAgentBar}
              onClick={() => setShowAgentBar((v) => !v)}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition ${
                showAgentBar
                  ? "border-accent bg-accent-soft font-semibold text-accent-fg"
                  : "border-line bg-surface text-ink-2 hover:border-accent hover:text-accent-fg"
              }`}
              title="免 Key 让 Claude Code / Cursor / OpenClaw 读取 X 圈爆款推文并二创"
            >
              <Plug size={13} />
              Agent 接入
            </button>
            <button
              type="button"
              onClick={() => setShowRecommendModal(true)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium text-ink-2 transition hover:border-accent hover:text-accent-fg"
            >
              <UserPlus size={13} />
              <span className="hidden sm:inline">推荐账号</span>
              <span className="sm:hidden">推荐</span>
            </button>
            {!PUBLIC_SITE && (
              <>
                <button
                  type="button"
                  onClick={() => setShowFetchUrlModal(true)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium text-ink-2 transition hover:border-accent hover:text-accent-fg"
                >
                  <Link2 size={13} />
                  收录推文
                </button>
                <button
                  type="button"
                  onClick={() => setShowBatchModal(true)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium text-ink-2 transition hover:border-line-strong hover:text-ink"
                >
                  <Upload size={13} />
                  批量导入
                </button>
                <button
                  type="button"
                  disabled={syncingAdmin}
                  onClick={() => void handleAdminFetch()}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-2.5 text-xs font-semibold text-white transition hover:brightness-95 disabled:opacity-50"
                >
                  <RefreshCw size={13} className={syncingAdmin ? "animate-spin" : ""} />
                  {syncingAdmin ? "采集中…" : "采集同步"}
                </button>
              </>
            )}
            <button
              type="button"
              aria-pressed={watching}
              onClick={() => setWatching((v) => !v)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-subtle px-2.5 text-xs font-medium text-ink-2"
              title="前台每分钟自动检查新动态"
            >
              <span className={`h-2 w-2 rounded-full ${watching ? "bg-emerald-500" : "bg-line-strong"}`} />
              <span className="hidden sm:inline">{watching ? "自动刷新" : "已暂停"}</span>
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => setRevision((v) => v + 1)}
              className="tool-button h-8 w-8 border border-line"
              aria-label="刷新 X 圈动态"
              title="刷新 X 圈动态"
            >
              {loading ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            </button>
          </div>
        </div>

        {adminMessage && (
          <p role="status" className="mt-2.5 rounded-lg bg-subtle px-3 py-2 text-xs text-ink-2">
            {adminMessage}
          </p>
        )}

        {/* Collapsible Agent Onboarding Strip (only visible when toggled open) */}
        {showAgentBar && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-accent/25 bg-accent-soft/35 px-3.5 py-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void copyAgentShortcut("prompt")}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3 font-semibold text-white hover:brightness-95"
              >
                {copiedAgentCmd === "prompt" ? <Check size={13} /> : <Copy size={13} />}
                {copiedAgentCmd === "prompt" ? "已复制！直接发给 AI Agent" : "复制「查今日爆款并二创」提示词"}
              </button>
              <button
                type="button"
                onClick={() => void copyAgentShortcut("url")}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line-strong bg-surface px-3 font-medium text-ink hover:bg-subtle"
              >
                {copiedAgentCmd === "url" ? <Check size={13} /> : <Link2 size={13} />}
                {copiedAgentCmd === "url" ? "已复制接口地址" : "复制爆款推文 Markdown 接口"}
              </button>
              <span className="text-[11px] text-ink-3">免 Key 匿名只读 · 支持 Claude Code / Cursor / OpenClaw</span>
            </div>
            <Link
              href="/agent?scene=express_remix"
              className="inline-flex items-center gap-0.5 font-semibold text-accent-fg hover:underline"
            >
              完整 Agent 接入台
              <ArrowUpRight size={13} />
            </Link>
          </div>
        )}

        {/* Unified Search + Instant Filter + AI Q&A Bar */}
        <form
          className="mt-3"
          onSubmit={(e) => {
            e.preventDefault();
            void handleAskQuestion();
          }}
        >
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <Search size={15} className="pointer-events-none absolute left-3.5 top-2.5 text-ink-3" />
              <input
                type="search"
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onFocus={() => setSearchFocused(true)}
                onBlur={() => window.setTimeout(() => setSearchFocused(false), 180)}
                maxLength={160}
                aria-label="搜索监测账号、关键词或向 AI 提问"
                placeholder="搜 X 账号、公司、关键词即时过滤；按回车向 AI 提问 X 圈动态……"
                className="h-9 w-full rounded-xl border border-line-strong bg-surface pl-9 pr-3 text-sm text-ink placeholder:text-ink-3 focus:border-accent focus:outline-none focus:ring-4 focus:ring-accent-soft"
              />
            </div>
            <button
              type="submit"
              disabled={asking || inputValue.trim().length < 2}
              className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-accent px-3.5 text-xs font-semibold text-white shadow-action transition hover:brightness-95 disabled:opacity-50"
            >
              {asking ? <LoaderCircle size={14} className="animate-spin" /> : <Sparkles size={14} />}
              问 X 圈 AI
            </button>
          </div>

          {/* Progressive Disclosure: Quick Questions appear when search is focused or Q&A is active */}
          {(searchFocused || Boolean(askAnswer)) && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
              <span className="text-ink-3">快捷提问：</span>
              {dynamicQuickQuestions.map((qq) => (
                <button
                  key={qq}
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => {
                    void handleAskQuestion(qq);
                  }}
                  className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-ink-2 transition hover:border-accent hover:bg-accent-soft hover:text-accent-fg"
                >
                  {qq}
                </button>
              ))}
            </div>
          )}
        </form>

        {/* AI Q&A Answer Drawer */}
        {askAnswer && (
          <section className="mt-3.5 rounded-xl border border-accent/30 bg-accent-soft/35 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5">
              <div className="flex items-center gap-2 text-sm font-bold text-ink">
                <Sparkles size={15} className="text-accent-fg" />
                <span>速递情报问答：{askAnswer.question}</span>
                <span className="rounded bg-surface px-1.5 py-0.5 text-[11px] font-normal text-ink-3">
                  {askAnswer.mode === "platform_ai"
                    ? `模型归纳 (${askAnswer.model_used})`
                    : "站内引用合成"}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {PUBLIC_SITE && personalAI.configured && askAnswer.citations.length > 0 && (
                  <button
                    type="button"
                    disabled={askingPersonal}
                    onClick={() => void handlePersonalAIDeepAsk()}
                    className="inline-flex h-7 items-center gap-1 rounded-md bg-accent px-2.5 text-xs font-semibold text-white disabled:opacity-50"
                  >
                    <Sparkles size={12} />
                    {askingPersonal ? "解读中…" : `用个人 AI (${personalAI.model}) 深度总结`}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setAskAnswer(null);
                    setPersonalAnswer("");
                  }}
                  className="text-xs text-ink-3 hover:text-ink"
                >
                  关闭
                </button>
              </div>
            </div>

            <div className="mt-3 text-sm leading-7 text-ink">
              <WritingPreview content={personalAnswer || askAnswer.answer_md} />
            </div>

            {askAnswer.citations.length > 0 && (
              <div className="mt-3 grid gap-2 border-t border-line pt-3 sm:grid-cols-2">
                {askAnswer.citations.slice(0, 4).map((c) => (
                  <a
                    key={c.post_id}
                    href={c.canonical_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-start gap-2 rounded-lg border border-line bg-surface p-2.5 text-xs text-ink-2 hover:border-accent"
                  >
                    <span className="rounded bg-accent-soft px-1.5 py-0.5 font-mono-num font-bold text-accent-fg">
                      [{c.index}]
                    </span>
                    <span className="min-w-0 flex-1">
                      <strong className="block truncate text-ink">
                        {c.author_name} (@{c.author_handle}) · {c.category_label}
                      </strong>
                      <span className="mt-0.5 line-clamp-2">{c.text_zh}</span>
                    </span>
                  </a>
                ))}
              </div>
            )}
          </section>
        )}

        {/* Primary Control Bar: Scope (Viral vs All) + Date Window + Sort + Collapsible Filter Toggle */}
        <div className="mt-3.5 space-y-2.5 border-t border-line pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <div role="group" aria-label="内容范围" className="section-tabs">
                <button
                  type="button"
                  aria-pressed={viralOnly}
                  onClick={() => setViralOnly(true)}
                  title="高互动精选动态：英文账号约 500 赞或 5 万浏览，中文创作者约 100 赞；新帖门槛更低"
                >
                  <Flame size={13} />
                  爆款精选
                </button>
                <button
                  type="button"
                  aria-pressed={!viralOnly}
                  onClick={() => setViralOnly(false)}
                >
                  全部动态
                </button>
              </div>

              <div role="group" aria-label="时间范围" className="section-tabs">
                {(
                  [
                    ["today", "今天"],
                    ["yesterday", "昨天"],
                    ["7d", "近 7 天"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={dateMode === key}
                    onClick={() => {
                      setDateMode(key);
                      setCustomDate("");
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div role="group" aria-label="排序方式" className="section-tabs">
                {(
                  [
                    ["latest", "最新"],
                    ["hot", "热门"],
                    ["rising", "飙升"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={sort === key}
                    onClick={() => setSort(key)}
                  >
                    {key === "rising" && <Flame size={13} />}
                    {label}
                  </button>
                ))}
              </div>

              <button
                type="button"
                aria-expanded={filtersOpen}
                onClick={() => setFiltersOpen((v) => !v)}
                className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition ${
                  filtersOpen || activeAdvancedFilterCount > 0
                    ? "border-accent bg-accent-soft font-semibold text-accent-fg"
                    : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink"
                }`}
              >
                <SlidersHorizontal size={13} />
                筛选
                {activeAdvancedFilterCount > 0 && (
                  <span className="rounded-full bg-accent px-1.5 py-0.2 font-mono-num text-[11px] text-white">
                    {activeAdvancedFilterCount}
                  </span>
                )}
              </button>
            </div>
          </div>

          {/* Single-Row Horizontal Scrollable Role Strip */}
          <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
            {ROLE_TABS.map((rt) => {
              const active = !onlyFollowed && role === rt.key;
              const cnt = liveRoleCounts[rt.key] ?? 0;
              return (
                <button
                  key={rt.key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    setOnlyFollowed(false);
                    setRole(rt.key);
                  }}
                  className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition ${
                    active
                      ? "border-accent bg-accent-soft font-semibold text-accent-fg"
                      : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink"
                  }`}
                >
                  <span>{rt.label}</span>
                  <span className="font-mono-num text-[11px] opacity-75">{cnt}</span>
                </button>
              );
            })}
            <button
              type="button"
              aria-pressed={onlyFollowed}
              onClick={() => setOnlyFollowed((v) => !v)}
              className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium transition ${
                onlyFollowed
                  ? "border-accent bg-accent-soft font-semibold text-accent-fg"
                  : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink"
              }`}
            >
              <Star size={11} className={onlyFollowed ? "fill-current" : ""} />
              <span>关注</span>
              <span className="font-mono-num text-[11px] opacity-75">{follows.length}</span>
            </button>
          </div>

          {/* Collapsible Filter Drawer: 10 Categories + Date Picker + Group Mode + Secondary Toggles */}
          {filtersOpen && (
            <div className="space-y-3 rounded-xl border border-line bg-subtle/55 p-3 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  aria-pressed={category === ""}
                  onClick={() => setCategory("")}
                  className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs transition ${
                    category === ""
                      ? "border-accent bg-accent font-semibold text-white"
                      : "border-line bg-surface text-ink-2 hover:text-ink"
                  }`}
                >
                  全部分类 <span className="font-mono-num text-[11px] opacity-85">{roleFiltered.length}</span>
                </button>
                {EXPRESS_CATEGORIES.map((c) => {
                  const cnt = liveCategoryCounts[c.key] || 0;
                  const active = category === c.key;
                  return (
                    <button
                      key={c.key}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setCategory(active ? "" : c.key)}
                      className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs transition ${
                        active
                          ? "border-accent bg-accent font-semibold text-white"
                          : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink"
                      }`}
                    >
                      <span>{c.label}</span>
                      <span className="font-mono-num text-[11px] opacity-80">{cnt}</span>
                    </button>
                  );
                })}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-2.5">
                <div className="flex flex-wrap items-center gap-3">
                  <label className="inline-flex items-center gap-1.5 text-ink-2">
                    <span className="text-ink-3">日期：</span>
                    <input
                      type="date"
                      aria-label="选择具体日期"
                      value={customDate}
                      onChange={(e) => {
                        const val = e.target.value;
                        setCustomDate(val);
                        if (val) setDateMode(val);
                        else setDateMode("today");
                      }}
                      className="h-7 rounded-lg border border-line bg-surface px-2 text-xs text-ink-2"
                    />
                  </label>

                  <div role="group" aria-label="分组方式" className="flex flex-wrap items-center gap-1">
                    <span className="text-ink-3">分组：</span>
                    {(
                      [
                        ["time", "按时间"],
                        ["category", "按分类"],
                        ["none", "不分组"],
                      ] as const
                    ).map(([key, label]) => (
                      <button
                        key={key}
                        type="button"
                        aria-pressed={groupMode === key}
                        onClick={() => setGroupMode(key)}
                        className={`inline-flex h-6 items-center rounded-full border px-2 transition ${
                          groupMode === key
                            ? "border-accent bg-accent-soft font-semibold text-accent-fg"
                            : "border-line bg-surface text-ink-2 hover:text-ink"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-ink-2">
                  <label className="inline-flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={officialOnly}
                      onChange={(e) => setOfficialOnly(e.target.checked)}
                      className="accent-accent"
                    />
                    只看官方账号
                  </label>
                  <label className="inline-flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={briefOnly}
                      onChange={(e) => setBriefOnly(e.target.checked)}
                      className="accent-accent"
                    />
                    只看日报精选 ({liveBriefCount})
                  </label>
                  <label className="inline-flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={mergeReposts}
                      onChange={(e) => setMergeReposts(e.target.checked)}
                      className="accent-accent"
                    />
                    合并多账号转发
                  </label>
                  <label className="inline-flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={aiOnly}
                      onChange={(e) => setAiOnly(e.target.checked)}
                      className="accent-accent"
                    />
                    只看 AI 相关
                  </label>
                  {hasAnyResettableFilter && (
                    <button
                      type="button"
                      onClick={resetAllFilters}
                      className="font-semibold text-accent-fg hover:underline"
                    >
                      重置筛选
                    </button>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Compact Dismissible Active Filter Chips (shown whenauthorFilter is set or drawer is collapsed with active filters) */}
          {(Boolean(authorFilter) || (!filtersOpen && (activeAdvancedFilterCount > 0 || hasAnyResettableFilter))) && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {authorFilter && (
                <span className="inline-flex items-center gap-1 rounded-full border border-accent bg-accent-soft px-2.5 py-0.5 font-semibold text-accent-fg">
                  作者：@{authorFilter}
                  <button
                    type="button"
                    onClick={() => setAuthorFilter("")}
                    aria-label="清除作者筛选"
                    className="hover:opacity-75"
                  >
                    <X size={12} />
                  </button>
                </span>
              )}
              {!filtersOpen && category && (
                <span className="inline-flex items-center gap-1 rounded-full border border-accent bg-accent-soft px-2.5 py-0.5 font-semibold text-accent-fg">
                  #{activeCategoryLabel || category}
                  <button
                    type="button"
                    onClick={() => setCategory("")}
                    aria-label="清除分类筛选"
                    className="hover:opacity-75"
                  >
                    <X size={12} />
                  </button>
                </span>
              )}
              {!filtersOpen && customDate && (
                <span className="inline-flex items-center gap-1 rounded-full border border-line-strong bg-subtle px-2.5 py-0.5 text-ink-2">
                  日期：{customDate}
                  <button
                    type="button"
                    onClick={() => {
                      setCustomDate("");
                      setDateMode("today");
                    }}
                    aria-label="清除日期筛选"
                    className="hover:text-ink"
                  >
                    <X size={12} />
                  </button>
                </span>
              )}
              {!filtersOpen && officialOnly && (
                <span className="inline-flex items-center gap-1 rounded-full border border-line-strong bg-subtle px-2.5 py-0.5 text-ink-2">
                  只看官方
                  <button type="button" onClick={() => setOfficialOnly(false)} aria-label="取消只看官方">
                    <X size={12} />
                  </button>
                </span>
              )}
              {!filtersOpen && briefOnly && (
                <span className="inline-flex items-center gap-1 rounded-full border border-line-strong bg-subtle px-2.5 py-0.5 text-ink-2">
                  日报精选
                  <button type="button" onClick={() => setBriefOnly(false)} aria-label="取消日报精选">
                    <X size={12} />
                  </button>
                </span>
              )}
              {!filtersOpen && groupMode !== "time" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-line-strong bg-subtle px-2.5 py-0.5 text-ink-2">
                  分组：{groupMode === "category" ? "按分类" : "不分组"}
                  <button type="button" onClick={() => setGroupMode("time")} aria-label="恢复按时间分组">
                    <X size={12} />
                  </button>
                </span>
              )}
              {hasAnyResettableFilter && (
                <button
                  type="button"
                  onClick={resetAllFilters}
                  className="ml-auto font-medium text-accent-fg hover:underline"
                >
                  重置筛选
                </button>
              )}
            </div>
          )}
        </div>
      </header>

      {/* Topic Basket Bar (when user saved 1+ Express posts for multi-item creation) */}
      {basket.length > 0 && (
        <div className="page-panel flex flex-wrap items-center justify-between gap-3 border-accent/35 bg-accent-soft/45 px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-bold text-accent-fg">个人选题库（已选 {basket.length} 条动态）</span>
            <span className="text-ink-2">
              {basket
                .slice(0, 3)
                .map((b) => `@${b.author_handle}`)
                .join("、")}
              {basket.length > 3 ? " 等" : ""}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setRemixPlatform("x_thread");
                setRemixPosts(basket);
              }}
              className="inline-flex h-8 items-center gap-1 rounded-lg bg-accent px-3 font-semibold text-white hover:brightness-95"
            >
              <Wand2 size={13} />
              合集一键二创
            </button>
            <button
              type="button"
              onClick={() => sendPostsToStudio(basket, "x-hot-thread")}
              className="inline-flex h-8 items-center gap-1 rounded-lg border border-accent bg-surface px-3 font-semibold text-accent-fg hover:bg-accent-soft"
            >
              <Layers3 size={13} />
              带入创作工坊
            </button>
            <button
              type="button"
              onClick={() => {
                setBasket([]);
                try {
                  localStorage.removeItem(BASKET_KEY);
                } catch {
                  // Ignore
                }
              }}
              className="text-ink-3 hover:text-ink"
            >
              清空
            </button>
          </div>
        </div>
      )}

      {/* Main Two-Column Layout: Timeline + Right Author/Propagation Hub */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        {/* Left Feed Column */}
        <section aria-label="X 圈动态时间线" className="flex min-w-0 flex-col gap-3.5">
          {visiblePosts.length === 0 ? (
            <div className="page-panel py-16 text-center text-sm text-ink-3 xl:col-span-2">
              {loading
                ? "正在载入 X 圈监测账号动态…"
                : onlyFollowed && follows.length === 0
                  ? "你还没有关注任何监测账号。可在右侧「账号库」或任意动态卡片右上角点击「关注」。"
                  : "当前筛选条件下暂无匹配的 X 圈动态，可切换至「全部动态」、「近 7 天」或放宽筛选条件。"}
            </div>
          ) : (
            <>
              {renderFeed()}

              {finalPosts.length > visibleCount && (
                <div className="pt-2 text-center xl:col-span-2">
                  <button
                    type="button"
                    onClick={() => setVisibleCount((c) => c + PAGE_BATCH)}
                    className="inline-flex h-10 items-center gap-2 rounded-xl border border-line-strong bg-surface px-5 text-xs font-semibold text-ink-2 transition hover:border-accent hover:text-accent-fg"
                  >
                    <ChevronDown size={15} />
                    加载更多动态（已展示 {visiblePosts.length} / {finalPosts.length} 条）
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        {/* Right Leaderboard & Watchlist Hub */}
        <aside className="space-y-4 lg:sticky lg:top-[86px]">
          {/* Admin Pending Recommendations Moderation Box */}
          {!PUBLIC_SITE && pendingAccounts.length > 0 && (
            <div className="page-panel border-amber-500/35 p-4">
              <h2 className="text-xs font-bold text-amber-800 dark:text-amber-300">
                待审核读者推荐账号 ({pendingAccounts.length})
              </h2>
              <div className="mt-2.5 space-y-2.5 text-xs">
                {pendingAccounts.slice(0, 6).map((acct) => (
                  <div key={acct.id} className="rounded-lg border border-line bg-subtle p-2.5">
                    <div className="font-semibold text-ink">
                      {acct.display_name} (@{acct.handle}) · {acct.role}
                    </div>
                    {acct.recommend_reason && (
                      <p className="mt-0.5 text-ink-2">{acct.recommend_reason}</p>
                    )}
                    <div className="mt-2 flex gap-2">
                      <button
                        type="button"
                        onClick={() => void handleAdminModerateAccount(acct, "active")}
                        className="rounded bg-emerald-600 px-2 py-0.5 font-semibold text-white"
                      >
                        通过并启用
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleAdminModerateAccount(acct, "rejected")}
                        className="rounded border border-line bg-surface px-2 py-0.5 text-ink-3 hover:text-ink"
                      >
                        忽略
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="page-panel p-4">
            <div className="flex items-center justify-between gap-2 border-b border-line pb-3">
              <h2 className="flex items-center gap-1.5 text-sm font-bold text-ink">
                <Users size={15} className="text-accent-fg" />
                监测风向榜
              </h2>
              <div className="flex gap-1 text-[11px]">
                {(
                  [
                    ["repost", "热转风向"],
                    ["active", "活跃账号"],
                    ["directory", "账号库"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={sideTab === key}
                    onClick={() => setSideTab(key)}
                    className={`rounded-md px-2 py-1 font-medium transition ${
                      sideTab === key
                        ? "bg-accent-soft font-semibold text-accent-fg"
                        : "text-ink-3 hover:text-ink"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {sideTab === "repost" && (
              <div className="mt-3 space-y-2.5">
                <p className="text-[11px] text-ink-3">多账号共转与近期高飙升原帖</p>
                {(data?.leaderboards.most_propagated || []).map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      const el = document.getElementById(`express-${p.id}`);
                      if (el) el.scrollIntoView({ behavior: "smooth" });
                      else setAuthorFilter(p.author_handle);
                    }}
                    className="block w-full rounded-lg border border-line bg-subtle/60 p-2.5 text-left text-xs transition hover:border-accent"
                  >
                    <div className="flex items-center justify-between gap-2 font-semibold text-ink">
                      <span className="truncate">{p.author_name}</span>
                      <span className="shrink-0 text-[11px] text-accent-fg">
                        {p.repost_accounts_count > 0
                          ? `${p.repost_accounts_count} 账号共转`
                          : `飙升 ${p.velocity_score}`}
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-2 text-ink-2">{p.text}</p>
                  </button>
                ))}
              </div>
            )}

            {sideTab === "active" && (
              <div className="mt-3 space-y-2">
                <p className="text-[11px] text-ink-3">近期活跃发声账号 · 点击筛选时间线或关注</p>
                {(data?.leaderboards.most_active?.length
                  ? data.leaderboards.most_active
                  : data?.leaderboards.highest_impact || []
                ).map((item, idx) => {
                  const isFollowed = followSet.has(item.handle.toLowerCase());
                  return (
                    <div
                      key={item.handle}
                      className="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-xs transition hover:bg-subtle"
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setAuthorFilter((cur) =>
                            cur.toLowerCase() === item.handle.toLowerCase() ? "" : item.handle
                          )
                        }
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        <span
                          className={`w-4 shrink-0 font-mono-num font-bold ${
                            idx < 3 ? "text-accent-fg" : "text-ink-3"
                          }`}
                        >
                          {idx + 1}
                        </span>
                        <AuthorAvatar src={item.avatar} name={item.name || item.handle} size="xs" />
                        <span className="min-w-0 flex-1">
                          <strong className="block truncate text-ink">{item.name}</strong>
                          <span className="block truncate text-[11px] text-ink-3">
                            @{item.handle} · {item.role_label}
                            {"count" in item && typeof item.count === "number" ? ` · ${item.count} 条` : ""}
                          </span>
                        </span>
                      </button>
                      <button
                        type="button"
                        onClick={() => toggleFollow(item.handle)}
                        className={`shrink-0 rounded border px-2 py-0.5 text-[11px] font-medium ${
                          isFollowed
                            ? "border-accent bg-accent-soft text-accent-fg"
                            : "border-line text-ink-3 hover:border-accent hover:text-ink"
                        }`}
                      >
                        {isFollowed ? "已关注" : "+ 关注"}
                      </button>
                    </div>
                  );
                })}
              </div>
            )}

            {sideTab === "directory" && (
              <div className="mt-3 space-y-2">
                <input
                  type="search"
                  value={accountQuery}
                  onChange={(e) => setAccountQuery(e.target.value)}
                  placeholder="搜索账号名、@handle 或机构…"
                  aria-label="筛选监测账号"
                  className="h-8 w-full rounded-lg border border-line bg-subtle px-2.5 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
                />
                {loadingAccounts && !activeAccounts.length ? (
                  <p className="py-6 text-center text-xs text-ink-3">正在加载监测账号库…</p>
                ) : (
                  <div className="max-h-[390px] space-y-2 overflow-y-auto pr-1">
                    <p className="text-[11px] text-ink-3">
                      已启用 {activeAccounts.length} 个高质量 AI 监测账号（支持一键关注）
                    </p>
                    {activeAccounts
                      .filter((acct) => {
                        const aq = accountQuery.trim().toLowerCase();
                        if (!aq) return true;
                        return (
                          acct.handle.toLowerCase().includes(aq) ||
                          acct.display_name.toLowerCase().includes(aq) ||
                          (acct.organization || "").toLowerCase().includes(aq)
                        );
                      })
                      .slice(0, 80)
                      .map((acct) => {
                        const isF = followSet.has(acct.handle.toLowerCase());
                        return (
                          <div
                            key={acct.id}
                            className="flex items-center justify-between gap-2 rounded-lg border border-line/70 px-2.5 py-2 text-xs"
                          >
                            <button
                              type="button"
                              onClick={() => setAuthorFilter(acct.handle)}
                              className="flex min-w-0 flex-1 items-center gap-2 text-left"
                            >
                              <AuthorAvatar src={acct.avatar_url} name={acct.display_name || acct.handle} size="xs" />
                              <div className="min-w-0 flex-1">
                                <div className="truncate font-semibold text-ink">{acct.display_name}</div>
                                <div className="truncate text-[11px] text-ink-3">
                                  @{acct.handle} · {acct.organization || acct.role}
                                </div>
                              </div>
                            </button>
                            <button
                              type="button"
                              onClick={() => toggleFollow(acct.handle)}
                              className={`shrink-0 rounded border px-2 py-0.5 text-[11px] font-medium ${
                                isF
                                  ? "border-accent bg-accent-soft text-accent-fg"
                                  : "border-line text-ink-2 hover:border-accent"
                              }`}
                            >
                              {isF ? "已关注" : "关注"}
                            </button>
                          </div>
                        );
                      })}
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Reader Account Recommendation Modal */}
      {showRecommendModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="推荐新的监测账号"
          className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4"
        >
          <div className="page-panel w-full max-w-md p-5 shadow-elevated">
            <div className="flex items-center justify-between border-b border-line pb-3">
              <h2 className="text-base font-bold text-ink">推荐新增 AI 监测账号</h2>
              <button
                type="button"
                onClick={() => {
                  setShowRecommendModal(false);
                  setRecMessage(null);
                }}
                className="tool-button"
              >
                <X size={16} />
              </button>
            </div>
            <form onSubmit={submitRecommendation} className="mt-4 space-y-3 text-xs">
              <label className="block font-medium text-ink-2">
                X / Bluesky 账号 Handle *
                <input
                  required
                  value={recHandle}
                  onChange={(e) => setRecHandle(e.target.value)}
                  placeholder="例如：@AnthropicAI 或 karpathy"
                  className="mt-1 h-9 w-full rounded-lg border border-line-strong bg-surface px-3 text-sm text-ink"
                />
              </label>
              <div className="grid grid-cols-2 gap-2.5">
                <label className="block font-medium text-ink-2">
                  显示名称
                  <input
                    value={recName}
                    onChange={(e) => setRecName(e.target.value)}
                    placeholder="如 Andrej Karpathy"
                    className="mt-1 h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink"
                  />
                </label>
                <label className="block font-medium text-ink-2">
                  角色分类
                  <select
                    value={recRole}
                    onChange={(e) => setRecRole(e.target.value)}
                    className="mt-1 h-9 w-full rounded-lg border border-line bg-surface px-2 text-sm text-ink"
                  >
                    {ROLE_TABS.filter((r) => r.key !== "all").map((r) => (
                      <option key={r.key} value={r.key}>
                        {r.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label className="block font-medium text-ink-2">
                所属机构（可选）
                <input
                  value={recOrg}
                  onChange={(e) => setRecOrg(e.target.value)}
                  placeholder="如 OpenAI / 独立开发者"
                  className="mt-1 h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink"
                />
              </label>
              <label className="block font-medium text-ink-2">
                推荐理由（可选）
                <textarea
                  rows={2}
                  value={recReason}
                  onChange={(e) => setRecReason(e.target.value)}
                  placeholder="经常首发哪些有价值的 AI 进展或实测？"
                  className="mt-1 w-full rounded-lg border border-line bg-surface p-2.5 text-sm text-ink"
                />
              </label>
              {recMessage && (
                <p className={recMessage.ok ? "text-emerald-700 dark:text-emerald-300" : "text-rose-600"}>
                  {recMessage.text}
                </p>
              )}
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowRecommendModal(false)}
                  className="h-9 rounded-lg border border-line px-3.5 font-medium text-ink-2"
                >
                  取消
                </button>
                <button
                  type="submit"
                  className="inline-flex h-9 items-center gap-1 rounded-lg bg-accent px-4 font-semibold text-white"
                >
                  <Plus size={14} />
                  提交推荐
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Admin Single X Thread URL Ingest Modal */}
      {!PUBLIC_SITE && showFetchUrlModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="收录单条 X 推文或串推"
          className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4"
        >
          <div className="page-panel w-full max-w-md p-5 shadow-elevated">
            <div className="flex items-center justify-between border-b border-line pb-3">
              <h2 className="text-base font-bold text-ink">一键收录 X 推文 / 串推</h2>
              <button type="button" onClick={() => setShowFetchUrlModal(false)} className="tool-button">
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleAdminFetchUrl} className="mt-4 space-y-3 text-xs">
              <p className="text-ink-2">
                粘贴任意公开 X / Twitter 推文链接，自动抓取作者完整串推（Thread）、媒体与引用内容并翻译入库：
              </p>
              <input
                type="url"
                required
                value={xUrlInput}
                onChange={(e) => setXUrlInput(e.target.value)}
                placeholder="https://x.com/AnthropicAI/status/..."
                className="h-9 w-full rounded-lg border border-line-strong bg-surface px-3 text-sm text-ink"
              />
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setShowFetchUrlModal(false)}
                  className="h-9 rounded-lg border border-line px-3.5 font-medium text-ink-2"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={fetchingXUrl}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-4 font-semibold text-white disabled:opacity-50"
                >
                  {fetchingXUrl ? <LoaderCircle size={14} className="animate-spin" /> : <Link2 size={14} />}
                  {fetchingXUrl ? "抓取翻译中…" : "立即收录"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Admin Batch Import Modal */}
      {!PUBLIC_SITE && showBatchModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="批量导入监测账号"
          className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4"
        >
          <div className="page-panel w-full max-w-lg p-5 shadow-elevated">
            <div className="flex items-center justify-between border-b border-line pb-3">
              <h2 className="text-base font-bold text-ink">批量导入监测账号（最多 500 个/批）</h2>
              <button type="button" onClick={() => setShowBatchModal(false)} className="tool-button">
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleBatchImport} className="mt-4 space-y-3 text-xs">
              <p className="text-ink-2">
                每行一个账号，格式：<code className="rounded bg-subtle px-1">handle, 名称, 角色(company/founder/researcher/developer/blogger/investor/cn_creator), 机构</code>（也可仅填 handle）：
              </p>
              <textarea
                rows={7}
                required
                value={batchText}
                onChange={(e) => setBatchText(e.target.value)}
                placeholder={"AnthropicAI, Anthropic, company, Anthropic\nsama, Sam Altman, founder, OpenAI\nkarpathy, Andrej Karpathy, researcher, Eureka Labs"}
                className="w-full rounded-lg border border-line-strong bg-surface p-3 font-mono text-xs text-ink"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowBatchModal(false)}
                  className="h-9 rounded-lg border border-line px-3.5 font-medium text-ink-2"
                >
                  取消
                </button>
                <button
                  type="submit"
                  className="h-9 rounded-lg bg-accent px-4 font-semibold text-white"
                >
                  立即导入
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Quick Inline Post Remix Drawer */}
      <QuickRemixDrawer
        posts={remixPosts}
        initialPlatform={remixPlatform}
        onClose={() => setRemixPosts([])}
        onOpenStudio={(selectedPosts, skillSlug, extras) => {
          sendPostsToStudio(selectedPosts, skillSlug, extras);
        }}
      />
    </div>
  );
}
