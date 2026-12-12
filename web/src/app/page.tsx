import { RadarClient } from "@/components/RadarClient";
import { serverFetchJson } from "@/lib/api";
import type { EventCard, EventDetail, RadarOverview } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const [overview, events] = await Promise.all([
    serverFetchJson<RadarOverview>("/api/events/overview?hours=48"),
    serverFetchJson<EventCard[]>("/api/events?sort=heat&hours=48&limit=45"),
  ]);

  const list = events || [];
  const firstDetail = list.length > 0
    ? await serverFetchJson<EventDetail>(`/api/events/${list[0].id}`)
    : null;

  return (
    <RadarClient
      initialOverview={overview}
      initialEvents={list}
      initialSelectedDetail={firstDetail}
    />
  );
}
