import { SettingsClient } from "@/components/SettingsClient";
import { PersonalAISettings } from "@/components/PersonalAI";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { AiSettings, GleanSettings } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  if (PUBLIC_SITE) return <PersonalAISettings />;
  const [ai, glean] = await Promise.all([
    serverFetchJson<AiSettings>("/api/settings/ai"),
    serverFetchJson<GleanSettings>("/api/settings/glean"),
  ]);
  return <SettingsClient initialAi={ai} initialGlean={glean} />;
}
