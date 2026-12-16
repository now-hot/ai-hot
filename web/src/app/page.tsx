import { RadarClient } from "@/components/RadarClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { EventCard } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const events = await serverFetchJson<EventCard[]>("/api/events?sort=heat&hours=48&limit=46");
  return <RadarClient initialEvents={events} initialTime={Date.now()} />;
}
