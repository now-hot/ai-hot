import type { NextRequest } from "next/server";
import { PUBLIC_SITE } from "@/lib/api";
import { publicJson, serverBackendUrl, serverFetchJson } from "@/lib/serverApi";

export async function GET(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  if (!PUBLIC_SITE) return new Response(null, { status: 404 });

  const { path } = await params;
  const endpoint = path.map(encodeURIComponent).join("/");
  const data = await serverFetchJson(`/api/${endpoint}${request.nextUrl.search}`);
  return data === null ? new Response(null, { status: 404 }) : Response.json(data);
}

// Only these isolated actions can cross from the public site into the private API.
export async function POST(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  if (!PUBLIC_SITE) return new Response(null, { status: 404 });
  const { path } = await params;
  const [area, action] = path;
  if (path.length !== 2 || (area !== "studio" && area !== "digests") || action !== "generate") {
    return new Response(null, { status: 404 });
  }
  if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") {
    return Response.json({ detail: "需要 JSON 请求。" }, { status: 415 });
  }
  const body = await request.text();
  if (body.length > 16384) return Response.json({ detail: "内容过长。" }, { status: 413 });
  const target = `/api/${area}/preview`;
  try {
    const response = await fetch(serverBackendUrl() + target, {
      method: "POST", headers: { "Content-Type": "application/json" }, body,
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(65000),
    });
    if (!response.ok) {
      const detail = response.status === 404 ? "所选内容已不可用。" :
        response.status < 500 ? "请检查选题和素材后重试。" : "处理失败，请稍后重试。";
      return Response.json({ detail }, { status: response.status });
    }
    return Response.json(publicJson(await response.text()), { headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({ detail: "服务暂时不可用，请稍后重试。" }, { status: 503 });
  }
}
