import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { InsightArticleClient } from "@/components/InsightArticleClient";
import { SITE_NAME, buildPageMetadata, canonicalUrl, safeJsonLd } from "@/lib/seo";
import { serverFetchJson } from "@/lib/serverApi";
import type { DeepInsightDetailResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string }>;
}): Promise<Metadata> {
  const { id } = await params;
  const data = await serverFetchJson<DeepInsightDetailResponse>(
    `/api/insights/${encodeURIComponent(id)}`
  );
  if (!data) {
    return { title: "深度解读" };
  }
  return buildPageMetadata({
    title: `${data.article.title} · 深度解读`,
    description: data.article.subtitle || data.article.title,
    path: `/insights/${encodeURIComponent(data.event_id)}`,
    type: "article",
    publishedTime: data.last_activity_at,
  });
}

export default async function InsightDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const data = await serverFetchJson<DeepInsightDetailResponse>(
    `/api/insights/${encodeURIComponent(id)}`
  );
  if (!data) notFound();

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "NewsArticle",
    headline: data.article.title,
    description: data.article.subtitle,
    datePublished: data.last_activity_at,
    dateModified: data.article.generated_at || data.last_activity_at,
    mainEntityOfPage: canonicalUrl(`/insights/${encodeURIComponent(data.event_id)}`),
    publisher: { "@type": "Organization", name: SITE_NAME },
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: safeJsonLd(jsonLd) }}
      />
      <InsightArticleClient initialDetail={data} />
    </>
  );
}
