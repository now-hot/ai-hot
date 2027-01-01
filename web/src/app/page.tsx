import { RadarClient } from "@/components/RadarClient";
import { buildEventsPath, DEFAULT_FEED } from "@/lib/eventsFeed";
import { serverFetchJson } from "@/lib/serverApi";
import type { EventCard, EventDetail } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const events = await serverFetchJson<EventCard[]>(buildEventsPath(DEFAULT_FEED, false));
  const firstId = events?.[0]?.id;
  const initialDetail = firstId
    ? await serverFetchJson<EventDetail>(`/api/events/${encodeURIComponent(firstId)}?lite=true`)
    : null;
  return <RadarClient initialEvents={events} initialDetail={initialDetail} initialTime={Date.now()} />;
}
