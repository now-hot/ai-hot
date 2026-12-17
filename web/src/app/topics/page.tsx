import { TopicsClient } from "@/components/TopicsClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { TopicsDirectoryResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function TopicsPage() {
  const initialData = await serverFetchJson<TopicsDirectoryResponse>("/api/topics?days=30");
  return <TopicsClient initialData={initialData} />;
}
