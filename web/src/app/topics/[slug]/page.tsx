import type { Metadata } from "next";
import { TopicDossierClient } from "@/components/TopicDossierClient";
import { PageLink as Link } from "@/components/PageNavigation";
import { SITE_NAME, buildPageMetadata, canonicalUrl, safeJsonLd } from "@/lib/seo";
import { serverFetchJson } from "@/lib/serverApi";
import type { TopicDossierResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const decoded = decodeURIComponent(slug);
  const dossier = await serverFetchJson<TopicDossierResponse>(
    `/api/topics/${encodeURIComponent(decoded)}?days=60&limit=10`
  );
  const title = dossier ? `${dossier.title} · 行业专题追踪` : `${decoded} · 行业专题追踪`;
  const desc = dossier?.subtitle || `纵向追踪 ${decoded} 赛道近期关键进展、开源仓库与行业趋势。`;
  return buildPageMetadata({
    title,
    description: desc,
    path: `/topics/${encodeURIComponent(decoded)}`,
  });
}

export default async function TopicDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const decoded = decodeURIComponent(slug);
  const dossier = await serverFetchJson<TopicDossierResponse>(
    `/api/topics/${encodeURIComponent(decoded)}?days=60&limit=60`
  );

  if (!dossier) {
    return (
      <div className="page-panel mx-auto max-w-3xl py-16 text-center text-sm text-ink-2">
        专题档案暂时无法加载。
        <Link href="/topics" className="ml-2 font-medium text-accent-fg hover:underline">
          返回专题追踪
        </Link>
      </div>
    );
  }

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    name: `${dossier.title} · ${SITE_NAME}`,
    description: dossier.subtitle || `${dossier.title} 行业专题档案`,
    url: canonicalUrl(`/topics/${encodeURIComponent(decoded)}`),
    mainEntity: {
      "@type": "ItemList",
      itemListElement: (dossier.events || []).slice(0, 12).map((ev, idx) => ({
        "@type": "ListItem",
        position: idx + 1,
        url: canonicalUrl(`/events/${encodeURIComponent(ev.id)}`),
        name: ev.title_zh || ev.title,
      })),
    },
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: safeJsonLd(jsonLd) }}
      />
      <TopicDossierClient initialDossier={dossier} />
    </>
  );
}
