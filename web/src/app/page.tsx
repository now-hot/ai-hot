import { RadarClient } from "@/components/RadarClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { EventCard, EventDetail } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const events = await serverFetchJson<EventCard[]>("/api/events?sort=heat&hours=48&limit=46&compact=true");
  const firstId = events?.[0]?.id;
  const initialDetail = firstId
    ? await serverFetchJson<EventDetail>(`/api/events/${encodeURIComponent(firstId)}`)
    : null;
  return <RadarClient initialEvents={events} initialDetail={initialDetail} initialTime={Date.now()} />;
}
