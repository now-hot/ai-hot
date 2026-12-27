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
  params: Promise<{ name: string }>;
}): Promise<Metadata> {
  const { name } = await params;
  const decodedName = decodeURIComponent(name);
  const dossier = await serverFetchJson<TopicDossierResponse>(
    `/api/topics/${encodeURIComponent(decodedName)}?days=60&limit=10`
  );
  const title = dossier ? `${dossier.title} · 实体情报档案` : `${decodedName} · 实体情报档案`;
  const desc = dossier?.subtitle || `持续追踪 ${decodedName} 的近期 AI 事件、一手速递、深度解读与开源动态。`;
  return buildPageMetadata({
    title,
    description: desc,
    path: `/entities/${encodeURIComponent(decodedName)}`,
  });
}

export default async function EntityProfilePage({
  params,
}: {
  params: Promise<{ name: string }>;
}) {
  const { name } = await params;
  const decodedName = decodeURIComponent(name);
  const dossier = await serverFetchJson<TopicDossierResponse>(
    `/api/topics/${encodeURIComponent(decodedName)}?days=60&limit=60`
  );

  if (!dossier) {
    return (
      <div className="page-panel mx-auto max-w-3xl py-16 text-center text-sm text-ink-2">
        档案暂时无法加载。
        <Link href={`/entities/${encodeURIComponent(decodedName)}`} className="ml-2 font-medium text-accent-fg hover:underline">
          重试
        </Link>
      </div>
    );
  }

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "CollectionPage",
    name: `${dossier.title} · ${SITE_NAME}`,
    description: dossier.subtitle || `${decodedName} 近期 AI 动态时间线`,
    url: canonicalUrl(`/entities/${encodeURIComponent(decodedName)}`),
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
