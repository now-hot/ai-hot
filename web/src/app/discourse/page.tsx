import { DiscourseClient } from "@/components/DiscourseClient";
import { serverFetchJson } from "@/lib/api";
import type { DiscourseResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DiscoursePage() {
  const data = await serverFetchJson<DiscourseResponse>("/api/discourse?sort=hot&limit=50");
  return (
    <DiscourseClient
      initialData={data || { total: 0, sources: [], posts: [] }}
    />
  );
}
