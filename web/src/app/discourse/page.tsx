import { DiscourseClient } from "@/components/DiscourseClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { DiscourseResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DiscoursePage({ searchParams }: {
  searchParams: Promise<{ channel?: string }>;
}) {
  const requested = (await searchParams).channel;
  const channel = requested === "x" || requested === "forum" || requested === "social" || requested === "articles"
    ? requested : "all";
  const data = await serverFetchJson<DiscourseResponse>("/api/discourse?sort=hot&limit=50&channel=" + channel);
  return <DiscourseClient key={channel} initialData={data} initialChannel={channel} />;
}
