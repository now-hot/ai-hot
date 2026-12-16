import { StudioClient } from "@/components/StudioClient";
import { PUBLIC_SITE } from "@/lib/api";
import { serverFetchJson } from "@/lib/serverApi";
import type { AiSettings, ContentSkill, EventCard, GeneratedPost } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function StudioPage({
  searchParams,
}: {
  searchParams: Promise<{ event?: string; skill?: string; platform?: string; tab?: string; post?: string; brief?: string }>;
}) {
  const sp = await searchParams;
  const [skills, posts, events, aiSettings] = await Promise.all([
    serverFetchJson<ContentSkill[]>("/api/studio/skills"),
    PUBLIC_SITE ? [] : serverFetchJson<GeneratedPost[]>("/api/studio/posts?limit=50"),
    serverFetchJson<EventCard[]>("/api/events?sort=importance&hours=168&limit=60&content_kind=news"),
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
      key={JSON.stringify([sp.event, sp.skill, sp.platform, sp.post, sp.tab, sp.brief])}
      briefKey={typeof sp.brief === "string" && !sp.event && !sp.post ? sp.brief : ""}
      initialSkills={(skills || []).filter((skill) => !PUBLIC_SITE || (skill.is_builtin && skill.enabled))}
      initialPosts={posts || []}
      initialEvents={events || []}
      initialAi={aiSettings}
      preselectedEvent={preselectedEvent}
      preselectedSkillSlug={sp.skill || (sp.platform === "x" ? "x_post" : sp.platform) || ""}
      preselectedPostId={sp.post || ""}
      initialTab={sp.tab === "skills" ? "skills" : "compose"}
      openLibrary={sp.tab === "library"}
    />
  );
}
