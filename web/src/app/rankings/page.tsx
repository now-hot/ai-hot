import type { Metadata } from "next";
import { RankingsClient, type RankingData, type HeatData } from "@/components/RankingsClient";
import { serverFetchJson } from "@/lib/serverApi";

export const dynamic = "force-dynamic";
export const metadata: Metadata = {
  title: "AI 排行榜 | AI HOT",
  description: "直达 Artificial Analysis 综合能力、编程、输出速度和任务成本官方图表，查看 AI HOT 本站新闻与社区讨论热度。",
};

export default async function RankingsPage() {
  const [data, heat] = await Promise.all([
    serverFetchJson<RankingData>("/api/rankings"),
    serverFetchJson<HeatData>("/api/rankings/heat?days=7"),
  ]);
  return <RankingsClient initialData={data} initialHeat={heat} />;
}
