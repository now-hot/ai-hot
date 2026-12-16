import { DigestClient } from "@/components/DigestClient";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { DailyEdition, DigestRecord, IntradayBriefResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DigestPage({
  searchParams,
}: {
  searchParams: Promise<{ date?: string; view?: string }>;
}) {
  const params = await searchParams;
  const date = typeof params.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(params.date) ? params.date : "";
  const intradayUrl = date ? `/api/editions/intraday?date=${date}` : "/api/editions/intraday";
  const [editions, intraday, digests] = await Promise.all([
    serverFetchJson<DailyEdition[]>("/api/editions"),
    serverFetchJson<IntradayBriefResponse>(intradayUrl),
    PUBLIC_SITE ? [] : serverFetchJson<DigestRecord[]>("/api/digests?limit=15"),
  ]);
  return (
    <DigestClient
      key={`${date}:${params.view || ""}`}
      initialDigests={digests || []}
      initialEditions={editions}
      initialIntraday={intraday}
      date={date}
      initialView={params.view === "edition" ? "edition" : params.view === "personal" ? "personal" : "intraday"}
    />
  );
}
