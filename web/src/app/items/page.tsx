import { ItemsClient } from "@/components/ItemsClient";
import { notFound } from "next/navigation";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { RawItem } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ItemsPage() {
  if (PUBLIC_SITE) notFound();
  const items = await serverFetchJson<RawItem[]>("/api/items?limit=80");
  return <ItemsClient initialItems={items || []} />;
}
