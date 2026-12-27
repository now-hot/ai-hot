import type { MetadataRoute } from "next";
import { SITE_ORIGIN } from "@/lib/seo";
import { serverFetchJson } from "@/lib/serverApi";
import type { DeepInsightListResponse, EventCard, TopicsDirectoryResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

function safeDate(raw: string | null | undefined, fallback: Date): Date {
  if (!raw) return fallback;
  const parsed = new Date(raw);
  return Number.isNaN(parsed.getTime()) ? fallback : parsed;
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const now = new Date();
  const staticPaths = [
    { path: "/", priority: 1.0, changeFrequency: "hourly" as const },
    { path: "/express", priority: 0.9, changeFrequency: "hourly" as const },
    { path: "/digest", priority: 0.9, changeFrequency: "hourly" as const },
    { path: "/topics", priority: 0.85, changeFrequency: "daily" as const },
    { path: "/insights", priority: 0.85, changeFrequency: "daily" as const },
    { path: "/rankings", priority: 0.8, changeFrequency: "daily" as const },
    { path: "/muse", priority: 0.75, changeFrequency: "daily" as const },
    { path: "/agent", priority: 0.7, changeFrequency: "weekly" as const },
  ];

  const entries: MetadataRoute.Sitemap = staticPaths.map((item) => ({
    url: `${SITE_ORIGIN}${item.path}`,
    lastModified: now,
    changeFrequency: item.changeFrequency,
    priority: item.priority,
  }));

  const [events, topics, insights] = await Promise.all([
    serverFetchJson<EventCard[]>("/api/events?limit=60&sort=recent"),
    serverFetchJson<TopicsDirectoryResponse>("/api/topics?days=60"),
    serverFetchJson<DeepInsightListResponse>("/api/insights?limit=30"),
  ]);

  if (Array.isArray(events)) {
    for (const ev of events) {
      entries.push({
        url: `${SITE_ORIGIN}/events/${encodeURIComponent(ev.id)}`,
        lastModified: safeDate(ev.last_activity_at, now),
        changeFrequency: "daily",
        priority: 0.8,
      });
    }
  }

  if (insights?.items) {
    for (const item of insights.items) {
      entries.push({
        url: `${SITE_ORIGIN}/insights/${encodeURIComponent(item.event_id)}`,
        lastModified: safeDate(item.last_activity_at, now),
        changeFrequency: "weekly",
        priority: 0.8,
      });
    }
  }

  if (topics?.tracks) {
    for (const tr of topics.tracks) {
      entries.push({
        url: `${SITE_ORIGIN}/topics/${encodeURIComponent(tr.slug)}`,
        lastModified: safeDate(tr.latest_at, now),
        changeFrequency: "daily",
        priority: 0.8,
      });
    }
  }

  if (topics?.groups) {
    for (const grp of topics.groups) {
      for (const item of grp.items.slice(0, 15)) {
        entries.push({
          url: `${SITE_ORIGIN}/entities/${encodeURIComponent(item.name)}`,
          lastModified: safeDate(item.latest_at, now),
          changeFrequency: "daily",
          priority: 0.75,
        });
      }
    }
  }

  return entries;
}
