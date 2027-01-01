import { cache } from "react";
import { cookies } from "next/headers";
import { ADMIN_BASE, PUBLIC_SITE } from "@/lib/api";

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

// Short-lived in-process Node.js micro-cache + in-flight singleflight deduplication strictly for PUBLIC_SITE reads.
// Never shared with admin mode or authenticated cookies.
const PUBLIC_CACHE_MAX = 240;
const publicSsrCache = new Map<string, { value: unknown; expiresAt: number }>();
const publicInFlight = new Map<string, Promise<unknown>>();

function publicCacheTtlMs(pathname: string): number {
  if (pathname === "/api/rankings") return 0; // Rankings may report transient syncing/unavailable states
  if (pathname === "/api/health" || pathname === "/api/stream/status") return 5_000;
  if (
    pathname === "/api/digests/profiles" ||
    pathname === "/api/studio/public-skills" ||
    pathname === "/api/studio/skills"
  ) {
    return 120_000;
  }
  if (pathname.startsWith("/api/editions") || pathname.startsWith("/api/topics") || pathname === "/api/muse") return 25_000;
  if (pathname.startsWith("/api/insights") || pathname === "/api/repos") return 25_000;
  if (pathname === "/api/graph") return 25_000;
  if (pathname.startsWith("/api/rankings/heat")) return 45_000;
  return 12_000;
}

function getCachedPublicValue(key: string): unknown | undefined {
  const hit = publicSsrCache.get(key);
  if (!hit) return undefined;
  if (hit.expiresAt <= Date.now()) {
    publicSsrCache.delete(key);
    return undefined;
  }
  return hit.value;
}

function setCachedPublicValue(key: string, value: unknown, ttlMs: number): void {
  if (ttlMs <= 0) return;
  if (publicSsrCache.size >= PUBLIC_CACHE_MAX) {
    const firstKey = publicSsrCache.keys().next().value;
    if (firstKey !== undefined) publicSsrCache.delete(firstKey);
  }
  publicSsrCache.set(key, { value, expiresAt: Date.now() + ttlMs });
}

async function _serverFetchJsonUncached(path: string): Promise<unknown> {
  try {
    let resolvedPath = path;
    let pathname = "";
    if (PUBLIC_SITE) {
      const url = new URL(path, serverBackendUrl());
      pathname = url.pathname;
      const allowed = /^\/api\/(?:events(?:\/(?:[0-9a-f-]{36}(?:\/related)?|entities\/[^/]+))?|express(?:\/accounts)?|editions(?:\/(?:intraday|weekly))?|digests\/profiles|insights(?:\/[^/]+)?|repos|discourse|graph|topics(?:\/[^/]+)?|rankings(?:\/heat)?|search\/command|studio\/skills|stream\/status)$/;
      if (url.pathname !== "/api/muse" && !allowed.test(url.pathname)) return null;
      url.searchParams.delete("unread_only");
      url.searchParams.delete("bookmarked_only");
      resolvedPath = url.pathname + url.search;
      if (url.pathname === "/api/studio/skills") {
        resolvedPath = "/api/studio/public-skills";
        pathname = "/api/studio/public-skills";
      }
      if (url.pathname === "/api/stream/status") {
        resolvedPath = "/api/health";
        pathname = "/api/health";
      }

      const ttlMs = publicCacheTtlMs(pathname);
      if (ttlMs > 0) {
        const cached = getCachedPublicValue(resolvedPath);
        if (cached !== undefined) return cached;
        const inflight = publicInFlight.get(resolvedPath);
        if (inflight) return await inflight;
      }

      const fetchTask = (async () => {
        const res = await fetch(`${serverBackendUrl()}${resolvedPath}`, {
          cache: "no-store",
          redirect: "error",
          signal: AbortSignal.timeout(15_000),
        });
        if (!res.ok) return null;
        let parsed: unknown;
        if (resolvedPath === "/api/health") {
          const { raw_items, recent_news_items, events } = (await res.json()).counts;
          parsed = { raw_items, recent_news_items, events };
        } else {
          parsed = publicJson(await res.text());
        }
        if (ttlMs > 0 && parsed !== null) {
          setCachedPublicValue(resolvedPath, parsed, ttlMs);
        }
        return parsed;
      })();

      if (ttlMs > 0) {
        publicInFlight.set(resolvedPath, fetchTask);
        try {
          return await fetchTask;
        } finally {
          publicInFlight.delete(resolvedPath);
        }
      }
      return await fetchTask;
    }

    // Only the admin build can forward an authenticated session to the internal API.
    const session = ADMIN_BASE && !PUBLIC_SITE ? (await cookies()).get("__Host-aihot-admin") : null;
    const res = await fetch(`${serverBackendUrl()}${resolvedPath}`, {
      headers: session ? { Cookie: `__Host-aihot-admin=${encodeURIComponent(session.value)}` } : {},
      cache: "no-store",
      redirect: "error",
    });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

// Per-request React.cache() deduplicates identical calls between generateMetadata() and Page components.
const _requestCachedFetch = cache(_serverFetchJsonUncached);

export async function serverFetchJson<T>(path: string): Promise<T | null> {
  return (await _requestCachedFetch(path)) as T | null;
}
