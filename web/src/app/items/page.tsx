import { ItemsClient } from "@/components/ItemsClient";
import { serverFetchJson } from "@/lib/api";
import type { RawItem } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ItemsPage() {
  const items = await serverFetchJson<RawItem[]>("/api/items?limit=80");
  return <ItemsClient initialItems={items || []} />;
}
