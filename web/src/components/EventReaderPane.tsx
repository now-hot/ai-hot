"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { usePersonalAI } from "@/components/PersonalAI";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import {
  AlertTriangle,
  ArrowDownUp,
  ArrowRight,
  ArrowUpRight,
  Bookmark,
  BookMarked,
  Check,
  Clock,
  Copy,
  ExternalLink,
  FileText,
  GitBranch,
  GitFork,
  Layers3,
  Lightbulb,
  Link2,
  MessageCircle,
  MessageSquareQuote,
  Newspaper,
  PenTool,
  Plus,
  RefreshCw,
  Save,
  Scissors,
  Send,
  ShieldCheck,
  Sparkles,
  Star,
  Terminal,
  Trash2,
  Wand2,
} from "lucide-react";
import {
  QuickRemixDrawer,
  eventDetailToRemixPost,
  type RemixPlatformKey,
} from "@/components/QuickRemixDrawer";
import {
  ADMIN_BASE,
  CATEGORY_LABELS,
  CREDIBILITY_META,
  PUBLIC_SITE,
  ROLE_LABELS,
  STANCE_META,
  apiFetch,
  formatCompactNumber,
  formatRelativeTime,
} from "@/lib/api";
import {
  clearStudioBundle,
  deleteLocalEventNote,
  getOpinionQuoteKey,
  readLocalEventNote,
  readLocalPostsForEvent,
  saveLocalEventNote,
  saveStudioBriefSnapshot,
  writeStudioBundle,
} from "@/lib/eventDraftBundle";
import { fetchJsonCached } from "@/lib/clientCache";
import type { EventCard, EventDetail, EventNote, ExpressPostItem, LinkedPostSummary, OpinionQuote, RelatedRepoMini } from "@/lib/types";
import { saveReadingState, useReadingState } from "@/lib/reading";

type ReaderTab = "facts" | "sources" | "opinions" | "reflections" | "network";
type BodyLangMode = "zh" | "original" | "bilingual";
type StanceFilter = "全部" | "实测反馈" | "批判质疑" | "其他观点";

const STANCE_FILTERS: StanceFilter[] = ["全部", "实测反馈", "批判质疑", "其他观点"];

const FLAGSHIP_CHANNELS = [
  {
    platform: "wechat",
    name: "微信公众号",
    desc: "深度图文 / 长文解析",
    icon: MessageCircle,
    iconClass: "text-emerald-600 dark:text-emerald-400",
  },
  {
    platform: "toutiao",
    name: "今日头条",
    desc: "清晰快讯 / 观点资讯",
    icon: Newspaper,
    iconClass: "text-red-500 dark:text-red-400",
  },
  {
    platform: "x_post",
    name: "X 单帖",
    desc: "高密度短评 / 单条输出",
    icon: Send,
    iconClass: "text-ink",
  },
  {
    platform: "x_thread",
    name: "X 串帖",
    desc: "结构化长串 / 逐条拆解",
    icon: Layers3,
    iconClass: "text-ink",
  },
] as const;

const EXTRA_SKILLS = [
  { slug: "xiaohongshu-card", label: "小红书笔记" },
  { slug: "short-video-script", label: "短视频口播" },
  { slug: "github-repo-review", label: "开源项目测评" },
  { slug: "daily-morning-brief", label: "社群情报速递" },
];

const POST_STATUS_META: Record<string, { label: string; badgeClass: string }> = {
  draft: {
    label: "草稿",
    badgeClass: "border-stone-400/35 bg-stone-500/10 text-stone-700 dark:text-stone-300",
  },
  ready: {
    label: "待发布",
    badgeClass: "border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  },
  published: {
    label: "已发布",
    badgeClass: "border-emerald-600/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
  },
  archived: {
    label: "已归档",
    badgeClass: "border-indigo-500/35 bg-indigo-500/10 text-indigo-800 dark:text-indigo-300",
  },
};

function safeExternalUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : null;
}

function normalizeComparableText(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

function derivePlatformLabel(platform?: string, source?: string, url?: string): string {
  const combined = `${platform || ""} ${source || ""} ${url || ""}`.toLowerCase();
  if (/hacker\s*news|\bhn\b|news\.ycombinator\.com/.test(combined)) return "HN";
  if (/reddit\.com|\breddit\b|\br\//.test(combined)) return "Reddit";
  if (/v2ex/.test(combined)) return "V2EX";
  if (/bluesky|bsky\.app/.test(combined)) return "Bluesky";
  if (/(?:^|[\s/·])x(?:\.com|\b)|twitter\.com|\btwitter\b/.test(combined)) return "X";
  if (/lobste\.rs|lobsters/.test(combined)) return "Lobsters";
  if (/github\.com|github/.test(combined)) return "GitHub";
  if (/juejin|掘金/.test(combined)) return "掘金";
  if (/substack|medium\.com|dev\.to|blog|newsletter|专栏|simonwillison/.test(combined)) return "专栏";
  if (platform && platform.trim()) return platform.trim();
  if (source && source.trim()) return source.trim();
  return "社区";
}

function formatCitationPlatform(platformLabel: string, source?: string): string {
  if (platformLabel === "HN") return "Hacker News";
  if (platformLabel === "X") return "X";
  if (source && source.trim() && source.trim().toLowerCase() !== platformLabel.toLowerCase()) {
    return source.trim();
  }
  return platformLabel;
}

function deriveStanceBucket(stance?: string): Exclude<StanceFilter, "全部"> {
  const s = (stance || "").trim();
  if (s === "批判质疑" || /质疑|批判|反方|风险/.test(s)) return "批判质疑";
  if (
    s === "一线实测" ||
    s === "实测反馈" ||
    s === "实测与专栏" ||
    s === "成本与工程" ||
    /实测|反馈|工程/.test(s)
  ) {
    return "实测反馈";
  }
  return "其他观点";
}

function sameNumberSet(a: number[], b: number[]): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].sort((x, y) => x - y);
  const sb = [...b].sort((x, y) => x - y);
  return sa.every((v, i) => v === sb[i]);
}

function sameStringSet(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].sort();
  const sb = [...b].sort();
  return sa.every((v, i) => v === sb[i]);
}

export function EventReaderPane({
  event,
  onEventUpdated,
  onSelectEventId,
  onSelectEntity,
  showStandaloneLink = false,
}: {
  event: EventDetail;
  onEventUpdated: (next: EventDetail) => void;
  onSelectEventId?: (id: string) => void;
  onSelectEntity?: (entity: string) => void;
  showStandaloneLink?: boolean;
}) {
  const { push } = usePageNavigation();
  const [activeTab, setActiveTab] = useState<ReaderTab>("facts");
  const [bodyLang, setBodyLang] = useState<BodyLangMode>("zh");
  const [timelineExcerptLang, setTimelineExcerptLang] = useState<Record<string, "zh" | "original">>({});
  const [platformFilter, setPlatformFilter] = useState<string>("全部");
  const [stanceFilter, setStanceFilter] = useState<StanceFilter>("全部");
  const [quoteLangMap, setQuoteLangMap] = useState<Record<string, "zh" | "en">>({});
  const [newestFirst, setNewestFirst] = useState(false);
  const [allSources, setAllSources] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const personal = usePersonalAI();
  const [personalAnalysis, setPersonalAnalysis] = useState("");
  const personalRequest = useRef<AbortController | null>(null);
  useEffect(() => {
    setPersonalAnalysis("");
    setAnalyzing(false);
    return () => personalRequest.current?.abort();
  }, [event.id, personal.generate]);
  const [archiving, setArchiving] = useState(false);
  const [splittingId, setSplittingId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const copyTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(copyTimer.current), []);
  const [adoptedId, setAdoptedId] = useState<string | null>(null);
  const adoptTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(adoptTimer.current), []);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Three-layer user note & material selection state (admin uses backend EventNote; PUBLIC_SITE uses localStorage)
  const initialNote = !PUBLIC_SITE ? event.user_note ?? null : null;
  const [myReflection, setMyReflection] = useState<string>(initialNote?.my_reflection ?? "");
  const [selectedFactIndices, setSelectedFactIndices] = useState<number[]>(
    initialNote?.selected_fact_indices ?? []
  );
  const [selectedQuoteKeys, setSelectedQuoteKeys] = useState<string[]>(
    initialNote?.selected_quote_keys ?? []
  );
  const [savedSnapshot, setSavedSnapshot] = useState<{
    my_reflection: string;
    selected_fact_indices: number[];
    selected_quote_keys: string[];
    updated_at: string | null;
  }>({
    my_reflection: initialNote?.my_reflection ?? "",
    selected_fact_indices: initialNote?.selected_fact_indices ?? [],
    selected_quote_keys: initialNote?.selected_quote_keys ?? [],
    updated_at: initialNote?.updated_at ?? null,
  });
  const [savingNote, setSavingNote] = useState(false);
  const [noteStatus, setNoteStatus] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [localLinkedPosts, setLocalLinkedPosts] = useState<LinkedPostSummary[]>([]);
  const [remixOpen, setRemixOpen] = useState<RemixPlatformKey | null>(null);
  const selectionSaveTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(selectionSaveTimer.current), []);

  // Hydrate client-side localStorage note & linked posts in PUBLIC_SITE mode without SSR hydration mismatch
  useEffect(() => {
    if (!PUBLIC_SITE) return;
    const localNote = readLocalEventNote(event.id);
    if (localNote) {
      setMyReflection(localNote.my_reflection);
      setSelectedFactIndices(localNote.selected_fact_indices);
      setSelectedQuoteKeys(localNote.selected_quote_keys);
      setSavedSnapshot({
        my_reflection: localNote.my_reflection,
        selected_fact_indices: localNote.selected_fact_indices,
        selected_quote_keys: localNote.selected_quote_keys,
        updated_at: localNote.updated_at,
      });
    } else {
      setMyReflection("");
      setSelectedFactIndices([]);
      setSelectedQuoteKeys([]);
      setSavedSnapshot({
        my_reflection: "",
        selected_fact_indices: [],
        selected_quote_keys: [],
        updated_at: null,
      });
    }
    const refreshLocalPosts = () => setLocalLinkedPosts(readLocalPostsForEvent(event.id));
    refreshLocalPosts();
    window.addEventListener("focus", refreshLocalPosts);
    window.addEventListener("storage", refreshLocalPosts);
    return () => {
      window.removeEventListener("focus", refreshLocalPosts);
      window.removeEventListener("storage", refreshLocalPosts);
    };
  }, [event.id]);

  // Keep admin/local mode synced if parent refreshes event.user_note cleanly while not dirty
  const noteDirty =
    myReflection !== savedSnapshot.my_reflection ||
    !sameNumberSet(selectedFactIndices, savedSnapshot.selected_fact_indices) ||
    !sameStringSet(selectedQuoteKeys, savedSnapshot.selected_quote_keys);

  useEffect(() => {
    if (PUBLIC_SITE || !event.user_note || noteDirty) return;
    if (event.user_note.updated_at !== savedSnapshot.updated_at) {
      setMyReflection(event.user_note.my_reflection);
      setSelectedFactIndices(event.user_note.selected_fact_indices);
      setSelectedQuoteKeys(event.user_note.selected_quote_keys);
      setSavedSnapshot({
        my_reflection: event.user_note.my_reflection,
        selected_fact_indices: event.user_note.selected_fact_indices,
        selected_quote_keys: event.user_note.selected_quote_keys,
        updated_at: event.user_note.updated_at,
      });
    }
  }, [event.user_note, noteDirty, savedSnapshot.updated_at]);

  const flags = useReadingState().get(event.id);
  const bookmarked = PUBLIC_SITE ? !!flags?.bookmarked : event.bookmarked;
  const isRead = PUBLIC_SITE ? !!flags?.is_read : event.is_read;

  const cred = CREDIBILITY_META[event.credibility_status] || CREDIBILITY_META.unverified;
  const catLabel = CATEGORY_LABELS[event.category] || event.category;
  const brief = event.deep_brief_json;
  const repo = brief?.repo_intel;
  const ai = event.ai_analysis_json;
  const title = event.title_zh || event.title;

  // Clear Origin Labeling for Header Summary: NEVER conflate AI summaries with source excerpts
  const aiOneLiner = (ai?.one_liner_zh || ai?.core_change || "").trim();
  const sourceOneLiner = (
    event.summary_zh ||
    event.summary ||
    brief?.core_value_zh ||
    brief?.one_liner_zh ||
    ""
  ).trim();
  const useAiSummary = Boolean(aiOneLiner && aiOneLiner !== title.trim());
  const summaryOrigin: "ai" | "source" = useAiSummary ? "ai" : "source";
  const summary = useAiSummary
    ? aiOneLiner
    : sourceOneLiner && sourceOneLiner !== title.trim()
      ? sourceOneLiner
      : "";

  const bullets =
    ai?.verified_facts && ai.verified_facts.length > 0
      ? ai.verified_facts
      : brief?.key_takeaways_zh || [];

  // Layer 1: Fact paragraphs with stable indices aligned 1-to-1 with detailed_paragraphs_original
  const factParagraphs = useMemo(() => {
    const zhList = brief?.detailed_paragraphs_zh?.length
      ? brief.detailed_paragraphs_zh
      : [event.summary_zh || event.summary || ""];
    const origList = brief?.detailed_paragraphs_zh?.length
      ? brief.detailed_paragraphs_original || []
      : event.summary && event.summary !== event.summary_zh
        ? [event.summary]
        : [];
    const items: {
      index: number;
      zh: string;
      original: string;
      hasDistinctOriginal: boolean;
    }[] = [];
    for (let idx = 0; idx < zhList.length; idx++) {
      const zh = (zhList[idx] || "").trim();
      const orig = (origList[idx] || "").trim();
      if (!zh && !orig) continue;
      if (zh === title.trim() && !orig) continue;
      const hasDistinctOriginal =
        Boolean(orig) && normalizeComparableText(orig) !== normalizeComparableText(zh);
      items.push({ index: idx, zh: zh || orig, original: orig, hasDistinctOriginal });
    }
    return items;
  }, [brief?.detailed_paragraphs_zh, brief?.detailed_paragraphs_original, event.summary_zh, event.summary, title]);

  // Keep the indexed source paragraphs intact for saved notes and Studio selections.
  const showExcerpt = useMemo(() => {
    if (!summary || summaryOrigin !== "source") return false;
    const excerpt = summary.replace(/\s+/g, "").replace(/(?:…+|\.{3,})$/, "");
    return !!excerpt && !factParagraphs.map(p => p.zh).join("").replace(/\s+/g, "").includes(excerpt);
  }, [summary, summaryOrigin, factParagraphs]);

  const hasOriginals = useMemo(
    () => factParagraphs.some((p) => p.hasDistinctOriginal),
    [factParagraphs]
  );

  // Reset bodyLang if current event has no distinct originals
  useEffect(() => {
    if (!hasOriginals && bodyLang !== "zh") {
      setBodyLang("zh");
    }
  }, [hasOriginals, bodyLang]);

  const factBullets = bullets.filter(
    (item) => item.trim() !== summary && !factParagraphs.some((p) => p.zh.includes(item.trim()))
  );

  const timeline = [...event.timeline].sort(
    (a, b) => (Date.parse(a.item.published_at) - Date.parse(b.item.published_at)) * (newestFirst ? -1 : 1)
  );

  // Layer 2: Strictly traceable third-party human comments & discussions (NO AI omissions or AI perspectives!)
  const normalizedOpinions = useMemo(() => {
    const rawOpinions = brief?.opinion_synthesis || [];
    return rawOpinions.map((op, idx) => {
      const quoteKey = getOpinionQuoteKey(op, idx);
      const platformLabel = derivePlatformLabel(op.platform, op.source, op.url);
      const stanceBucket = deriveStanceBucket(op.stance);
      const hasDistinctEn =
        Boolean(op.quote_en?.trim()) &&
        normalizeComparableText(op.quote_en || "") !== normalizeComparableText(op.quote_zh || "");
      return {
        ...op,
        key: quoteKey,
        platformLabel,
        stanceBucket,
        hasDistinctEn,
      };
    });
  }, [brief?.opinion_synthesis]);

  // Uncovered related discussions converted into quotable third-party entries
  const uncoveredDiscussions = useMemo(() => {
    const opinionUrls = new Set(
      normalizedOpinions
        .map((o) => (o.url || "").trim().replace(/\/+$/, "").toLowerCase())
        .filter(Boolean)
    );
    return (event.related_discussions || [])
      .filter((d) => {
        const u1 = (d.discussion_url || "").trim().replace(/\/+$/, "").toLowerCase();
        const u2 = (d.canonical_url || "").trim().replace(/\/+$/, "").toLowerCase();
        return (!u1 || !opinionUrls.has(u1)) && (!u2 || !opinionUrls.has(u2));
      })
      .map((d) => {
        const link = d.discussion_url || d.canonical_url;
        const platformLabel = derivePlatformLabel(undefined, d.source_name, link);
        const quoteZh = (d.excerpt_zh || d.title_zh || d.title || "").trim();
        const quoteEnRaw =
          d.excerpt && d.excerpt !== d.excerpt_zh
            ? d.excerpt.trim()
            : d.title !== d.title_zh
              ? d.title.trim()
              : undefined;
        const quote: OpinionQuote = {
          key: `disc:${d.id}`,
          stance: "社区讨论",
          author: d.author || d.source_name,
          source: d.source_name,
          platform: platformLabel,
          quote_zh: quoteZh,
          quote_en: quoteEnRaw,
          url: link,
          points: d.raw_metrics_json?.points ?? null,
          replies: d.raw_metrics_json?.num_comments ?? undefined,
        };
        return {
          raw: d,
          quote,
          key: quote.key!,
          platformLabel,
        };
      });
  }, [event.related_discussions, normalizedOpinions]);

  const availablePlatforms = useMemo(() => {
    const counts = new Map<string, number>();
    for (const op of normalizedOpinions) {
      counts.set(op.platformLabel, (counts.get(op.platformLabel) || 0) + 1);
    }
    for (const d of uncoveredDiscussions) {
      counts.set(d.platformLabel, (counts.get(d.platformLabel) || 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
  }, [normalizedOpinions, uncoveredDiscussions]);

  const filteredOpinions = useMemo(() => {
    return normalizedOpinions.filter((op) => {
      if (platformFilter !== "全部" && op.platformLabel !== platformFilter) return false;
      if (stanceFilter !== "全部" && op.stanceBucket !== stanceFilter) return false;
      return true;
    });
  }, [normalizedOpinions, platformFilter, stanceFilter]);

  const filteredDiscussions = useMemo(() => {
    if (stanceFilter !== "全部" && stanceFilter !== "其他观点") return [];
    return uncoveredDiscussions.filter(
      (d) => platformFilter === "全部" || d.platformLabel === platformFilter
    );
  }, [uncoveredDiscussions, platformFilter, stanceFilter]);

  // Layer 3: AI / Rule Reference Hints (Strictly separated from User Reflection and Third-Party Quotes)
  const reflections = useMemo(() => {
    if (ai?.original_reflections && ai.original_reflections.length > 0) {
      return ai.original_reflections.map((r) => ({
        ...r,
        source: r.source || "ai_hint",
      }));
    }
    return (brief?.original_reflections || []).map((r) => ({
      ...r,
      source: r.source || "rule_hint",
    }));
  }, [ai?.original_reflections, brief?.original_reflections]);

  const recommendedAngles =
    ai?.recommended_post_angles && ai.recommended_post_angles.length > 0
      ? ai.recommended_post_angles
      : brief?.recommended_post_angles || [];

  const linkedPosts: LinkedPostSummary[] = PUBLIC_SITE
    ? localLinkedPosts
    : event.linked_posts || [];

  // Resolve selected materials cleanly for counter pills and StudioMaterialBundle
  const selectedFactsList = useMemo(() => {
    const picked: string[] = [];
    const seen = new Set<number>();
    for (const idx of selectedFactIndices) {
      if (seen.has(idx)) continue;
      seen.add(idx);
      const match = factParagraphs.find((p) => p.index === idx);
      if (match) picked.push(match.zh);
    }
    return picked;
  }, [selectedFactIndices, factParagraphs]);

  const selectedQuotesList = useMemo(() => {
    const byKey = new Map<string, OpinionQuote>();
    for (const op of normalizedOpinions) {
      byKey.set(op.key, {
        key: op.key,
        stance: op.stance,
        author: op.author,
        source: op.source,
        platform: op.platform || op.platformLabel,
        quote_zh: op.quote_zh,
        quote_en: op.quote_en,
        url: op.url,
        points: op.points,
        replies: op.replies,
      });
    }
    for (const d of uncoveredDiscussions) {
      byKey.set(d.key, d.quote);
    }
    const picked: OpinionQuote[] = [];
    const seen = new Set<string>();
    for (const key of selectedQuoteKeys) {
      if (seen.has(key)) continue;
      seen.add(key);
      const q = byKey.get(key);
      if (q) picked.push(q);
    }
    return picked;
  }, [selectedQuoteKeys, normalizedOpinions, uncoveredDiscussions]);

  const hasMaterialSelection =
    selectedFactIndices.length > 0 ||
    selectedQuoteKeys.length > 0 ||
    myReflection.trim().length > 0;

  // Strictly real third-party count (no AI omissions or AI perspectives!)
  const opinionCount = normalizedOpinions.length + uncoveredDiscussions.length;
  const eventRef = useRef(event);
  eventRef.current = event;
  const [relatedLoaded, setRelatedLoaded] = useState(
    () => !showStandaloneLink || (event.related_events?.length ?? 0) > 0 || (event.related_repos?.length ?? 0) > 0
  );
  const [loadingRelated, setLoadingRelated] = useState(false);

  useEffect(() => {
    setRelatedLoaded(
      !showStandaloneLink || (event.related_events?.length ?? 0) > 0 || (event.related_repos?.length ?? 0) > 0
    );
    setLoadingRelated(false);
  }, [event.id, showStandaloneLink]);

  useEffect(() => {
    if (!showStandaloneLink || activeTab !== "network" || relatedLoaded) return;
    const controller = new AbortController();
    setLoadingRelated(true);
    fetchJsonCached<{ event_id: string; related_events: EventCard[]; related_repos: RelatedRepoMini[] }>(
      `/api/events/${encodeURIComponent(event.id)}/related`,
      { freshMs: 60_000, signal: controller.signal }
    )
      .then((data) => {
        if (controller.signal.aborted) return;
        setRelatedLoaded(true);
        const latest = eventRef.current;
        if (latest.id !== event.id) return;
        onEventUpdated({
          ...latest,
          related_events: data.related_events ?? [],
          related_repos: data.related_repos ?? [],
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) setRelatedLoaded(true);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingRelated(false);
      });
    return () => controller.abort();
  }, [showStandaloneLink, activeTab, relatedLoaded, event.id]);

  const networkCount =
    event.entities_json.length + (event.related_events?.length || 0) + (event.related_repos?.length || 0);
  const sidebar = !showStandaloneLink && networkCount > 0;

  useEffect(() => {
    if (!sidebar || activeTab !== "network") return;
    const desktop = window.matchMedia("(min-width: 1024px)");
    function resetTab() {
      if (desktop.matches) setActiveTab("facts");
    }
    desktop.addEventListener("change", resetTab);
    return () => desktop.removeEventListener("change", resetTab);
  }, [sidebar, activeTab]);

  async function persistNote(
    next: {
      my_reflection: string;
      selected_fact_indices: number[];
      selected_quote_keys: string[];
    },
    silent = false
  ) {
    if (PUBLIC_SITE) {
      const now = new Date().toISOString();
      const noteObj: EventNote = {
        event_id: event.id,
        my_reflection: next.my_reflection,
        selected_fact_indices: next.selected_fact_indices,
        selected_quote_keys: next.selected_quote_keys,
        updated_at: now,
      };
      saveLocalEventNote(noteObj);
      setSavedSnapshot({
        my_reflection: noteObj.my_reflection,
        selected_fact_indices: noteObj.selected_fact_indices,
        selected_quote_keys: noteObj.selected_quote_keys,
        updated_at: now,
      });
      if (!silent) {
        setNoteStatus({ type: "ok", text: "感悟与素材已保存在此浏览器。" });
      }
      return;
    }

    if (!silent) {
      setSavingNote(true);
      setNoteStatus(null);
    }
    try {
      const res = await apiFetch(`/api/events/${event.id}/note`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(next),
      });
      if (!res.ok) {
        if (!silent) setNoteStatus({ type: "err", text: "保存感悟失败，请稍后重试。" });
        return;
      }
      const saved: EventNote = await res.json();
      setSavedSnapshot({
        my_reflection: saved.my_reflection,
        selected_fact_indices: saved.selected_fact_indices,
        selected_quote_keys: saved.selected_quote_keys,
        updated_at: saved.updated_at,
      });
      onEventUpdated({ ...event, user_note: saved });
      if (!silent) {
        setNoteStatus({ type: "ok", text: "感悟与已选素材已保存。" });
      }
    } catch {
      if (!silent) setNoteStatus({ type: "err", text: "无法连接后端，感悟暂未保存。" });
    } finally {
      if (!silent) setSavingNote(false);
    }
  }

  function scheduleSelectionPersist(nextFacts: number[], nextQuotes: string[]) {
    if (PUBLIC_SITE) {
      void persistNote(
        {
          my_reflection: myReflection,
          selected_fact_indices: nextFacts,
          selected_quote_keys: nextQuotes,
        },
        true
      );
      return;
    }
    window.clearTimeout(selectionSaveTimer.current);
    selectionSaveTimer.current = window.setTimeout(() => {
      void persistNote(
        {
          my_reflection: myReflection,
          selected_fact_indices: nextFacts,
          selected_quote_keys: nextQuotes,
        },
        true
      );
    }, 500);
  }

  function toggleFactSelection(index: number) {
    const nextFacts = selectedFactIndices.includes(index)
      ? selectedFactIndices.filter((i) => i !== index)
      : [...selectedFactIndices, index].sort((a, b) => a - b);
    setSelectedFactIndices(nextFacts);
    scheduleSelectionPersist(nextFacts, selectedQuoteKeys);
  }

  function toggleQuoteSelection(quoteKey: string) {
    const nextQuotes = selectedQuoteKeys.includes(quoteKey)
      ? selectedQuoteKeys.filter((k) => k !== quoteKey)
      : [...selectedQuoteKeys, quoteKey];
    setSelectedQuoteKeys(nextQuotes);
    scheduleSelectionPersist(selectedFactIndices, nextQuotes);
  }

  async function handleClearNote() {
    setMyReflection("");
    setNoteStatus(null);
    if (selectedFactIndices.length === 0 && selectedQuoteKeys.length === 0) {
      if (PUBLIC_SITE) {
        deleteLocalEventNote(event.id);
        setSavedSnapshot({
          my_reflection: "",
          selected_fact_indices: [],
          selected_quote_keys: [],
          updated_at: null,
        });
        setNoteStatus({ type: "ok", text: "已清空本条事件的本地感悟。" });
        return;
      }
      setSavingNote(true);
      try {
        const res = await apiFetch(`/api/events/${event.id}/note`, { method: "DELETE" });
        if (res.ok) {
          setSavedSnapshot({
            my_reflection: "",
            selected_fact_indices: [],
            selected_quote_keys: [],
            updated_at: null,
          });
          onEventUpdated({ ...event, user_note: null });
          setNoteStatus({ type: "ok", text: "已清空感悟。" });
        }
      } finally {
        setSavingNote(false);
      }
      return;
    }
    await persistNote({
      my_reflection: "",
      selected_fact_indices: selectedFactIndices,
      selected_quote_keys: selectedQuoteKeys,
    });
  }

  function adoptHintToReflection(key: string, text: string) {
    const trimmed = text.trim();
    if (!trimmed) return;
    setMyReflection((prev) => {
      const current = prev.trim();
      if (!current) return trimmed;
      if (current.includes(trimmed)) return prev;
      return `${current}\n\n${trimmed}`;
    });
    setNoteStatus(null);
    setAdoptedId(key);
    window.clearTimeout(adoptTimer.current);
    adoptTimer.current = window.setTimeout(() => setAdoptedId(null), 1600);
  }

  function packStudioBundle() {
    if (
      selectedFactsList.length > 0 ||
      selectedQuotesList.length > 0 ||
      myReflection.trim().length > 0
    ) {
      writeStudioBundle({
        eventId: event.id,
        eventTitle: title,
        selectedFacts: selectedFactsList,
        selectedQuotes: selectedQuotesList,
        myReflection: myReflection.trim(),
        createdAt: Date.now(),
      });
    } else {
      clearStudioBundle();
    }
    if (noteDirty) {
      void persistNote(
        {
          my_reflection: myReflection,
          selected_fact_indices: selectedFactIndices,
          selected_quote_keys: selectedQuoteKeys,
        },
        true
      );
    }
  }

  function navigateToStudioWithBundle(options?: { platform?: string; skill?: string }) {
    packStudioBundle();
    const params = new URLSearchParams({ event: event.id });
    if (options?.platform) params.set("platform", options.platform);
    if (options?.skill) params.set("skill", options.skill);
    push(`/studio?${params.toString()}`);
  }

  async function toggleState(patch: { bookmarked?: boolean; is_read?: boolean }) {
    if (PUBLIC_SITE) return saveReadingState(event, patch);
    try {
      const response = await apiFetch(`/api/events/${event.id}/state`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      if (!response.ok) throw new Error();
      const { bookmarked, is_read } = await response.json();
      onEventUpdated({ ...event, bookmarked, is_read });
    } catch {
      setFeedback({ type: "err", text: "未能保存阅读状态，请稍后重试。" });
    }
  }

  async function handleDeepEnrich() {
    setEnriching(true);
    setFeedback(null);
    try {
      const res = await apiFetch(`/api/events/${event.id}/enrich-deep`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setFeedback({ type: "err", text: data.detail || "深挖原文失败" });
        return;
      }
      onEventUpdated(data);
      setFeedback({
        type: "ok",
        text: data.deep_brief_json?.full_text_fetched ? "已载入原文精读。" : "已根据可用资料整理要点。",
      });
    } catch {
      setFeedback({ type: "err", text: "无法连接后端服务。" });
    } finally {
      setEnriching(false);
    }
  }

  async function handleAnalyzeAI() {
    setAnalyzing(true);
    setFeedback(null);
    if (PUBLIC_SITE) {
      const controller = new AbortController();
      personalRequest.current = controller;
      try {
        const material = {
          title: event.title_zh || event.title,
          summary: event.summary_zh || event.summary,
          reports: event.timeline.slice(0, 8).map(({ item }) => ({
            source: item.source_name,
            title: item.title_zh || item.title,
            excerpt: (item.excerpt_zh || item.excerpt || "").slice(0, 1000),
            date: item.published_at,
          })),
        };
        const answer = await personal.generate(
          "用中文简要解读新闻：说明核心变化、证据与分歧、潜在影响和待确认事项。区分报道事实与推测，不添加材料之外的事实。",
          JSON.stringify(material),
          controller.signal
        );
        if (!controller.signal.aborted) setPersonalAnalysis(answer);
      } catch (error) {
        if (!controller.signal.aborted) {
          setFeedback({ type: "err", text: error instanceof Error ? error.message : "个人 AI 解读失败。" });
        }
      } finally {
        if (personalRequest.current === controller) setAnalyzing(false);
      }
      return;
    }
    try {
      const res = await apiFetch(`/api/events/${event.id}/analyze`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setFeedback({ type: "err", text: data.detail || "AI 精炼失败，请检查设置页配置" });
        return;
      }
      onEventUpdated(data);
      setFeedback({
        type: "ok",
        text: data.ai_analysis_json ? "已载入 AI 分析。" : "本次使用规则提炼，未调用 AI 模型。",
      });
    } catch {
      setFeedback({ type: "err", text: "请求失败，无法连接后端。" });
    } finally {
      setAnalyzing(false);
    }
  }

  async function handleArchiveGlean() {
    setArchiving(true);
    setFeedback(null);
    try {
      const res = await apiFetch(`/api/events/${event.id}/archive-glean`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setFeedback({ type: "err", text: data.detail || "归档失败，请先在设置中配置知拾写入令牌" });
        return;
      }
      onEventUpdated({ ...event, glean_archive: data.archive });
      setFeedback({ type: "ok", text: "已归档到知拾知识库。" });
    } catch {
      setFeedback({ type: "err", text: "归档请求失败。" });
    } finally {
      setArchiving(false);
    }
  }

  async function handleSplitItem(rawItemId: string) {
    if (!confirm("确认将该来源拆分为独立事件？")) return;
    setSplittingId(rawItemId);
    try {
      const res = await apiFetch(`/api/events/${event.id}/split/${rawItemId}`, { method: "POST" });
      if (res.ok) {
        const reload = await apiFetch(`/api/events/${event.id}`, { cache: "no-store" });
        if (reload.ok) onEventUpdated(await reload.json());
      }
    } finally {
      setSplittingId(null);
    }
  }

  async function copyChunk(key: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setFeedback(null);
      setCopiedId(key);
      window.clearTimeout(copyTimer.current);
      copyTimer.current = window.setTimeout(() => setCopiedId(null), 1600);
    } catch {
      setFeedback({ type: "err", text: "无法复制，请检查浏览器的剪贴板权限。" });
    }
  }

  const primaryUrl = safeExternalUrl(event.primary_url);
  const hasAiOrRuleHints =
    Boolean(ai?.omissions?.length) ||
    Boolean(ai?.alternative_perspectives?.length) ||
    reflections.length > 0 ||
    Boolean(ai?.industry_impact || brief?.industry_reflection_zh) ||
    Boolean(ai?.watch_next || brief?.watch_next_zh) ||
    recommendedAngles.length > 0;

  return (
    <article
      className={`min-w-0 [overflow-wrap:anywhere] ${
        sidebar
          ? "lg:grid lg:grid-cols-[minmax(0,1fr)_288px] lg:items-start lg:gap-10 xl:grid-cols-[minmax(0,1fr)_320px] xl:gap-14"
          : ""
      }`}
    >
      <div className="min-w-0 space-y-5">
        <header className="space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-3 text-xs font-medium">
              <span className="text-accent-fg">{catLabel}</span>
              <span className="h-3 w-px bg-line" />
              <span className="inline-flex items-center gap-1.5 text-ink-2">
                <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />
                {cred.label}
              </span>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setRemixOpen("x_thread")}
                className="mr-1 inline-flex h-8 items-center gap-1 rounded-lg border border-accent/35 bg-accent-soft px-2.5 text-xs font-semibold text-accent-fg transition hover:bg-accent hover:text-white"
                title="免配置一键复制二创提示词或站内直出多平台稿件"
              >
                <Wand2 className="h-3.5 w-3.5" />
                <span>一键二创</span>
              </button>
              <button
                type="button"
                className="tool-button h-8 w-8"
                onClick={() => void copyChunk("link", new URL(`/events/${event.id}`, window.location.origin).href)}
                title={copiedId === "link" ? "链接已复制" : "复制事件链接"}
              >
                {copiedId === "link" ? <Check size={16} className="text-accent-fg" /> : <Link2 size={16} />}
              </button>
              <button
                type="button"
                onClick={() => toggleState({ bookmarked: !bookmarked })}
                aria-pressed={bookmarked}
                title={bookmarked ? "取消收藏" : "收藏"}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent-fg"
              >
                <Bookmark className={`h-4 w-4 ${bookmarked ? "fill-current" : ""}`} />
              </button>
              <button
                type="button"
                onClick={() => toggleState({ is_read: !isRead })}
                aria-pressed={isRead}
                title={isRead ? "标为未读" : "标为已读"}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent-fg"
              >
                <Check className="h-4 w-4" />
              </button>
              {!PUBLIC_SITE && (
                <button
                  type="button"
                  disabled={archiving}
                  onClick={handleArchiveGlean}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink disabled:opacity-50"
                  title="归档到知拾"
                >
                  <BookMarked className="h-4 w-4" />
                </button>
              )}
              {showStandaloneLink && (
                <Link
                  href={`/events/${event.id}`}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-ink-3 hover:bg-subtle hover:text-ink"
                  title="在独立页面阅读"
                >
                  <ExternalLink className="h-4 w-4" />
                </Link>
              )}
            </div>
          </div>

          <div className="space-y-2.5">
            <h1 className="font-editorial text-[22px] font-bold leading-[1.4] tracking-tight text-ink sm:text-[26px] xl:text-[28px]">{title}</h1>
            {event.title_zh && event.title_zh !== event.title && (
              <p className="text-[13px] leading-relaxed text-ink-3 sm:text-sm">{event.title}</p>
            )}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
              <span className="font-medium text-ink-2">{event.source_names?.[0] || "AI HOT"}</span>
              <time className="inline-flex items-center gap-1" dateTime={event.last_activity_at}>
                <Clock className="h-3.5 w-3.5" />
                {formatRelativeTime(event.last_activity_at)}
              </time>
              {primaryUrl && (
                <a
                  href={primaryUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 font-medium text-accent-fg hover:underline"
                >
                  阅读原文 <ArrowUpRight className="h-3.5 w-3.5" />
                </a>
              )}
            </div>
          </div>

          {summaryOrigin === "ai" && (
            <div className="rounded-lg border-l-2 border-indigo-500 bg-indigo-500/[0.06] px-4 py-3 dark:bg-indigo-500/10">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="inline-flex items-center gap-1 font-semibold text-indigo-700 dark:text-indigo-300">
                  <Sparkles size={14} />AI 导读
                </span>
                <span className="text-ink-3">{ai?.model_used && `${ai.model_used} · `}仅供参考</span>
              </div>
              <p className="mt-1.5 text-[15px] leading-7 text-ink">{summary}</p>
            </div>
          )}
          {showExcerpt && (
            <details open={summary.length <= 140} className="border-l-2 border-line-strong pl-3">
              <summary className="w-fit cursor-pointer text-xs font-medium text-ink-2 hover:text-accent-fg">原文摘要</summary>
              <p className="mt-1.5 text-[15px] leading-7 text-ink">{summary}</p>
            </details>
          )}
          {!!brief?.hard_signals?.length && (
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs font-medium text-ink-2">
              {brief.hard_signals.slice(0, 4).map((signal, index) => (
                <span key={index}>{signal}</span>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              href={`/studio?event=${encodeURIComponent(event.id)}${repo?.repo ? "&skill=github-repo-review" : ""}`}
              onClick={() => packStudioBundle()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3.5 py-2 text-[13px] font-semibold text-white shadow-action transition hover:opacity-90"
            >
              <PenTool className="h-3.5 w-3.5" />
              写文章 / 发帖
            </Link>

            {PUBLIC_SITE && !personal.configured ? (
              <Link
                href="/settings"
                className="inline-flex items-center gap-1.5 rounded-lg px-2 py-2 text-[13px] font-medium text-ink-2 hover:bg-subtle hover:text-accent-fg"
              >
                <Sparkles className="h-3.5 w-3.5 text-accent" />
                配置个人 AI
              </Link>
            ) : (
              <button
                type="button"
                disabled={analyzing}
                onClick={handleAnalyzeAI}
                title={PUBLIC_SITE ? `使用 ${personal.model}，由服务商计费` : undefined}
                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3.5 py-2 text-[13px] font-semibold text-ink transition hover:border-accent hover:text-accent-fg disabled:opacity-50"
              >
                <Sparkles className={`h-3.5 w-3.5 text-accent ${analyzing ? "animate-spin" : ""}`} />
                {PUBLIC_SITE
                  ? analyzing
                    ? "正在解读..."
                    : personalAnalysis
                      ? "重新解读"
                      : "个人 AI 解读"
                  : analyzing
                    ? "分析中..."
                    : ai
                      ? "重新分析"
                      : "AI 分析"}
              </button>
            )}

            {PUBLIC_SITE && analyzing && (
              <button
                type="button"
                className="text-xs text-ink-2 hover:text-accent-fg"
                onClick={() => personalRequest.current?.abort()}
              >
                取消解读
              </button>
            )}
            {!PUBLIC_SITE && (
              <button
                type="button"
                disabled={enriching}
                onClick={handleDeepEnrich}
                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-2 text-xs font-medium text-ink-2 transition hover:text-ink disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${enriching ? "animate-spin" : ""}`} />
                {enriching ? "抓取中..." : "深挖原文"}
              </button>
            )}
          </div>

          {PUBLIC_SITE && personalAnalysis && (
            <section aria-live="polite" className="border-l-2 border-indigo-500 pl-3">
              <h2 className="break-all text-xs font-semibold text-indigo-700 dark:text-indigo-300">
                个人 AI 解读（非原文事实）· {personal.model}
              </h2>
              <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-ink">
                {personalAnalysis}
              </p>
            </section>
          )}
          {feedback && (
            <div
              role={feedback.type === "ok" ? "status" : "alert"}
              className={`rounded-lg border px-3.5 py-2 text-xs ${
                feedback.type === "ok"
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
                  : "border-rose-500/35 bg-rose-500/10 text-rose-800 dark:text-rose-200"
              }`}
            >
              {feedback.text}
            </div>
          )}
        </header>

        <nav
          aria-label="事件内容"
          className={`z-10 flex items-center justify-between gap-2 overflow-x-auto border-b border-line bg-surface sm:justify-start sm:gap-5 xl:gap-7 ${showStandaloneLink ? "sticky top-0" : "lg:sticky lg:top-[72px]"}`}
        >
          {(
            [
              {
                id: "facts",
                label: "原稿与事实",
                short: "原稿",
                icon: FileText,
                count: selectedFactsList.length > 0 ? selectedFactsList.length : null,
                accentCount: selectedFactsList.length > 0,
              },
              {
                id: "sources",
                label: "来源",
                short: "来源",
                icon: Layers3,
                count: timeline.length,
                accentCount: false,
              },
              {
                id: "opinions",
                label: "第三方评论",
                short: "评论",
                icon: MessageSquareQuote,
                count: opinionCount,
                accentCount: false,
              },
              {
                id: "reflections",
                label: "笔记与成稿",
                short: "笔记",
                icon: Lightbulb,
                count: linkedPosts.length > 0 ? linkedPosts.length : null,
                accentCount: myReflection.trim().length > 0,
              },
              {
                id: "network",
                label: "关联",
                short: "关联",
                icon: Link2,
                count: networkCount,
                accentCount: false,
              },
            ] as const
          )
            .filter(({ id }) => (id !== "network" || showStandaloneLink || networkCount > 0) && (id !== "sources" || timeline.length > 0))
            .map(({ id, label, short, icon: Icon, count, accentCount }) => (
              <button
                key={id}
                type="button"
                aria-pressed={activeTab === id}
                onClick={e => {
                  setActiveTab(id);
                  const nav = e.currentTarget.parentElement;
                  if (nav && nav.getBoundingClientRect().top <= (showStandaloneLink ? 1 : 73)) {
                    nav.nextElementSibling?.scrollIntoView({ block: "start" });
                  }
                }}
                className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap border-b-2 border-transparent py-3 text-sm font-semibold text-ink-2 transition-colors hover:text-ink aria-pressed:border-accent aria-pressed:text-accent-fg sm:gap-1.5 ${
                  sidebar && id === "network" ? "lg:hidden" : ""
                }`}
              >
                <Icon className="hidden h-4 w-4 xl:block" />
                <span className="sm:hidden">{short}</span>
                <span className="hidden sm:inline">{label}</span>
                {count !== null && count > 0 && (
                  <span
                    className={`text-xs font-normal tabular-nums ${id === "network" || id === "reflections" || id === "facts" ? "max-sm:hidden" : ""} ${
                      accentCount ? "rounded-full bg-accent-soft px-1.5 py-0.5 font-semibold text-accent-fg" : ""
                    }`}
                  >
                    {count}
                  </span>
                )}
                {id === "reflections" && count === null && accentCount && (
                  <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-label="已填写感悟" />
                )}
              </button>
            ))}
        </nav>

        <div className={`space-y-5 ${showStandaloneLink ? "scroll-mt-16" : "scroll-mt-14"}`}>
        {hasMaterialSelection && (
          <div className={`sticky z-[9] flex flex-wrap items-center justify-between gap-2 rounded-lg border border-accent/20 bg-accent-soft px-3 py-2 text-xs shadow-card ${showStandaloneLink ? "top-11" : "top-[145px] lg:top-[116px]"}`}>
            <div role="status" className="flex flex-wrap items-center gap-x-2 gap-y-1 font-medium text-ink">
              <span className="text-accent-fg">已选</span>
              <span className="tabular-nums">原稿 {selectedFactsList.length}</span>
              <span className="tabular-nums">评论 {selectedQuotesList.length}</span>
              {myReflection.trim() && <span>含笔记</span>}
            </div>
            <div className="flex items-center gap-2">
              {activeTab !== "reflections" && (
                <button
                  type="button"
                  onClick={() => setActiveTab("reflections")}
                  className="hidden rounded-lg bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-2 hover:text-accent-fg xl:inline-flex"
                >
                  写笔记
                </button>
              )}
              <button
                type="button"
                onClick={() => navigateToStudioWithBundle()}
                className="inline-flex items-center gap-1 rounded-lg bg-accent px-2.5 py-1.5 text-xs font-semibold text-white transition hover:opacity-90"
              >
                带入工坊
                <ArrowRight size={14} />
              </button>
            </div>
          </div>
        )}

        {/* ==================== TAB 1: 原稿与事实 ==================== */}
        {activeTab === "facts" && (
          <div className="space-y-6">
            {factBullets.length > 0 && (
              <section>
                <h2 className="mb-3 flex items-center gap-2 text-base font-semibold text-ink">
                  <ShieldCheck className="h-4 w-4 text-accent-fg" />
                  {ai?.verified_facts?.length ? "已核实要点" : "内容要点"}
                </h2>
                <ol className="ml-5 list-decimal space-y-2 text-[15px] leading-7 text-ink marker:font-semibold marker:text-accent-fg">
                  {factBullets.slice(0, 5).map((item, idx) => (
                    <li key={idx} className="pl-1">
                      {item}
                    </li>
                  ))}
                </ol>
              </section>
            )}

            {factParagraphs.length > 0 && (
              <section className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-semibold text-ink">
                      {event.content_kind === "discourse"
                        ? "原帖内容"
                        : brief?.full_text_fetched
                          ? "原文精读"
                          : "报道详情"}
                    </h2>
                    <span className="hidden text-xs text-ink-3 xl:inline">可逐段选作素材</span>
                  </div>
                  {hasOriginals && (
                    <div
                      role="group"
                      aria-label="正文语言"
                      className="inline-flex rounded-lg border border-line bg-subtle p-0.5 text-xs font-medium"
                    >
                      {(
                        [
                          { id: "zh", label: "中文译文" },
                          { id: "original", label: "原文" },
                          { id: "bilingual", label: "双语" },
                        ] as const
                      ).map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          aria-pressed={bodyLang === opt.id}
                          onClick={() => setBodyLang(opt.id)}
                          className={`rounded-md px-2.5 py-1 transition-colors ${
                            bodyLang === opt.id
                              ? "bg-surface text-accent-fg shadow-sm"
                              : "text-ink-2 hover:text-ink"
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <div className="space-y-3">
                  {factParagraphs.map((para) => {
                    const selected = selectedFactIndices.includes(para.index);
                    const copyKey = `para-${para.index}`;
                    const copied = copiedId === copyKey;
                    const copyBody =
                      bodyLang === "original" && para.original
                        ? para.original
                        : bodyLang === "bilingual" && para.hasDistinctOriginal
                          ? `${para.zh}\n${para.original}`
                          : para.zh;
                    const attribution = primaryUrl
                      ? `\n来源：${event.source_names?.[0] || "原文"} (${primaryUrl})`
                      : "";
                    return (
                      <div
                        key={para.index}
                        className={`group -mx-2 rounded-lg border px-2 py-2 transition-colors sm:-mx-3 sm:px-3 ${
                          selected
                            ? "border-accent/45 bg-accent-soft/35"
                            : "border-transparent hover:bg-subtle/65"
                        }`}
                      >
                        <div className="reading-prose text-ink">
                          {bodyLang === "original" && para.original ? (
                            <p lang={brief?.original_language || undefined}>{para.original}</p>
                          ) : bodyLang === "bilingual" && para.hasDistinctOriginal ? (
                            <div className="space-y-2.5">
                              <p>{para.zh}</p>
                              <p
                                lang={brief?.original_language || undefined}
                                className="border-l-2 border-line-strong pl-3 text-[13.5px] leading-6 text-ink-2"
                              >
                                {para.original}
                              </p>
                            </div>
                          ) : (
                            <p>{para.zh}</p>
                          )}
                        </div>
                        <div
                          className="mt-2 flex flex-wrap items-center justify-end gap-1.5"
                        >
                          <button
                            type="button"
                            aria-pressed={selected}
                            onClick={() => toggleFactSelection(para.index)}
                            className={`inline-flex min-h-8 items-center gap-1 rounded-md border px-2 py-1 text-xs font-medium transition-colors ${
                              selected
                                ? "border-accent/40 bg-accent-soft text-accent-fg"
                                : "border-line bg-surface text-ink-2 hover:border-accent hover:text-accent-fg"
                            }`}
                          >
                            {selected ? (
                              <>
                                <Check className="h-3 w-3" />
                                已选事实
                              </>
                            ) : (
                              <>
                                <Plus className="h-3 w-3" />
                                选作事实
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => void copyChunk(copyKey, `${copyBody}${attribution}`)}
                            className="inline-flex min-h-8 items-center gap-1 rounded-md px-2 py-1 text-xs text-ink-2 hover:bg-subtle hover:text-accent-fg"
                          >
                            {copied ? (
                              <Check className="h-3 w-3 text-emerald-600" />
                            ) : (
                              <Copy className="h-3 w-3" />
                            )}
                            {copied ? "已复制" : "复制"}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {!factBullets.length && !factParagraphs.length && !repo?.repo && (
              <p className="text-sm leading-6 text-ink-3">
                暂无可精读的正文。
                {!!timeline.length && <button type="button" onClick={() => setActiveTab("sources")} className="ml-2 font-medium text-accent-fg hover:underline">查看来源记录</button>}
              </p>
            )}

            {/* GitHub Repository Card (Only when relevant) */}
            {repo && repo.repo && (
              <div className="border-t border-line pt-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <GitBranch className="h-4 w-4 text-accent-fg" />
                    <a
                      href={safeExternalUrl(repo.repo_url) || "#"}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono-num text-sm font-bold text-ink hover:text-accent-fg hover:underline"
                    >
                      {repo.repo}
                    </a>
                    {repo.language && (
                      <span className="rounded-md border border-line bg-surface px-2 py-0.5 text-[11px] text-ink-2">
                        {repo.language}
                      </span>
                    )}
                  </div>
                  <div className="font-mono-num flex items-center gap-3 text-xs text-ink-2">
                    {repo.stars ? (
                      <span className="inline-flex items-center gap-1">
                        <Star className="h-3.5 w-3.5 text-amber-500" />
                        {formatCompactNumber(repo.stars)}
                      </span>
                    ) : null}
                    {repo.forks ? (
                      <span className="inline-flex items-center gap-1">
                        <GitFork className="h-3.5 w-3.5 text-ink-3" />
                        {formatCompactNumber(repo.forks)}
                      </span>
                    ) : null}
                    {repo.stars_today ? (
                      <span className="rounded-md bg-accent-soft px-1.5 py-0.5 font-semibold text-accent-fg">
                        +{repo.stars_today}/天
                      </span>
                    ) : null}
                  </div>
                </div>

                {repo.feature_highlights_zh && repo.feature_highlights_zh.length > 0 && (
                  <ul className="mt-3 space-y-1.5">
                    {repo.feature_highlights_zh.map((feat, idx) => (
                      <li key={idx} className="flex items-start gap-2 text-xs leading-relaxed text-ink">
                        <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-600 dark:bg-teal-400" />
                        <span>{feat}</span>
                      </li>
                    ))}
                  </ul>
                )}

                {repo.install_hint && (
                  <div className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2">
                    <div className="flex items-center gap-2 overflow-x-auto">
                      <Terminal className="h-3.5 w-3.5 shrink-0 text-ink-3" />
                      <code className="font-mono-num whitespace-nowrap text-xs text-ink">
                        {repo.install_hint}
                      </code>
                    </div>
                    <button
                      type="button"
                      onClick={() => void copyChunk("install", repo.install_hint!)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line px-2 py-1 text-[11px] text-ink-2 hover:text-ink"
                    >
                      <Copy className="h-3 w-3" />
                      {copiedId === "install" ? "已复制" : "复制"}
                    </button>
                  </div>
                )}
              </div>
            )}

          </div>
        )}

        {activeTab === "sources" && (
              <section>
                <div className="flex items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 text-base font-semibold text-ink">
                    来源记录{" "}
                    <span className="text-sm font-normal tabular-nums text-ink-3">
                      {timeline.length}
                    </span>
                  </h2>
                  {timeline.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setNewestFirst(!newestFirst)}
                      className="inline-flex items-center gap-1.5 py-1 text-xs text-ink-2 hover:text-accent-fg"
                    >
                      <ArrowDownUp size={14} />
                      {newestFirst ? "最新在前" : "最早在前"}
                    </button>
                  )}
                </div>
                <div className="divide-y divide-line">
                  {timeline.slice(0, allSources ? undefined : 5).map((entry) => {
                    const hasBothExcerpts =
                      Boolean(entry.item.excerpt_zh?.trim()) &&
                      Boolean(entry.item.excerpt?.trim()) &&
                      normalizeComparableText(entry.item.excerpt_zh || "") !==
                        normalizeComparableText(entry.item.excerpt || "");
                    const excerptMode = timelineExcerptLang[entry.item.id] || "zh";
                    const excerptText =
                      excerptMode === "original" && entry.item.excerpt
                        ? entry.item.excerpt
                        : entry.item.excerpt_zh || entry.item.excerpt;
                    const itemUrl = safeExternalUrl(entry.item.canonical_url);
                    return (
                      <div
                        key={entry.item.id}
                        className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
                            {entry.progress && timeline.length > 1 && (
                              <span
                                className={
                                  entry.progress === "update"
                                    ? "font-semibold text-accent-fg"
                                    : "text-ink-2"
                                }
                              >
                                {
                                  {
                                    first: "首篇记录",
                                    update: "新进展",
                                    coverage: "补充报道",
                                  }[entry.progress]
                                }
                              </span>
                            )}
                            <span className="font-semibold text-ink-2">
                              {ROLE_LABELS[entry.role] || entry.role} · {entry.item.source_name}
                            </span>
                            <span>·</span>
                            <span>{formatRelativeTime(entry.item.published_at)}</span>
                          </div>
                          {itemUrl ? (
                            <a
                              href={itemUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="mt-1 inline-flex max-w-full items-center gap-1 font-medium text-ink hover:text-accent-fg"
                            >
                              <span className="line-clamp-2">
                                {entry.item.title_zh || entry.item.title}
                              </span>
                              <ArrowUpRight className="h-3 w-3 shrink-0" />
                            </a>
                          ) : (
                            <div className="mt-1 line-clamp-2 font-medium text-ink">
                              {entry.item.title_zh || entry.item.title}
                            </div>
                          )}
                          {(entry.item.excerpt_zh || entry.item.excerpt) && (
                            <details className="mt-1.5 text-[13px] text-ink-2">
                              <summary className="w-fit cursor-pointer text-xs text-accent-fg hover:underline">
                                查看摘录
                              </summary>
                              <div className="mt-2 space-y-2 border-l-2 border-line-strong pl-3">
                                {hasBothExcerpts && (
                                  <div className="inline-flex rounded-md border border-line bg-subtle p-0.5 text-[11px]">
                                    <button
                                      type="button"
                                      aria-pressed={excerptMode === "zh"}
                                      onClick={() =>
                                        setTimelineExcerptLang((prev) => ({
                                          ...prev,
                                          [entry.item.id]: "zh",
                                        }))
                                      }
                                      className={`rounded px-2 py-0.5 font-medium ${
                                        excerptMode === "zh"
                                          ? "bg-surface text-accent-fg shadow-sm"
                                          : "text-ink-2 hover:text-ink"
                                      }`}
                                    >
                                      中文摘录
                                    </button>
                                    <button
                                      type="button"
                                      aria-pressed={excerptMode === "original"}
                                      onClick={() =>
                                        setTimelineExcerptLang((prev) => ({
                                          ...prev,
                                          [entry.item.id]: "original",
                                        }))
                                      }
                                      className={`rounded px-2 py-0.5 font-medium ${
                                        excerptMode === "original"
                                          ? "bg-surface text-accent-fg shadow-sm"
                                          : "text-ink-2 hover:text-ink"
                                      }`}
                                    >
                                      原文摘录
                                    </button>
                                  </div>
                                )}
                                <p className="whitespace-pre-line leading-6">{excerptText}</p>
                              </div>
                            </details>
                          )}
                        </div>
                        {!PUBLIC_SITE && event.timeline.length > 1 && (
                          <button
                            type="button"
                            disabled={splittingId === entry.item.id}
                            onClick={() => handleSplitItem(entry.item.id)}
                            className="inline-flex items-center gap-1 rounded border border-line bg-surface px-2 py-1 text-[10px] text-ink-3 hover:text-amber-700"
                          >
                            <Scissors className="h-2.5 w-2.5" />
                            拆分
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
                {timeline.length > 5 && (
                  <button
                    type="button"
                    aria-expanded={allSources}
                    className="py-2 text-[13px] text-accent-fg"
                    onClick={() => setAllSources(!allSources)}
                  >
                    {allSources ? "收起来源" : `查看全部 ${timeline.length} 条来源记录`}
                  </button>
                )}
              </section>
        )}

        {/* ==================== TAB 2: 第三方评论 ==================== */}
        {activeTab === "opinions" && (
          <div className="space-y-4 pt-1">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-3">
                <span className="inline-flex items-center gap-1.5 text-base font-semibold text-ink">
                  <MessageSquareQuote className="h-4 w-4 text-accent-fg" />
                  第三方评论与社区原声
                </span>
                <Link href="/discourse" className="font-semibold text-accent-fg hover:underline">
                  更多讨论 <ArrowUpRight className="inline h-3.5 w-3.5" />
                </Link>
              </div>
              <p className="text-xs text-ink-3">
                以下均为可溯源的外部社区与专栏原声，不含 AI 推测
              </p>
            </div>

            {opinionCount > 0 && (
              <div className="space-y-2 rounded-xl border border-line bg-subtle/50 p-3">
                {availablePlatforms.length > 1 && (
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="mr-1 text-[11px] font-semibold text-ink-3">平台</span>
                    <button
                      type="button"
                      aria-pressed={platformFilter === "全部"}
                      onClick={() => setPlatformFilter("全部")}
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                        platformFilter === "全部"
                          ? "border-accent/40 bg-accent-soft text-accent-fg"
                          : "border-line bg-surface text-ink-2 hover:text-ink"
                      }`}
                    >
                      全部 ({opinionCount})
                    </button>
                    {availablePlatforms.map(([plat, count]) => (
                      <button
                        key={plat}
                        type="button"
                        aria-pressed={platformFilter === plat}
                        onClick={() => setPlatformFilter(plat)}
                        className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                          platformFilter === plat
                            ? "border-accent/40 bg-accent-soft text-accent-fg"
                            : "border-line bg-surface text-ink-2 hover:text-ink"
                        }`}
                      >
                        {plat} ({count})
                      </button>
                    ))}
                  </div>
                )}

                {normalizedOpinions.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="mr-1 text-[11px] font-semibold text-ink-3">立场</span>
                    {STANCE_FILTERS.map((st) => (
                      <button
                        key={st}
                        type="button"
                        aria-pressed={stanceFilter === st}
                        onClick={() => setStanceFilter(st)}
                        className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                          stanceFilter === st
                            ? "border-accent/40 bg-accent-soft text-accent-fg"
                            : "border-line bg-surface text-ink-2 hover:text-ink"
                        }`}
                      >
                        {st}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {filteredOpinions.length > 0 && (
              <div className="space-y-3">
                {filteredOpinions.map((op) => {
                  const selected = selectedQuoteKeys.includes(op.key);
                  const lang = quoteLangMap[op.key] || "zh";
                  const shownQuote = lang === "en" && op.quote_en ? op.quote_en : op.quote_zh;
                  const opUrl = safeExternalUrl(op.url);
                  const citationPlatform = formatCitationPlatform(op.platformLabel, op.source);
                  const citationText = `${citationPlatform} @${op.author}：「${shownQuote}」${
                    opUrl ? `\n${opUrl}` : ""
                  }`;
                  const copyKey = `quote-${op.key}`;
                  const copied = copiedId === copyKey;
                  return (
                    <blockquote
                      key={op.key}
                      className={`rounded-xl border p-4 text-sm leading-7 text-ink transition-colors ${
                        selected
                          ? "border-accent/45 bg-accent-soft/35"
                          : "border-line bg-surface"
                      }`}
                    >
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`rounded-md border px-2 py-0.5 text-[10px] font-bold ${
                              STANCE_META[op.stance] || STANCE_META["社区观点"]
                            }`}
                          >
                            {op.stance}
                          </span>
                          <span className="rounded-md bg-subtle px-1.5 py-0.5 text-[11px] font-semibold text-ink-2">
                            {op.platformLabel}
                          </span>
                          <span className="font-semibold text-ink">@{op.author}</span>
                          {op.source &&
                            op.source.toLowerCase() !== op.platformLabel.toLowerCase() && (
                              <span className="text-[11px] text-ink-3">· {op.source}</span>
                            )}
                          {typeof op.points === "number" && op.points > 0 && (
                            <span className="font-mono-num text-[11px] text-ink-3">
                              · {formatCompactNumber(op.points)} 赞
                            </span>
                          )}
                          {typeof op.replies === "number" && op.replies > 0 && (
                            <span className="font-mono-num text-[11px] text-ink-3">
                              · {op.replies} 回复
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          {op.hasDistinctEn && (
                            <div className="inline-flex rounded-md border border-line bg-subtle p-0.5 text-[11px]">
                              <button
                                type="button"
                                aria-pressed={lang === "zh"}
                                onClick={() =>
                                  setQuoteLangMap((prev) => ({ ...prev, [op.key]: "zh" }))
                                }
                                className={`rounded px-1.5 py-0.5 font-medium ${
                                  lang === "zh"
                                    ? "bg-surface text-accent-fg shadow-sm"
                                    : "text-ink-2 hover:text-ink"
                                }`}
                              >
                                译文
                              </button>
                              <button
                                type="button"
                                aria-pressed={lang === "en"}
                                onClick={() =>
                                  setQuoteLangMap((prev) => ({ ...prev, [op.key]: "en" }))
                                }
                                className={`rounded px-1.5 py-0.5 font-medium ${
                                  lang === "en"
                                    ? "bg-surface text-accent-fg shadow-sm"
                                    : "text-ink-2 hover:text-ink"
                                }`}
                              >
                                原话
                              </button>
                            </div>
                          )}
                          {opUrl && (
                            <a
                              href={opUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-0.5 text-[11px] font-medium text-accent-fg hover:underline"
                            >
                              原帖 <ArrowUpRight className="h-3.5 w-3.5" />
                            </a>
                          )}
                        </div>
                      </div>

                      <p className="text-[14.5px] leading-7 text-ink">“{shownQuote}”</p>

                      <div className="mt-3 flex flex-wrap items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => void copyChunk(copyKey, citationText)}
                          className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink-2 hover:text-ink"
                        >
                          {copied ? (
                            <Check className="h-3 w-3 text-emerald-600" />
                          ) : (
                            <Copy className="h-3 w-3" />
                          )}
                          {copied ? "已复制引文" : "复制引文"}
                        </button>
                        <button
                          type="button"
                          aria-pressed={selected}
                          onClick={() => toggleQuoteSelection(op.key)}
                          className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                            selected
                              ? "border-accent/40 bg-accent-soft text-accent-fg"
                              : "border-line bg-surface text-ink-2 hover:border-accent hover:text-accent-fg"
                          }`}
                        >
                          {selected ? (
                            <>
                              <Check className="h-3 w-3" />
                              已选评论
                            </>
                          ) : (
                            <>
                              <Plus className="h-3 w-3" />
                              选入发帖
                            </>
                          )}
                        </button>
                      </div>
                    </blockquote>
                  );
                })}
              </div>
            )}

            {filteredDiscussions.length > 0 && (
              <div className="space-y-3 pt-1">
                {filteredOpinions.length > 0 && (
                  <h3 className="text-xs font-semibold text-ink-3">相关社区讨论帖</h3>
                )}
                <div className="space-y-2.5">
                  {filteredDiscussions.map(({ raw: d, quote, key, platformLabel }) => {
                    const selected = selectedQuoteKeys.includes(key);
                    const discUrl = safeExternalUrl(quote.url);
                    const citationPlatform = formatCitationPlatform(platformLabel, d.source_name);
                    const citationText = `${citationPlatform} @${quote.author}：「${quote.quote_zh}」${
                      discUrl ? `\n${discUrl}` : ""
                    }`;
                    const copyKey = `disc-${d.id}`;
                    const copied = copiedId === copyKey;
                    return (
                      <div
                        key={d.id}
                        className={`rounded-xl border p-4 transition-colors ${
                          selected
                            ? "border-accent/45 bg-accent-soft/35"
                            : "border-line bg-surface"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-3">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="rounded-md bg-subtle px-1.5 py-0.5 text-[11px] font-semibold text-ink-2">
                              {platformLabel}
                            </span>
                            <span className="font-semibold text-amber-700 dark:text-amber-300">
                              {d.source_name}
                            </span>
                            {d.author && <span className="text-ink-2">@{d.author}</span>}
                          </div>
                          <div className="flex items-center gap-2">
                            <span>{formatRelativeTime(d.published_at)}</span>
                            {discUrl && (
                              <a
                                href={discUrl}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-0.5 text-[11px] font-medium text-accent-fg hover:underline"
                              >
                                原帖 <ArrowUpRight className="h-3.5 w-3.5" />
                              </a>
                            )}
                          </div>
                        </div>
                        {discUrl ? (
                          <a
                            href={discUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="mt-1.5 inline-flex items-center gap-1 text-sm font-semibold text-ink hover:text-accent-fg"
                          >
                            {d.title_zh || d.title}
                            <ArrowUpRight className="h-3.5 w-3.5 shrink-0" />
                          </a>
                        ) : (
                          <div className="mt-1.5 text-sm font-semibold text-ink">
                            {d.title_zh || d.title}
                          </div>
                        )}
                        {(d.excerpt_zh || d.excerpt) && (
                          <p className="mt-1.5 text-xs leading-relaxed text-ink-2">
                            {d.excerpt_zh || d.excerpt}
                          </p>
                        )}
                        <div className="mt-3 flex flex-wrap items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => void copyChunk(copyKey, citationText)}
                            className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink-2 hover:text-ink"
                          >
                            {copied ? (
                              <Check className="h-3 w-3 text-emerald-600" />
                            ) : (
                              <Copy className="h-3 w-3" />
                            )}
                            {copied ? "已复制引文" : "复制引文"}
                          </button>
                          <button
                            type="button"
                            aria-pressed={selected}
                            onClick={() => toggleQuoteSelection(key)}
                            className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                              selected
                                ? "border-accent/40 bg-accent-soft text-accent-fg"
                                : "border-line bg-surface text-ink-2 hover:border-accent hover:text-accent-fg"
                            }`}
                          >
                            {selected ? (
                              <>
                                <Check className="h-3 w-3" />
                                已选评论
                              </>
                            ) : (
                              <>
                                <Plus className="h-3 w-3" />
                                选入发帖
                              </>
                            )}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {opinionCount === 0 ? (
              <div className="rounded-xl border border-dashed border-line py-8 text-center text-xs text-ink-3">
                该事件暂无可溯源的第三方社区评论。
              </div>
            ) : filteredOpinions.length === 0 && filteredDiscussions.length === 0 ? (
              <div className="rounded-xl border border-dashed border-line py-8 text-center text-xs text-ink-3">
                当前筛选条件下暂无匹配的评论。
                <button
                  type="button"
                  onClick={() => {
                    setPlatformFilter("全部");
                    setStanceFilter("全部");
                  }}
                  className="ml-2 font-semibold text-accent-fg hover:underline"
                >
                  重置筛选
                </button>
              </div>
            ) : null}
          </div>
        )}

        {/* ==================== TAB 3: 我的感悟与成稿 ==================== */}
        {activeTab === "reflections" && (
          <div className="space-y-6 pt-1">
            {/* Section A · 我的原创感悟 */}
            <section className="space-y-3 rounded-2xl border border-line bg-surface p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="flex items-center gap-1.5 text-base font-semibold text-ink">
                    <PenTool className="h-4 w-4 text-accent-fg" />
                    我的原创感悟
                  </h2>
                  <p className="mt-0.5 text-xs text-ink-3">
                    写下你的真实判断与体验，保存后可一键带入发帖工坊
                    {PUBLIC_SITE ? "（保存在本机浏览器）" : ""}
                  </p>
                </div>
                <div className="flex items-center gap-2 text-xs">
                  {savingNote ? (
                    <span className="text-ink-3">保存中…</span>
                  ) : noteDirty ? (
                    <span className="font-medium text-amber-700 dark:text-amber-300">有未保存修改</span>
                  ) : savedSnapshot.updated_at ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-300">
                      <Check className="h-3.5 w-3.5" />
                      已保存 · {formatRelativeTime(savedSnapshot.updated_at)}
                    </span>
                  ) : null}
                </div>
              </div>

              <textarea
                rows={4}
                aria-label="我的原创感悟"
                value={myReflection}
                onChange={(e) => {
                  setMyReflection(e.target.value);
                  setNoteStatus(null);
                }}
                placeholder="例如：这个发布真正改变的是推理成本而不是跑分；结合我们团队的实测体验，短期内更适合先用于…"
                className="block w-full rounded-xl border border-line bg-subtle/40 px-3.5 py-2.5 text-sm leading-6 text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
              />

              <div className="flex flex-wrap items-center justify-between gap-2.5">
                <div className="inline-flex flex-wrap items-center gap-1.5 rounded-lg bg-subtle px-2.5 py-1.5 text-xs text-ink-2">
                  <span className="tabular-nums">已选原稿 {selectedFactsList.length} 段</span>
                  <span className="text-ink-3">·</span>
                  <span className="tabular-nums">已选第三方评论 {selectedQuotesList.length} 条</span>
                  <span className="text-ink-3">·</span>
                  <span className="tabular-nums">我的感悟 {myReflection.trim().length} 字</span>
                </div>

                <div className="flex items-center gap-2">
                  {(myReflection.trim().length > 0 || savedSnapshot.my_reflection.length > 0) && (
                    <button
                      type="button"
                      disabled={savingNote}
                      onClick={() => void handleClearNote()}
                      className="inline-flex items-center gap-1 rounded-lg border border-line px-2.5 py-1.5 text-xs text-ink-3 hover:border-rose-500/40 hover:text-rose-600 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      清空
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={savingNote || (!noteDirty && Boolean(savedSnapshot.updated_at))}
                    onClick={() =>
                      void persistNote({
                        my_reflection: myReflection,
                        selected_fact_indices: selectedFactIndices,
                        selected_quote_keys: selectedQuoteKeys,
                      })
                    }
                    className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3.5 py-1.5 text-xs font-semibold text-white transition hover:opacity-90 disabled:opacity-50"
                  >
                    <Save className="h-3.5 w-3.5" />
                    {savingNote ? "保存中…" : "保存感悟"}
                  </button>
                </div>
              </div>

              {noteStatus && (
                <div
                  role="status"
                  className={`rounded-lg px-3 py-1.5 text-xs ${
                    noteStatus.type === "ok"
                      ? "bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
                      : "bg-rose-500/10 text-rose-800 dark:text-rose-200"
                  }`}
                >
                  {noteStatus.text}
                </div>
              )}
            </section>

            {/* Section B · 多平台分发状态与一键发帖 */}
            <section className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-ink">多平台分发状态与一键发帖</h2>
                  <span className="text-xs text-ink-3">自动携带已选事实、第三方评论与我的感悟</span>
                </div>
                <button
                  type="button"
                  onClick={() => setRemixOpen("x_thread")}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-accent/40 bg-accent-soft px-3 py-1.5 text-xs font-semibold text-accent-fg transition hover:bg-accent hover:text-white"
                >
                  <Wand2 className="h-3.5 w-3.5" />
                  一键二创（免配置提示词 / 直出）
                </button>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {FLAGSHIP_CHANNELS.map((ch) => {
                  const Icon = ch.icon;
                  const channelPosts = linkedPosts.filter((p) => p.platform === ch.platform);
                  const latestPost = channelPosts[0] || null;
                  const statusMeta = latestPost
                    ? POST_STATUS_META[latestPost.status] || {
                        label: latestPost.status,
                        badgeClass:
                          "border-stone-400/35 bg-stone-500/10 text-stone-700 dark:text-stone-300",
                      }
                    : null;
                  return (
                    <div
                      key={ch.platform}
                      className="flex flex-col justify-between gap-3 rounded-xl border border-line bg-surface p-3.5"
                    >
                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink">
                            <Icon className={`h-4 w-4 ${ch.iconClass}`} />
                            {ch.name}
                          </span>
                          {statusMeta ? (
                            <span
                              className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold ${statusMeta.badgeClass}`}
                            >
                              {statusMeta.label}
                              {channelPosts.length > 1 ? ` · ${channelPosts.length} 篇` : ""}
                            </span>
                          ) : (
                            <span className="rounded-md border border-line bg-subtle px-2 py-0.5 text-[10px] font-medium text-ink-3">
                              未创作
                            </span>
                          )}
                        </div>
                        {latestPost ? (
                          <div className="space-y-0.5">
                            <p className="line-clamp-1 text-xs font-medium text-ink-2">
                              {latestPost.title || "无标题草稿"}
                            </p>
                            {latestPost.updated_at && (
                              <p className="text-[11px] text-ink-3">
                                更新于 {formatRelativeTime(latestPost.updated_at)}
                              </p>
                            )}
                          </div>
                        ) : (
                          <p className="text-xs text-ink-3">{ch.desc}</p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        {latestPost ? (
                          <>
                            <Link
                              href={`/studio?post=${encodeURIComponent(latestPost.id)}`}
                              className="inline-flex flex-1 items-center justify-center gap-1 rounded-lg border border-accent/40 bg-accent-soft px-3 py-1.5 text-xs font-semibold text-accent-fg transition hover:bg-accent hover:text-white"
                            >
                              打开稿件
                              <ArrowUpRight className="h-3.5 w-3.5" />
                            </Link>
                            <button
                              type="button"
                              onClick={() => navigateToStudioWithBundle({ platform: ch.platform })}
                              className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
                            >
                              <Plus className="h-3 w-3" />
                              再写一篇
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => navigateToStudioWithBundle({ platform: ch.platform })}
                            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white transition hover:opacity-90"
                          >
                            <PenTool className="h-3.5 w-3.5" />
                            带着素材去写
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <span className="text-xs text-ink-3">更多模板：</span>
                {EXTRA_SKILLS.map((sk) => (
                  <button
                    key={sk.slug}
                    type="button"
                    onClick={() => navigateToStudioWithBundle({ skill: sk.slug })}
                    className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-2 transition hover:border-accent hover:text-accent-fg"
                  >
                    <PenTool className="h-3 w-3" />
                    {sk.label}
                  </button>
                ))}
              </div>
            </section>

            {/* Section C · AI / 规则审视参考（明确弱化标注为参考提示，非个人观点） */}
            <section className="space-y-4 rounded-2xl border border-line bg-subtle/45 p-4 text-ink-2 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink-2">
                    <Lightbulb className="h-4 w-4 text-ink-3" />
                    AI / 规则审视参考
                  </h2>
                  <span className="rounded-md border border-line bg-surface px-2 py-0.5 text-[10px] font-medium text-ink-3">
                    参考提示，非个人观点
                  </span>
                </div>
                <span className="font-mono-num text-[11px] text-ink-3">
                  {ai?.model_used ? `AI 模型：${ai.model_used}` : "规则提炼"}
                </span>
              </div>

              {!hasAiOrRuleHints && (
                <p className="py-4 text-center text-xs text-ink-3">
                  暂无 AI 或规则生成的审视提示。你可以直接在上方写下自己的判断。
                </p>
              )}

              {/* 原文未明说 / 局限 (moved from opinions tab) */}
              {ai?.omissions && ai.omissions.length > 0 && (
                <div className="space-y-2">
                  <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink-3">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-600/80" />
                    原文未明说 / 潜在局限（AI 审视）
                  </h3>
                  <ul className="space-y-2">
                    {ai.omissions.map((o, i) => {
                      const key = `omit-${i}`;
                      const adopted = adoptedId === key;
                      return (
                        <li
                          key={key}
                          className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-line/80 bg-surface/70 px-3 py-2 text-[13px] leading-relaxed text-ink-2"
                        >
                          <span className="min-w-0 flex-1">{o}</span>
                          <button
                            type="button"
                            onClick={() => adoptHintToReflection(key, o)}
                            className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
                          >
                            {adopted ? <Check className="h-3 w-3 text-emerald-600" /> : <Plus className="h-3 w-3" />}
                            {adopted ? "已采纳" : "采纳到我的感悟"}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              {/* 反方思考视角 (moved from opinions tab) */}
              {ai?.alternative_perspectives && ai.alternative_perspectives.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold text-ink-3">反方思考视角（AI 审视）</h3>
                  <ul className="space-y-2">
                    {ai.alternative_perspectives.map((p, i) => {
                      const key = `alt-${i}`;
                      const adopted = adoptedId === key;
                      return (
                        <li
                          key={key}
                          className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-line/80 bg-surface/70 px-3 py-2 text-[13px] leading-relaxed text-ink-2"
                        >
                          <span className="min-w-0 flex-1">{p}</span>
                          <button
                            type="button"
                            onClick={() => adoptHintToReflection(key, p)}
                            className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
                          >
                            {adopted ? <Check className="h-3 w-3 text-emerald-600" /> : <Plus className="h-3 w-3" />}
                            {adopted ? "已采纳" : "采纳到我的感悟"}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              {/* Reflections (AI 建议 / 规则提示) */}
              {reflections.length > 0 && (
                <div className="space-y-2.5">
                  <h3 className="text-xs font-semibold text-ink-3">延伸思考参考</h3>
                  <div className="space-y-2">
                    {reflections.map((ref, idx) => {
                      const key = `ref-${idx}`;
                      const copied = copiedId === key;
                      const adopted = adoptedId === key;
                      const isAiHint = ref.source === "ai_hint";
                      return (
                        <div
                          key={key}
                          className="rounded-lg border border-line/80 bg-surface/75 p-3"
                        >
                          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-xs font-semibold text-ink-2">
                                {idx + 1} · {ref.angle}
                              </span>
                              <span
                                className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                                  isAiHint
                                    ? "border-indigo-500/25 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300"
                                    : "border-line bg-subtle text-ink-3"
                                }`}
                              >
                                {isAiHint ? "AI 建议" : "规则提示"}
                              </span>
                            </div>
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => adoptHintToReflection(key, ref.text)}
                                className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
                              >
                                {adopted ? (
                                  <Check className="h-3 w-3 text-emerald-600" />
                                ) : (
                                  <Plus className="h-3 w-3" />
                                )}
                                {adopted ? "已采纳" : "采纳到我的感悟"}
                              </button>
                              <button
                                type="button"
                                onClick={() => void copyChunk(key, ref.text)}
                                className="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-[11px] text-ink-3 hover:bg-subtle hover:text-ink"
                              >
                                {copied ? (
                                  <Check className="h-3 w-3 text-emerald-600" />
                                ) : (
                                  <Copy className="h-3 w-3" />
                                )}
                                {copied ? "已复制" : "复制"}
                              </button>
                            </div>
                          </div>
                          <p className="text-[13.5px] leading-6 text-ink-2">{ref.text}</p>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {(ai?.industry_impact ||
                brief?.industry_reflection_zh ||
                ai?.watch_next ||
                brief?.watch_next_zh) && (
                <div className="grid grid-cols-1 gap-4 border-t border-line pt-3.5 sm:grid-cols-2">
                  {(ai?.industry_impact || brief?.industry_reflection_zh) && (
                    <div>
                      <div className="text-[11px] font-semibold text-ink-3">行业影响（参考）</div>
                      <p className="mt-1 text-xs leading-relaxed text-ink-2">
                        {ai?.industry_impact || brief?.industry_reflection_zh}
                      </p>
                    </div>
                  )}
                  {(ai?.watch_next || brief?.watch_next_zh) && (
                    <div>
                      <div className="text-[11px] font-semibold text-ink-3">后续关注（参考）</div>
                      <p className="mt-1 text-xs leading-relaxed text-ink-2">
                        {ai?.watch_next || brief?.watch_next_zh}
                      </p>
                    </div>
                  )}
                </div>
              )}

              {recommendedAngles.length > 0 && (
                <div className="space-y-1.5 border-t border-line pt-3.5">
                  <div className="text-[11px] font-semibold text-ink-3">参考切入角度</div>
                  <div className="flex flex-wrap gap-1.5">
                    {recommendedAngles.map((angle, i) => {
                      const key = `angle-${i}`;
                      const adopted = adoptedId === key;
                      return (
                        <button
                          key={key}
                          type="button"
                          onClick={() => adoptHintToReflection(key, angle)}
                          title="点击采纳到我的感悟"
                          className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface/80 px-2.5 py-1 text-left text-xs text-ink-2 hover:border-accent hover:text-accent-fg"
                        >
                          {adopted ? (
                            <Check className="h-3 w-3 shrink-0 text-emerald-600" />
                          ) : (
                            <Plus className="h-3 w-3 shrink-0 text-ink-3" />
                          )}
                          <span>{angle}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </section>
          </div>
        )}
      </div>

      </div>

      {(activeTab === "network" || sidebar) && (
        <aside
          aria-label="关联内容"
          className={`min-w-0 space-y-6 pt-5 ${
            sidebar ? "lg:block lg:border-l lg:border-line lg:pl-6 lg:pt-2" : ""
          } ${activeTab === "network" ? "" : "hidden"}`}
        >
          {event.entities_json.length > 0 && (
            <div>
              <h2 className="mb-3 text-sm font-semibold text-ink">相关实体</h2>
              <div className="flex flex-wrap gap-2">
                {event.entities_json.map((ent) => (
                  <div
                    key={ent}
                    className="inline-flex max-w-full items-center rounded-lg bg-subtle text-xs"
                  >
                    {onSelectEntity && (
                      <button
                        type="button"
                        onClick={() => onSelectEntity(ent)}
                        className="px-2.5 py-1 font-semibold text-ink hover:text-accent-fg"
                      >
                        筛选 #{ent}
                      </button>
                    )}
                    <Link
                      href={`/entities/${encodeURIComponent(ent)}`}
                      className="inline-flex items-center gap-1 border-line px-2.5 py-1.5 text-xs text-ink-2 hover:text-accent-fg"
                    >
                      {onSelectEntity ? "档案" : ent}
                      <ArrowUpRight className="h-3 w-3 shrink-0" />
                    </Link>
                  </div>
                ))}
              </div>
            </div>
          )}

          {loadingRelated && (
            <div role="status" aria-label="正在加载关联动态" className="space-y-3 motion-safe:animate-pulse">
              <div className="h-4 w-24 rounded bg-line" />
              <div className="h-10 rounded bg-subtle" />
              <div className="h-10 rounded bg-subtle" />
            </div>
          )}

          {!loadingRelated && relatedLoaded && networkCount === 0 && (
            <p className="text-sm text-ink-3">暂无关联实体、相关动态或开源项目。</p>
          )}

          {event.related_events?.length > 0 && (
            <div className="space-y-2">
              <h2 className="text-sm font-semibold text-ink">相关动态</h2>
              {event.related_events.map((rel) => {
                const rCred = CREDIBILITY_META[rel.credibility_status] || CREDIBILITY_META.unverified;
                const card = (
                  <div className="flex items-center justify-between gap-3 border-b border-line py-3 text-left transition hover:bg-subtle">
                    <div className="min-w-0">
                      <div className="line-clamp-2 text-sm font-medium text-ink">
                        {rel.title_zh || rel.title}
                      </div>
                      <div className="mt-0.5 text-[11px] text-ink-3">
                        {rCred.label} · {formatRelativeTime(rel.last_activity_at)}
                      </div>
                    </div>
                    <ArrowUpRight className="h-4 w-4 shrink-0 text-ink-3" />
                  </div>
                );
                return onSelectEventId ? (
                  <button
                    key={rel.id}
                    type="button"
                    onClick={() => onSelectEventId(rel.id)}
                    className="block w-full"
                  >
                    {card}
                  </button>
                ) : (
                  <Link key={rel.id} href={`/events/${rel.id}`} className="block">
                    {card}
                  </Link>
                );
              })}
            </div>
          )}

          {event.related_repos?.length > 0 && (
            <div className="space-y-2">
              <h2 className="text-sm font-semibold text-ink">相关开源项目</h2>
              <div className="divide-y divide-line">
                {event.related_repos.map((r) => (
                  <div key={r.repo} className="py-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <a
                        href={safeExternalUrl(r.repo_url) || "#"}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sm font-semibold text-accent-fg hover:underline"
                      >
                        {r.repo}
                      </a>
                      {r.stars > 0 && (
                        <span className="inline-flex shrink-0 items-center gap-1 text-xs tabular-nums text-ink-3">
                          <Star className="h-3 w-3" /> {formatCompactNumber(r.stars)}
                        </span>
                      )}
                    </div>
                    {r.about_zh && (
                      <p className="mt-1 line-clamp-2 text-xs text-ink-2">{r.about_zh}</p>
                    )}
                    <div className="mt-2 flex items-center gap-3 text-[11px] font-semibold">
                      {onSelectEventId ? (
                        <button
                          type="button"
                          onClick={() => onSelectEventId(r.event_id)}
                          className="text-accent-fg hover:underline"
                        >
                          查看项目 <ArrowUpRight className="inline h-3 w-3" />
                        </button>
                      ) : (
                        <Link href={`/events/${r.event_id}`} className="text-accent-fg hover:underline">
                          查看项目 <ArrowUpRight className="inline h-3 w-3" />
                        </Link>
                      )}
                      <Link
                        href={`/studio?event=${encodeURIComponent(r.event_id)}&skill=github-repo-review`}
                        className="text-ink-2 hover:text-accent-fg"
                      >
                        写测评 <PenTool className="inline h-3 w-3" />
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </aside>
      )}
      {remixOpen && (
        <QuickRemixDrawer
          posts={
            [
              eventDetailToRemixPost(event, {
                selectedFacts: selectedFactsList,
                selectedQuotes: selectedQuotesList,
              }),
            ] as ExpressPostItem[]
          }
          initialPlatform={remixOpen}
          initialReflection={myReflection}
          onClose={() => setRemixOpen(null)}
          onOpenStudio={(selectedPosts, skillSlug, extras) => {
            if (extras.generatedDraft) {
              const key = saveStudioBriefSnapshot({
                title,
                text: selectedPosts[0]?.translated_text || summary || title,
                urls: [event.primary_url].filter((u): u is string => Boolean(u && /^https?:\/\//i.test(u))),
                count: 1,
                sourceLabel: "今日情报事件素材",
                reflection: extras.reflection,
                instruction: extras.instruction,
                relatedEventIds: [event.id],
                generatedDraft: extras.generatedDraft,
                admin: Boolean(ADMIN_BASE),
              });
              push(`/studio?brief=${encodeURIComponent(key)}&skill=${encodeURIComponent(skillSlug)}`);
              return;
            }
            if (extras.reflection && extras.reflection !== myReflection.trim()) {
              setMyReflection(extras.reflection);
            }
            navigateToStudioWithBundle({ skill: skillSlug });
          }}
        />
      )}
    </article>
  );
}
