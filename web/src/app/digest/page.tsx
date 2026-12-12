import { DigestClient } from "@/components/DigestClient";
import { PUBLIC_SITE, serverFetchJson } from "@/lib/api";
import type { DigestRecord } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DigestPage() {
  const digests = PUBLIC_SITE ? [] : await serverFetchJson<DigestRecord[]>("/api/digests?limit=15");
  return <DigestClient initialDigests={digests || []} />;
}
