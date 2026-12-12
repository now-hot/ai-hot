import { SourcesClient } from "@/components/SourcesClient";
import { serverFetchJson } from "@/lib/api";
import type { SourceItem, SourceMetrics, SourcePack } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function SourcesPage() {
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
