import { SourcesClient } from "@/components/SourcesClient";
import { notFound } from "next/navigation";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { SourceItem, SourceMetrics, SourcePack } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function SourcesPage() {
  if (PUBLIC_SITE) notFound();
  const [sources, metrics, packs] = await Promise.all([
    serverFetchJson<SourceItem[]>("/api/sources"),
    serverFetchJson<SourceMetrics>("/api/sources/metrics"),
    serverFetchJson<SourcePack[]>("/api/sources/packs"),
  ]);
  return (
    <SourcesClient
      initialSources={sources || []}
      initialMetrics={metrics}
      initialPacks={packs || []}
    />
  );
}
