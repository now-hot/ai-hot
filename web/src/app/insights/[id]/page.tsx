import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { InsightArticleClient } from "@/components/InsightArticleClient";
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
    return { title: "深度解读 — AI HOT" };
  }
  return {
    title: `${data.article.title} · 深度解读 — AI HOT`,
    description: data.article.subtitle,
  };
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

  return <InsightArticleClient initialDetail={data} />;
}
