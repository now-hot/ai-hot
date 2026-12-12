import { notFound } from "next/navigation";
import { EventDetailClient } from "@/components/EventDetailClient";
import { serverFetchJson } from "@/lib/serverApi";
import type { EventDetail } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function EventDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const event = await serverFetchJson<EventDetail>(`/api/events/${encodeURIComponent(id)}`);
  if (!event) {
    notFound();
  }
  return <EventDetailClient initialEvent={event} />;
}
