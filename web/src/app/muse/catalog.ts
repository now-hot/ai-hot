import { apiFetch } from "@/lib/api";

export type Kind = "bot" | "tool" | "connector" | "guide" | "skill" | "workflow" | "invite" | "community" | "news";
export interface Resource {
  id: string;
  title: string;
  summary: string;
  kind: Kind;
  origin: "official" | "protocol" | "community" | "editorial" | "partner";
  url: string;
  tags: string[];
  repo: string | null;
  stars: number | null;
  growth: number | null;
  checked_at: string | null;
  pushed_at: string | null;
  published_at: string | null;
  expires_at: string | null;
  archived: boolean;
  guidance: string;
  prompt: string;
}

export interface MuseCatalog {
  items: Resource[];
  events: { id: string; title: string; time: string }[];
  kinds: Record<Kind, string>;
  now: string;
  origin: string;
}

export const provenance = { official: "Muse 官方", community: "社区", protocol: "协议项目", editorial: "AI HOT", partner: "合作方" };
export const outside = { target: "_blank", rel: "noopener noreferrer nofollow" };

export function siteUrl(origin: string) {
  return /^http:\/\/(?:127\.0\.0\.1|localhost)(:|$)/.test(origin) ? window.location.origin : origin;
}

export function dateLabel(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit", timeZone: "Asia/Shanghai",
  }).format(new Date(value));
}

export function expiry(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai", hour12: false,
  }).format(new Date(value)) + " 到期 (UTC+8)";
}

export async function museRequest<T>(suffix: string, body?: object): Promise<T> {
  const res = await apiFetch("/api/muse" + suffix, {
    cache: "no-store", signal: AbortSignal.timeout(14000),
    ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
  });
  const result = await res.json().catch(() => null);
  if (!res.ok || !result) throw new Error(typeof result?.detail === "string" ? result.detail : "请检查填写的信息或稍后重试。");
  return result as T;
}
