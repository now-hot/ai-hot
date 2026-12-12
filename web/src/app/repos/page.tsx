import { ReposClient } from "@/components/ReposClient";
import { serverFetchJson } from "@/lib/api";
import type { DeepReposResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ReposPage() {
  const data = await serverFetchJson<DeepReposResponse>("/api/repos?limit=50");
  return (
    <ReposClient
      initialData={
        data || {
          total: 0,
          languages: [],
          repos: [],
        }
      }
    />
  );
}
