import { ReposClient } from "@/components/ReposClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { DeepReposResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ReposPage() {
  const data = await serverFetchJson<DeepReposResponse>("/api/repos?limit=100");
  return <ReposClient initialData={data} />;
}
