import type { Metadata } from "next";
import { DigestClient } from "@/components/DigestClient";
import { PUBLIC_SITE } from "@/lib/api";
import { SITE_NAME, buildPageMetadata, canonicalUrl, safeJsonLd } from "@/lib/seo";
import { serverFetchJson } from "@/lib/serverApi";
import type {
  DailyEdition,
  DigestRecord,
  IntradayBriefResponse,
  WeeklyBriefResponse,
} from "@/lib/types";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  searchParams,
}: {
  searchParams: Promise<{ date?: string; view?: string; week?: string }>;
}): Promise<Metadata> {
  const params = await searchParams;
  const date = typeof params.date === "string" && /^\d{4}-\d{2}-\d{2}$/.test(params.date) ? params.date : "";
  const week = typeof params.week === "string" && /^\d{4}-W\d{2}$/i.test(params.week) ? params.week.toUpperCase() : "";
  const isWeekly = params.view === "weekly";
  const title = isWeekly
    ? `AI 行业周报${week ? ` · ${week}` : ""}`
    : `AI 行业日报${date ? ` · ${date}` : ""}`;
  const description = isWeekly
    ? "按核心行业赛道汇总一周关键突破、开源进展与趋势脉络。"
    : "日内多轮三层 AI 行业简报：今日头条、行业主线与分类速查，支持新闻/创作者/研究三视角切换。";
  const path = isWeekly
    ? `/digest?view=weekly${week ? `&week=${week}` : ""}`
    : `/digest${date ? `?date=${date}` : ""}`;
  return buildPageMetadata({ title, description, path });
}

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
    initialView === "edition" ? serverFetchJson<DailyEdition[]>("/api/editions") : Promise.resolve(null),
    initialView === "intraday" ? serverFetchJson<IntradayBriefResponse>(intradayUrl) : Promise.resolve(null),
    initialView === "weekly" ? serverFetchJson<WeeklyBriefResponse>(weeklyUrl) : Promise.resolve(null),
    PUBLIC_SITE ? [] : serverFetchJson<DigestRecord[]>("/api/digests?limit=15"),
  ]);

  const jsonLd = intraday?.brief
    ? {
        "@context": "https://schema.org",
        "@type": "ItemList",
        name: `${SITE_NAME} AI 日报 · ${intraday.brief_date}`,
        url: canonicalUrl(`/digest?date=${intraday.brief_date}`),
        itemListElement: (intraday.brief.headlines || []).map((it, idx) => ({
          "@type": "ListItem",
          position: idx + 1,
          url: canonicalUrl(`/events/${encodeURIComponent(it.event_id)}`),
          name: it.title,
        })),
      }
    : null;

  return (
    <>
      {jsonLd && (
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: safeJsonLd(jsonLd) }}
        />
      )}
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
    </>
  );
}
