import type { EventNote, LinkedPostSummary, OpinionQuote } from "@/lib/types";

const EVENT_NOTES_KEY = "aihot.eventNotes.v1";
const LOCAL_POSTS_KEY = "aihot.posts.v1";
const STUDIO_BUNDLE_KEY = "aihot.studioBundle.v1";
const MAX_LOCAL_NOTES = 100;

export interface StudioMaterialBundle {
  eventId: string;
  eventTitle: string;
  selectedFacts: string[];
  selectedQuotes: OpinionQuote[];
  myReflection: string;
  createdAt: number;
}

export function getOpinionQuoteKey(
  quote: Pick<OpinionQuote, "key" | "author" | "source" | "platform" | "url" | "quote_zh">,
  fallbackIndex?: number
): string {
  if (typeof quote.key === "string" && quote.key.trim()) {
    return quote.key.trim();
  }
  const composite = [
    quote.platform || quote.source || "",
    quote.author || "",
    quote.url || "",
    (quote.quote_zh || "").slice(0, 48),
  ]
    .join("|")
    .trim();
  return composite || `quote-${fallbackIndex ?? 0}`;
}

function sanitizeEventNote(raw: unknown): EventNote | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  if (typeof obj.event_id !== "string" || !obj.event_id.trim()) return null;
  const myReflection = typeof obj.my_reflection === "string" ? obj.my_reflection : "";
  const selectedFactIndices = Array.isArray(obj.selected_fact_indices)
    ? Array.from(
        new Set(
          obj.selected_fact_indices.filter(
            (n): n is number => typeof n === "number" && Number.isInteger(n) && n >= 0
          )
        )
      ).sort((a, b) => a - b)
    : [];
  const selectedQuoteKeys = Array.isArray(obj.selected_quote_keys)
    ? Array.from(
        new Set(
          obj.selected_quote_keys.filter(
            (k): k is string => typeof k === "string" && k.trim().length > 0
          )
        )
      )
    : [];
  const updatedAt =
    typeof obj.updated_at === "string" && obj.updated_at.trim()
      ? obj.updated_at
      : new Date().toISOString();
  return {
    event_id: obj.event_id,
    my_reflection: myReflection,
    selected_fact_indices: selectedFactIndices,
    selected_quote_keys: selectedQuoteKeys,
    updated_at: updatedAt,
  };
}

function readAllLocalEventNotes(): Record<string, EventNote> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(EVENT_NOTES_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const result: Record<string, EventNote> = {};
    for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
      const sanitized = sanitizeEventNote(value);
      if (sanitized) result[sanitized.event_id || key] = sanitized;
    }
    return result;
  } catch {
    return {};
  }
}

export function readLocalEventNote(eventId: string): EventNote | null {
  if (typeof window === "undefined" || !eventId) return null;
  const notes = readAllLocalEventNotes();
  return notes[eventId] ?? null;
}

export function saveLocalEventNote(note: EventNote): void {
  if (typeof window === "undefined") return;
  const clean = sanitizeEventNote({
    ...note,
    updated_at: note.updated_at || new Date().toISOString(),
  });
  if (!clean) return;
  try {
    const all = readAllLocalEventNotes();
    all[clean.event_id] = clean;
    const entries = Object.values(all);
    if (entries.length > MAX_LOCAL_NOTES) {
      entries.sort((a, b) => (Date.parse(b.updated_at) || 0) - (Date.parse(a.updated_at) || 0));
      const trimmed: Record<string, EventNote> = {};
      for (const item of entries.slice(0, MAX_LOCAL_NOTES)) {
        trimmed[item.event_id] = item;
      }
      window.localStorage.setItem(EVENT_NOTES_KEY, JSON.stringify(trimmed));
      return;
    }
    window.localStorage.setItem(EVENT_NOTES_KEY, JSON.stringify(all));
  } catch {
    // Ignore storage quota or privacy-mode failures cleanly.
  }
}

export function deleteLocalEventNote(eventId: string): void {
  if (typeof window === "undefined" || !eventId) return;
  try {
    const all = readAllLocalEventNotes();
    if (!(eventId in all)) return;
    delete all[eventId];
    window.localStorage.setItem(EVENT_NOTES_KEY, JSON.stringify(all));
  } catch {
    // Ignore storage failures.
  }
}

export function readLocalPostsForEvent(eventId: string): LinkedPostSummary[] {
  if (typeof window === "undefined" || !eventId) return [];
  try {
    const raw = window.localStorage.getItem(LOCAL_POSTS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const matched: LinkedPostSummary[] = [];
    for (const item of parsed) {
      if (!item || typeof item !== "object") continue;
      const post = item as Record<string, unknown>;
      if (
        typeof post.id !== "string" ||
        !Array.isArray(post.source_event_ids_json) ||
        !post.source_event_ids_json.includes(eventId)
      ) {
        continue;
      }
      matched.push({
        id: post.id,
        title: typeof post.title === "string" ? post.title : "",
        platform: typeof post.platform === "string" ? post.platform : "custom",
        skill_name: typeof post.skill_name === "string" ? post.skill_name : "",
        status: typeof post.status === "string" ? post.status : "draft",
        updated_at:
          typeof post.updated_at === "string"
            ? post.updated_at
            : typeof post.created_at === "string"
              ? post.created_at
              : "",
      });
    }
    matched.sort((a, b) => (Date.parse(b.updated_at) || 0) - (Date.parse(a.updated_at) || 0));
    return matched;
  } catch {
    return [];
  }
}

function sanitizeOpinionQuote(raw: unknown): OpinionQuote | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const quoteZh = typeof obj.quote_zh === "string" ? obj.quote_zh.trim() : "";
  const quoteEn = typeof obj.quote_en === "string" ? obj.quote_en.trim() : undefined;
  if (!quoteZh && !quoteEn) return null;
  return {
    key: typeof obj.key === "string" ? obj.key : undefined,
    stance: typeof obj.stance === "string" && obj.stance.trim() ? obj.stance : "社区观点",
    author: typeof obj.author === "string" && obj.author.trim() ? obj.author : "匿名读者",
    source: typeof obj.source === "string" ? obj.source : "",
    platform: typeof obj.platform === "string" ? obj.platform : undefined,
    quote_zh: quoteZh || quoteEn || "",
    quote_en: quoteEn || undefined,
    url: typeof obj.url === "string" ? obj.url : "",
    points: typeof obj.points === "number" ? obj.points : null,
    replies: typeof obj.replies === "number" ? obj.replies : undefined,
  };
}

export function writeStudioBundle(bundle: StudioMaterialBundle): void {
  if (typeof window === "undefined") return;
  try {
    const clean: StudioMaterialBundle = {
      eventId: bundle.eventId,
      eventTitle: bundle.eventTitle || "",
      selectedFacts: (bundle.selectedFacts || []).map((f) => f.trim()).filter(Boolean),
      selectedQuotes: (bundle.selectedQuotes || [])
        .map(sanitizeOpinionQuote)
        .filter((q): q is OpinionQuote => q !== null),
      myReflection: (bundle.myReflection || "").trim(),
      createdAt: typeof bundle.createdAt === "number" ? bundle.createdAt : Date.now(),
    };
    window.sessionStorage.setItem(STUDIO_BUNDLE_KEY, JSON.stringify(clean));
  } catch {
    // Ignore sessionStorage failures.
  }
}

export function clearStudioBundle(): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(STUDIO_BUNDLE_KEY);
  } catch {
    // Ignore sessionStorage failures.
  }
}

export function consumeStudioBundle(eventId?: string): StudioMaterialBundle | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(STUDIO_BUNDLE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") {
      window.sessionStorage.removeItem(STUDIO_BUNDLE_KEY);
      return null;
    }
    const obj = parsed as Record<string, unknown>;
    if (typeof obj.eventId !== "string" || !obj.eventId.trim()) {
      window.sessionStorage.removeItem(STUDIO_BUNDLE_KEY);
      return null;
    }
    if (eventId && obj.eventId !== eventId) {
      return null;
    }
    window.sessionStorage.removeItem(STUDIO_BUNDLE_KEY);
    const selectedFacts = Array.isArray(obj.selectedFacts)
      ? obj.selectedFacts.filter((f): f is string => typeof f === "string" && f.trim().length > 0)
      : [];
    const selectedQuotes = Array.isArray(obj.selectedQuotes)
      ? obj.selectedQuotes
          .map(sanitizeOpinionQuote)
          .filter((q): q is OpinionQuote => q !== null)
      : [];
    const myReflection = typeof obj.myReflection === "string" ? obj.myReflection : "";
    const eventTitle = typeof obj.eventTitle === "string" ? obj.eventTitle : "";
    const createdAt = typeof obj.createdAt === "number" ? obj.createdAt : Date.now();
    return {
      eventId: obj.eventId,
      eventTitle,
      selectedFacts,
      selectedQuotes,
      myReflection,
      createdAt,
    };
  } catch {
    return null;
  }
}
