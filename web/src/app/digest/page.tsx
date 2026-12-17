import { DigestClient } from "@/components/DigestClient";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type {
  DailyEdition,
  DigestRecord,
  IntradayBriefResponse,
  WeeklyBriefResponse,
} from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DigestPage({
  searchParams,
}: {
  searchParams: Promise<{ date?: string; view?: string; week?: string }>;
}) {
  const params = await searchParams;
  const date = typeof params.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(params.date) ? params.date : "";
  const week = typeof params.week === "string" && /^\d{4}-W\d{2}$/i.test(params.week) ? params.week.toUpperCase() : "";
  const initialView =
    params.view === "weekly"
      ? "weekly"
      : params.view === "edition"
        ? "edition"
        : params.view === "personal"
          ? "personal"
          : "intraday";
  const intradayUrl = date ? `/api/editions/intraday?date=${date}` : "/api/editions/intraday";
  const weeklyUrl = week ? `/api/editions/weekly?week=${week}` : "/api/editions/weekly";

  const [editions, intraday, weekly, digests] = await Promise.all([
    serverFetchJson<DailyEdition[]>("/api/editions"),
    serverFetchJson<IntradayBriefResponse>(intradayUrl),
    initialView === "weekly" ? serverFetchJson<WeeklyBriefResponse>(weeklyUrl) : Promise.resolve(null),
    PUBLIC_SITE ? [] : serverFetchJson<DigestRecord[]>("/api/digests?limit=15"),
  ]);
  return (
    <DigestClient
      key={`${date}:${week}:${initialView}`}
      initialDigests={digests || []}
      initialEditions={editions}
      initialIntraday={intraday}
      initialWeekly={weekly}
      date={date}
      week={week}
      initialView={initialView}
    />
  );
}
