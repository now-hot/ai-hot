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

export async function serverFetchJson<T>(path: string): Promise<T | null> {
  try {
    if (PUBLIC_SITE) {
      const url = new URL(path, serverBackendUrl());
      const allowed = /^\/api\/(?:events(?:\/(?:overview|[0-9a-f-]{36}|entities\/[^/]+))?|express(?:\/accounts)?|editions(?:\/(?:intraday|weekly))?|digests\/profiles|insights(?:\/[^/]+)?|repos|discourse|graph|topics(?:\/[^/]+)?|rankings(?:\/heat)?|search\/command|studio\/skills|stream\/status)$/;
      if (url.pathname !== "/api/muse" && !allowed.test(url.pathname)) return null;
      url.searchParams.delete("unread_only");
      url.searchParams.delete("bookmarked_only");
      path = url.pathname + url.search;
      if (url.pathname === "/api/studio/skills") path = "/api/studio/public-skills";
      if (url.pathname === "/api/stream/status") path = "/api/health";
    }
    // Only the admin build can forward an authenticated session to the internal API.
    const session = ADMIN_BASE && !PUBLIC_SITE ? (await cookies()).get("__Host-aihot-admin") : null;
    const res = await fetch(`${serverBackendUrl()}${path}`, {
      headers: session ? { Cookie: `__Host-aihot-admin=${encodeURIComponent(session.value)}` } : {},
      cache: "no-store",
      redirect: "error",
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
