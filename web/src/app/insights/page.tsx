import type { Metadata } from "next";
import { InsightsListClient } from "@/components/InsightsListClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { DeepInsightListResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "深度解读 · 五段式完整情报长文 — AI HOT",
  description: "基于原始核实报道、监测账号一手速递与社区多方实测，自动构建可读、可核查、可导出与二创的深度解读文章。",
};

export default async function InsightsPage({
  searchParams,
}: {
  searchParams: Promise<{ category?: string; q?: string }>;
}) {
  const sp = await searchParams;
  const cat = typeof sp.category === "string" ? sp.category.trim() : "";
  const q = typeof sp.q === "string" ? sp.q.trim() : "";

  const params = new URLSearchParams({ limit: "24", days: "21" });
  if (cat) params.set("category", cat);
  if (q) params.set("q", q);

  const data = await serverFetchJson<DeepInsightListResponse>(`/api/insights?${params.toString()}`);

  return <InsightsListClient initialData={data} initialCategory={cat} initialQuery={q} />;
}
