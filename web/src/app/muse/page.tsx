import type { Metadata } from "next";
import { serverFetchJson } from "@/lib/serverApi";
import { MuseClient } from "./MuseClient";
import type { MuseCatalog } from "./catalog";

export const dynamic = "force-dynamic";
export const metadata: Metadata = {
  title: "Muse 生态导航 | AI HOT",
  description: "查找 Meta Muse 连接器、Telegram Bot、开源工具、使用教程与公开邀请信息。",
  alternates: { types: { "application/rss+xml": "/api/muse/rss.xml" } },
};

export default async function MusePage() {
  const initial = await serverFetchJson<MuseCatalog>("/api/muse");
  return <MuseClient initial={initial} />;
}
