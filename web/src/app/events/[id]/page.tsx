import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { EventDetailClient } from "@/components/EventDetailClient";
import { SITE_NAME, buildPageMetadata, canonicalUrl, safeJsonLd } from "@/lib/seo";
import { serverFetchJson } from "@/lib/serverApi";
import type { EventDetail } from "@/lib/types";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string }>;
}): Promise<Metadata> {
  const { id } = await params;
  const event = await serverFetchJson<EventDetail>(`/api/events/${encodeURIComponent(id)}`);
  if (!event) {
    return { title: "事件详情" };
  }
  const title = event.title_zh || event.title;
  const desc = event.summary_zh || event.summary || `${title} — 多源事实追踪与行业影响分析`;
  return buildPageMetadata({
    title,
    description: desc,
    path: `/events/${encodeURIComponent(event.id)}`,
    type: "article",
    publishedTime: event.first_seen_at || event.last_activity_at,
    ogImagePath: `/events/${encodeURIComponent(event.id)}/opengraph-image`,
  });
}

export default async function EventDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const event = await serverFetchJson<EventDetail>(`/api/events/${encodeURIComponent(id)}`);
  if (!event) {
    notFound();
  }
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "NewsArticle",
    headline: event.title_zh || event.title,
    description: (event.summary_zh || event.summary || "").slice(0, 260),
    datePublished: event.first_seen_at || event.last_activity_at,
    dateModified: event.last_activity_at,
    mainEntityOfPage: canonicalUrl(`/events/${encodeURIComponent(event.id)}`),
    publisher: {
      "@type": "Organization",
      name: SITE_NAME,
    },
    about: (event.entities_json || []).slice(0, 6).map((name) => ({ "@type": "Thing", name })),
  };
  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: safeJsonLd(jsonLd) }}
      />
      <EventDetailClient initialEvent={event} />
    </>
  );
}
