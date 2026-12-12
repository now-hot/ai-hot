import { DigestClient } from "@/components/DigestClient";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { DigestRecord } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DigestPage() {
  const digests = PUBLIC_SITE ? [] : await serverFetchJson<DigestRecord[]>("/api/digests?limit=15");
  return <DigestClient initialDigests={digests || []} />;
}
