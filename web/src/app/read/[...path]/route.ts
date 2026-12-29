import type { NextRequest } from "next/server";
import { PUBLIC_SITE } from "@/lib/api";
import { publicJson, serverBackendUrl, serverFetchJson } from "@/lib/serverApi";

function cacheControlForEndpoint(endpoint: string): string | null {
  if (endpoint === "rankings") return null; // Rankings can report transient syncing/unavailable states
  if (endpoint === "stream/status") return "public, max-age=5, s-maxage=5, stale-while-revalidate=15";
  if (endpoint === "digests/profiles" || endpoint === "studio/skills") {
    return "public, max-age=120, s-maxage=300, stale-while-revalidate=600";
  }
  if (
    endpoint === "editions" ||
    endpoint === "editions/weekly" ||
    endpoint === "rankings/heat" ||
    endpoint === "muse" ||
    endpoint === "express/accounts"
  ) {
    return "public, max-age=30, s-maxage=60, stale-while-revalidate=180";
  }
  if (
    endpoint === "editions/intraday" ||
    endpoint === "topics" ||
    endpoint.startsWith("topics/") ||
    endpoint === "insights" ||
    endpoint.startsWith("insights/") ||
    endpoint === "repos" ||
    endpoint === "discourse" ||
    endpoint === "graph" ||
    endpoint.startsWith("events/entities/") ||
    /^events\/[0-9a-f-]{36}$/i.test(endpoint)
  ) {
    return "public, max-age=20, s-maxage=30, stale-while-revalidate=90";
  }
  if (
    endpoint === "events" ||
    endpoint === "events/overview" ||
    endpoint === "express" ||
    endpoint === "search/command"
  ) {
    return "public, max-age=15, s-maxage=20, stale-while-revalidate=60";
  }
  return null;
}

async function weakEtag(body: string): Promise<string> {
  const bytes = new TextEncoder().encode(body);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const hex = Array.from(new Uint8Array(digest))
    .slice(0, 8)
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
  return `W/"${hex}"`;
}

function etagMatches(inm: string | null, current: string): boolean {
  if (!inm) return false;
  const norm = (t: string) => t.trim().replace(/^[Ww]\//, "").replace(/-gzip"$/, '"');
  const cur = norm(current);
  return inm.split(",").some((part) => {
    const p = part.trim();
    return p === "*" || norm(p) === cur;
  });
}

export async function GET(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  if (!PUBLIC_SITE) return new Response(null, { status: 404 });

  const started = performance.now();
  const { path } = await params;
  const endpoint = path.map(encodeURIComponent).join("/");
  // The guest JSON projection cannot decode RSS, binary avatars, or a skill archive.
  if (
    endpoint === "express/avatar" ||
    endpoint === "muse/rss.xml" ||
    /^v1\/agent(?:\/(?:latest|featured|hot|search|edition|express|daily|weekly|monthly|rss\.xml|skill\.zip|events\/[a-f0-9-]{36}))?$/.test(endpoint)
  ) {
    try {
      const response = await fetch(serverBackendUrl() + "/api/" + endpoint + request.nextUrl.search, {
        cache: "no-store", redirect: "error", signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) {
        const status = response.status >= 500 ? 503 : response.status;
        const detail = status === 404 ? "未找到公开新闻事件" : status === 422 ? "请检查查询参数" : "请求失败";
        return Response.json({ detail }, { status });
      }
      const headers = new Headers({ "X-Content-Type-Options": "nosniff" });
      for (const name of ["content-type", "content-disposition", "cache-control"]) {
        const value = response.headers.get(name);
        if (value) headers.set(name, value);
      }
      return new Response(response.body, { headers });
    } catch {
      return Response.json({ detail: "新闻服务暂时不可用" }, { status: 503 });
    }
  }
  const data = await serverFetchJson(`/api/${endpoint}${request.nextUrl.search}`);
  if (data === null) return new Response(null, { status: 404 });

  const durMs = (performance.now() - started).toFixed(1);
  const cacheControl = cacheControlForEndpoint(endpoint);
  if (cacheControl) {
    const body = JSON.stringify(data);
    const etag = await weakEtag(body);
    const headers: Record<string, string> = {
      ETag: etag,
      "Cache-Control": cacheControl,
      Vary: "Accept-Encoding",
      "Server-Timing": `read;dur=${durMs}`,
    };
    if (etagMatches(request.headers.get("if-none-match"), etag)) {
      return new Response(null, { status: 304, headers });
    }
    return new Response(body, {
      status: 200,
      headers: { ...headers, "Content-Type": "application/json; charset=utf-8" },
    });
  }
  return Response.json(data, {
    headers: {
      "Cache-Control": "no-store",
      "Server-Timing": `read;dur=${durMs}`,
    },
  });
}

// Only these isolated actions can cross from the public site into the private API.
export async function POST(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  if (!PUBLIC_SITE) return new Response(null, { status: 404 });
  const { path } = await params;
  const [area, action] = path;
  const muse = area === "muse" && (action === "submissions" || action === "reports");
  const expressPublic = area === "express" && (action === "ask" || action === "recommendations");
  const studioRelay = area === "studio" && action === "relay";
  if (path.length !== 2 || (!muse && !expressPublic && !studioRelay && ((area !== "studio" && area !== "digests") || action !== "generate"))) {
    return new Response(null, { status: 404 });
  }
  if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") {
    return Response.json({ detail: "需要 JSON 请求。" }, { status: 415 });
  }
  const body = await request.text();
  const maxBodyBytes = studioRelay ? 65536 : 16384;
  if (new TextEncoder().encode(body).length > maxBodyBytes) return Response.json({ detail: "内容过长。" }, { status: 413 });
  const target = studioRelay
    ? "/api/studio/relay"
    : muse
      ? `/api/muse/${action}`
      : expressPublic
        ? `/api/express/${action}`
        : `/api/${area}/preview`;
  try {
    const response = await fetch(serverBackendUrl() + target, {
      method: "POST", headers: { "Content-Type": "application/json" }, body,
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(65000),
    });
    if (!response.ok) {
      if (studioRelay) {
        const failure = await response.json().catch(() => null);
        const detail = typeof failure?.detail === "string" && failure.detail.trim()
          ? failure.detail.trim().slice(0, 160)
          : "中转请求失败，请稍后重试。";
        return Response.json({ detail }, { status: response.status, headers: { "Cache-Control": "no-store" } });
      }
      if (muse || expressPublic) {
        const details: Record<number, string> = {
          404: "资源已失效。", 409: expressPublic ? "该账号已在监测名单或待审核队列中。" : "该链接已收录或已提交。",
          422: expressPublic ? "请检查账号 Handle 与推荐信息格式。" : "请检查名称、简介和公开链接格式。",
          429: "提交较多，请稍后再试。",
        };
        return Response.json({ detail: details[response.status] || "提交失败，请稍后重试。" }, { status: response.status });
      }
      if (area === "studio" && response.status === 400) {
        const failure = await response.json().catch(() => null);
        if (typeof failure?.detail === "string" && /^(这段内容加上来源超过 X 单帖|X 单帖|摘录和来源|所选摘录|请补充|所选事件|请先选择)/.test(failure.detail)) {
          return Response.json({ detail: failure.detail.slice(0, 160) }, { status: 400 });
        }
      }
      const detail = response.status === 404 ? "所选内容已不可用。" :
        response.status < 500 ? "请检查选题和素材后重试。" : "处理失败，请稍后重试。";
      return Response.json({ detail }, { status: response.status });
    }
    if (studioRelay) {
      return Response.json(await response.json(), { headers: { "Cache-Control": "no-store" } });
    }
    return Response.json(publicJson(await response.text()), { headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({ detail: "服务暂时不可用，请稍后重试。" }, { status: 503 });
  }
}
