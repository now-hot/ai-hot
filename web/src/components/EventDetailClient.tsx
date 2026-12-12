"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import type { EventDetail } from "@/lib/types";
import { EventReaderPane } from "@/components/EventReaderPane";
import { PageLink as Link } from "@/components/PageNavigation";

export function EventDetailClient({ initialEvent }: { initialEvent: EventDetail }) {
  const [event, setEvent] = useState<EventDetail>(initialEvent);
  const router = useRouter();
  const fromFeed = useSearchParams().get("from") === "feed";
  const hasNetwork = event.entities_json.length || event.related_events?.length || event.related_repos?.length;

  return (
    <div className={`mx-auto pb-12 ${hasNetwork ? "max-w-6xl" : "max-w-3xl"}`}>
      <div className="mb-4 border-b border-line pb-4 text-[13px] font-medium text-ink-2">
        {fromFeed ? (
          <button type="button" className="inline-flex items-center gap-2 hover:text-accent-fg"
            onClick={() => window.history.length > 1 ? router.back() : router.replace("/")}>
            <ArrowLeft size={15} />返回今日情报
          </button>
        ) : (
          <Link href="/" className="inline-flex items-center gap-2 hover:text-accent-fg">
            <ArrowLeft size={15} />今日情报
          </Link>
        )}
      </div>
      <EventReaderPane key={event.id} event={event} onEventUpdated={setEvent} />
    </div>
  );
}
