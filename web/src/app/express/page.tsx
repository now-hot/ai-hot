import type { Metadata } from "next";
import { ExpressClient } from "@/components/ExpressClient";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { ExpressResponse, MonitoredAccountsResponse } from "@/lib/types";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "X 圈动态 · 150+ AI 一线账号实时推文 — AI HOT",
  description: "持续跟踪 X / Twitter 等平台 150+ 核心 AI 公司、创始人、研究员、独立开发者与博主的一手动态，自动中文翻译、10 类归档、多账号转发合并与创作直连。",
};

export default async function ExpressPage({
  searchParams,
}: {
  searchParams: Promise<{ date?: string; role?: string; category?: string; q?: string; post?: string; handle?: string }>;
}) {
  const sp = await searchParams;
  const initDate = typeof sp.date === "string" && sp.date.trim() ? sp.date.trim() : "today";
  const initPostId = typeof sp.post === "string" ? sp.post.trim() : "";

  // Mirror the client's default "全部动态" fetch so the hydrated feed matches the SSR payload.
  const apiQuery = new URLSearchParams({
    date: initDate,
    ai_only: "false",
    merge_reposts: "true",
    limit: initDate === "7d" ? "250" : "160",
  });
  if (initPostId) apiQuery.set("post_id", initPostId);

  const [expressData, accountsData] = await Promise.all([
    serverFetchJson<ExpressResponse>(`/api/express?${apiQuery.toString()}`),
    PUBLIC_SITE ? Promise.resolve(null) : serverFetchJson<MonitoredAccountsResponse>("/api/express/accounts?status=all"),
  ]);

  return (
    <ExpressClient
      initialData={expressData}
      initialAccounts={accountsData}
      initialDate={initDate}
      initialRole={typeof sp.role === "string" ? sp.role : "all"}
      initialCategory={typeof sp.category === "string" ? sp.category : ""}
      initialQuery={typeof sp.q === "string" ? sp.q : ""}
      initialHandle={typeof sp.handle === "string" ? sp.handle : ""}
      initialPostId={initPostId}
      initialTime={Date.now()}
    />
  );
}
