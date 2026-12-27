import type { Metadata } from "next";
import { TopicsClient } from "@/components/TopicsClient";
import { buildPageMetadata } from "@/lib/seo";
import { serverFetchJson } from "@/lib/serverApi";
import type { TopicsDirectoryResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export const metadata: Metadata = buildPageMetadata({
  title: "行业专题与实体追踪",
  description: "纵向追踪六大 AI 核心赛道与活跃公司/模型实体档案，查看 14 天趋势、一手速递与开源生态。",
  path: "/topics",
});

export default async function TopicsPage() {
  const initialData = await serverFetchJson<TopicsDirectoryResponse>("/api/topics?days=30");
  return <TopicsClient initialData={initialData} />;
}
