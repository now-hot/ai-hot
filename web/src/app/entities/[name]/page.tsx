import { TopicDossierClient } from "@/components/TopicDossierClient";
import { PageLink as Link } from "@/components/PageNavigation";
import { serverFetchJson } from "@/lib/serverApi";
import type { TopicDossierResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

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

  return <TopicDossierClient initialDossier={dossier} />;
}
