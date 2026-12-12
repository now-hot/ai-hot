export const PUBLIC_SITE = process.env.NEXT_PUBLIC_READ_ONLY === "true";
export const ADMIN_BASE = process.env.NEXT_PUBLIC_ADMIN_MODE === "true" ? "/admin" : "";

export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(ADMIN_BASE + path, init);
  if (ADMIN_BASE && response.status === 401) {
    window.location.replace("/admin/login");
  }
  return response;
}

export const CREDIBILITY_META: Record<
  string,
  { label: string; badgeClass: string; dotClass: string; barClass: string }
> = {
  official_confirmed: {
    label: "官方确认",
    badgeClass:
      "border-emerald-600/25 bg-emerald-500/10 text-emerald-800 dark:border-emerald-400/30 dark:bg-emerald-500/15 dark:text-emerald-300",
    dotClass: "bg-emerald-600 dark:bg-emerald-400",
    barClass: "bg-emerald-600 dark:bg-emerald-400",
  },
  code_verified: {
    label: "代码实锤",
    badgeClass:
      "border-teal-600/25 bg-teal-500/10 text-teal-800 dark:border-teal-400/30 dark:bg-teal-500/15 dark:text-teal-300",
    dotClass: "bg-teal-600 dark:bg-teal-400",
    barClass: "bg-teal-600 dark:bg-teal-400",
  },
  multi_source: {
    label: "多源印证",
    badgeClass:
      "border-indigo-600/25 bg-indigo-500/10 text-indigo-800 dark:border-indigo-400/30 dark:bg-indigo-500/15 dark:text-indigo-300",
    dotClass: "bg-indigo-600 dark:bg-indigo-400",
    barClass: "bg-indigo-500 dark:bg-indigo-400",
  },
  community_buzz: {
    label: "社区热议",
    badgeClass:
      "border-amber-600/25 bg-amber-500/10 text-amber-800 dark:border-amber-400/30 dark:bg-amber-500/15 dark:text-amber-300",
    dotClass: "bg-amber-600 dark:bg-amber-400",
    barClass: "bg-amber-500 dark:bg-amber-400",
  },
  unverified: {
    label: "单一来源",
    badgeClass:
      "border-stone-400/30 bg-stone-500/10 text-stone-700 dark:border-stone-500/35 dark:bg-stone-500/15 dark:text-stone-300",
    dotClass: "bg-stone-400",
    barClass: "bg-stone-400 dark:bg-stone-500",
  },
};

export const STANCE_META: Record<string, string> = {
  一线实测: "border-emerald-600/25 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
  批判质疑: "border-rose-600/25 bg-rose-500/10 text-rose-800 dark:text-rose-300",
  成本与工程: "border-amber-600/25 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  架构与趋势: "border-indigo-600/25 bg-indigo-500/10 text-indigo-800 dark:text-indigo-300",
  实测与专栏: "border-teal-600/25 bg-teal-500/10 text-teal-800 dark:text-teal-300",
  社区观点: "border-stone-500/25 bg-stone-500/10 text-stone-700 dark:text-stone-300",
  社区讨论: "border-stone-500/25 bg-stone-500/10 text-stone-700 dark:text-stone-300",
};

export const CATEGORY_LABELS: Record<string, string> = {
  model_release: "模型发布",
  ai_coding: "AI 编程",
  agent: "Agent",
  opensource: "开源生态",
  research: "前沿论文",
  product: "产品与 API",
  funding: "资本动态",
  policy: "政策安全",
  industry: "行业观察",
};

export const ROLE_LABELS: Record<string, string> = {
  official: "官方公告",
  code: "代码/模型",
  paper: "学术论文",
  media: "媒体报道",
  community: "社区观点",
};

const AVATAR_PALETTE = [
  "bg-orange-500/12 text-orange-800 dark:bg-orange-500/20 dark:text-orange-300 border-orange-500/20",
  "bg-emerald-500/12 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300 border-emerald-500/20",
  "bg-indigo-500/12 text-indigo-800 dark:bg-indigo-500/20 dark:text-indigo-300 border-indigo-500/20",
  "bg-amber-500/12 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300 border-amber-500/20",
  "bg-teal-500/12 text-teal-800 dark:bg-teal-500/20 dark:text-teal-300 border-teal-500/20",
  "bg-rose-500/12 text-rose-800 dark:bg-rose-500/20 dark:text-rose-300 border-rose-500/20",
];

/** Deterministic editorial source avatar styling inspired by news-dashboard/ArticleRow.tsx */
export function sourceAvatarMeta(sourceName: string): { initial: string; toneClass: string } {
  const clean = (sourceName || "AI").replace(/^GitHub\s*·\s*/i, "").trim();
  let hash = 0;
  for (let i = 0; i < clean.length; i++) {
    hash = (hash * 31 + clean.charCodeAt(i)) >>> 0;
  }
  const initial = clean.slice(0, 1).toUpperCase() || "A";
  return {
    initial,
    toneClass: AVATAR_PALETTE[hash % AVATAR_PALETTE.length],
  };
}

export function serverBackendUrl(): string {
  return (process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
}

// Redact the private workspace's state from SSR, feed refreshes and event actions alike.
export function publicJson<T>(body: string): T {
  return JSON.parse(body, (key, value) => {
    if (key === "glean_archive" || key === "error_message" || key === "last_error") return null;
    if (key === "bookmarked" || key === "is_read") return false;
    if (key === "bookmarked_events") return 0;
    return value;
  }) as T;
}

export async function serverFetchJson<T>(path: string): Promise<T | null> {
  try {
    if (PUBLIC_SITE) {
      const url = new URL(path, serverBackendUrl());
      const allowed = /^\/api\/(?:events(?:\/(?:overview|[0-9a-f-]{36}|entities\/[^/]+))?|repos|discourse|items|graph|search\/command|studio\/skills|sources(?:\/packs|\/metrics)?|stream\/status)$/;
      if (!allowed.test(url.pathname)) return null;
      url.searchParams.delete("unread_only");
      url.searchParams.delete("bookmarked_only");
      path = url.pathname + url.search;
      if (url.pathname === "/api/studio/skills") path = "/api/studio/public-skills";
      if (url.pathname === "/api/sources") path = "/api/sources/public";
      if (url.pathname === "/api/sources/metrics") path = "/api/sources/metrics?public_only=true";
      if (url.pathname === "/api/stream/status") path = "/api/health";
    }
    const res = await fetch(`${serverBackendUrl()}${path}`, {
      cache: "no-store",
      redirect: PUBLIC_SITE ? "error" : "follow",
    });
    if (!res.ok) return null;
    if (PUBLIC_SITE && path === "/api/health") {
      const { raw_items, events } = (await res.json()).counts;
      return { raw_items, events } as T;
    }
    if (PUBLIC_SITE) return publicJson<T>(await res.text());
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

export function importanceStars(score: number): string {
  const n = score >= 75 ? 5 : score >= 60 ? 4 : score >= 45 ? 3 : score >= 30 ? 2 : 1;
  return "★".repeat(n) + "☆".repeat(5 - n);
}

export function formatCompactNumber(num: number | null | undefined): string {
  if (!num) return "0";
  if (num >= 10000) return `${(num / 1000).toFixed(1)}k`;
  if (num >= 1000) return `${(num / 1000).toFixed(1)}k`;
  return String(num);
}

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return "尚未记录";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return iso;
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return "刚刚";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} 分钟前`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} 小时前`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 30) return `${diffDay} 天前`;
  return new Date(ts).toISOString().slice(0, 10);
}
