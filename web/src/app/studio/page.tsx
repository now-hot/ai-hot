import { StudioClient } from "@/components/StudioClient";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { AiSettings, ContentSkill, EventCard, GeneratedPost } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function StudioPage({
  searchParams,
}: {
  searchParams: Promise<{ event?: string; skill?: string; tab?: string }>;
}) {
  const sp = await searchParams;
  const [skills, posts, events, aiSettings] = await Promise.all([
    serverFetchJson<ContentSkill[]>("/api/studio/skills"),
    PUBLIC_SITE ? [] : serverFetchJson<GeneratedPost[]>("/api/studio/posts?limit=30"),
    serverFetchJson<EventCard[]>("/api/events?sort=heat&hours=168&limit=40"),
    PUBLIC_SITE ? null : serverFetchJson<AiSettings>("/api/settings/ai"),
  ]);

  let preselectedEvent: EventCard | null = null;
  if (sp.event) {
    const found = (events || []).find((e) => e.id === sp.event);
    if (found) {
      preselectedEvent = found;
    } else {
      const fetched = await serverFetchJson<EventCard>(`/api/events/${encodeURIComponent(sp.event)}`);
      if (fetched) preselectedEvent = fetched;
    }
  }

  return (
    <StudioClient
      initialSkills={(skills || []).filter((skill) => !PUBLIC_SITE || (skill.is_builtin && skill.enabled))}
      initialPosts={posts || []}
      initialEvents={events || []}
      initialAi={aiSettings}
      preselectedEvent={preselectedEvent}
      preselectedSkillSlug={sp.skill || ""}
      initialTab={!PUBLIC_SITE && sp.tab === "skills" ? "skills" : "compose"}
    />
  );
}
