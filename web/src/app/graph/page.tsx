import { GraphClient } from "@/components/GraphClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { KnowledgeGraphResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function GraphPage() {
  const data = await serverFetchJson<KnowledgeGraphResponse>("/api/graph?hours=168&limit_nodes=26");
  return (
    <GraphClient
      initialData={
        data || {
          summary: { window_hours: 168, total_nodes: 0, total_edges: 0, events_scanned: 0 },
          nodes: [],
          edges: [],
        }
      }
    />
  );
}
