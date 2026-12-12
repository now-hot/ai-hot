import { SettingsClient } from "@/components/SettingsClient";
import { notFound } from "next/navigation";
import { PUBLIC_SITE, serverFetchJson } from "@/lib/api";
import type { AiSettings, GleanSettings } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  if (PUBLIC_SITE) notFound();
  const [ai, glean] = await Promise.all([
    serverFetchJson<AiSettings>("/api/settings/ai"),
    serverFetchJson<GleanSettings>("/api/settings/glean"),
  ]);
  return <SettingsClient initialAi={ai} initialGlean={glean} />;
}
