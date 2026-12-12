import { DigestClient } from "@/components/DigestClient";
import { serverFetchJson } from "@/lib/api";
import type { DigestRecord } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DigestPage() {
  const digests = await serverFetchJson<DigestRecord[]>("/api/digests?limit=15");
  return <DigestClient initialDigests={digests || []} />;
}
