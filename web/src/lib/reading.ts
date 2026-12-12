"use client";

import { useSyncExternalStore } from "react";
import { PUBLIC_SITE } from "@/lib/api";
import type { EventCard } from "@/lib/types";

type Flags = Pick<EventCard, "bookmarked" | "is_read">;
type Entry = Flags & { card?: EventCard };
const prefix = "aihot.reading.v1:";
const empty = new Map<string, Entry>();
let snapshot: Map<string, Entry> | undefined;

function read() {
  if (!PUBLIC_SITE) return empty;
  if (snapshot) return snapshot;
  snapshot = new Map();
  try {
    for (const key of Object.keys(localStorage)) {
      if (!key.startsWith(prefix)) continue;
      try {
        const entry: Entry = JSON.parse(localStorage.getItem(key) || "null");
        const id = key.slice(prefix.length);
        if (entry?.is_read || entry?.card?.id === id) snapshot.set(id, entry);
      } catch {
        // A single damaged entry must not invalidate other saved events.
      }
    }
  } catch {
    // Browsers can block local storage. Writes report this to the reader.
  }
  return snapshot;
}

const listeners = new Set<() => void>();
function onStorage(e: StorageEvent) {
  if (e.key !== null && !e.key.startsWith(prefix)) return;
  snapshot = undefined;
  listeners.forEach((notify) => notify());
}

function subscribe(notify: () => void) {
  if (!PUBLIC_SITE) return () => {};
  listeners.add(notify);
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(notify);
    if (!listeners.size) {
      window.removeEventListener("storage", onStorage);
      snapshot = undefined;
    }
  };
}

export function useReadingState() {
  return useSyncExternalStore(subscribe, read, () => empty);
}

export function saveReadingState(event: EventCard, patch: Partial<Flags>) {
  const items = read();
  const current = items.get(event.id);
  const bookmarked = patch.bookmarked ?? current?.bookmarked ?? false;
  const is_read = patch.is_read ?? current?.is_read ?? false;
  const key = prefix + event.id;
  const next = new Map(items);
  try {
    if (bookmarked || is_read) {
      // A compact card keeps older bookmarks visible beyond the current feed's time window.
      const card = bookmarked ? { ...event, bookmarked, is_read } : undefined;
      const entry = JSON.stringify({ bookmarked, is_read, card }, (key, value) =>
        ["timeline", "related_discussions", "related_events", "related_repos", "glean_archive", "deep_brief_json"].includes(key)
          ? undefined : value
      );
      localStorage.setItem(key, entry);
      next.set(event.id, JSON.parse(entry));
    } else {
      localStorage.removeItem(key);
      next.delete(event.id);
    }
  } catch {
    window.alert("未能保存阅读状态，请检查浏览器的本地存储权限及剩余空间。");
    return;
  }
  snapshot = next;
  listeners.forEach((notify) => notify());
}
