import { TopicDossierClient } from "@/components/TopicDossierClient";
import { PageLink as Link } from "@/components/PageNavigation";
import { serverFetchJson } from "@/lib/serverApi";
import type { TopicDossierResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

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

  return <TopicDossierClient initialDossier={dossier} />;
}
