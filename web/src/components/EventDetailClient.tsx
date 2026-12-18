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
    <div className={`page-panel mobile-sheet mx-auto px-4 pb-12 max-sm:-my-3 max-sm:border-t-0 sm:px-7 lg:px-9 ${hasNetwork ? "max-w-6xl" : "max-w-[890px]"}`}>
      <div className="sticky top-[101px] z-20 mb-3 flex h-11 items-center justify-between gap-3 border-b border-line bg-surface text-[13px] font-medium text-ink-2 lg:static lg:mb-5 lg:h-14">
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
