"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import type { EventDetail } from "@/lib/types";
import { EventReaderPane } from "@/components/EventReaderPane";

export function EventDetailClient({ initialEvent }: { initialEvent: EventDetail }) {
  const [event, setEvent] = useState<EventDetail>(initialEvent);

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div>
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-2 transition hover:text-accent-fg"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          返回双屏情报台
        </Link>
      </div>

      <div className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-7">
        <EventReaderPane event={event} onEventUpdated={setEvent} />
      </div>
    </div>
  );
}
