import type { EventNote, LinkedPostSummary, OpinionQuote } from "@/lib/types";

const EVENT_NOTES_KEY = "aihot.eventNotes.v1";
const LOCAL_POSTS_KEY = "aihot.posts.v1";
const STUDIO_BUNDLE_KEY = "aihot.studioBundle.v1";
const STUDIO_BUNDLE_FALLBACK_KEY = "aihot.studioBundle.fallback.v1";
const STUDIO_BRIEF_SESSION_PREFIX = "aihot.studio.brief.v1.";
const STUDIO_BRIEF_FALLBACK_KEY = "aihot.studio.briefs.fallback.v1";
const BRIEF_TTL_MS = 86_400_000;
const BUNDLE_TTL_MS = 3_600_000;
const MAX_FALLBACK_BRIEFS = 12;
const MAX_LOCAL_NOTES = 100;

export interface StudioBriefGeneratedDraft {
  title: string;
  contentMd: string;
  platform: string;
  skillSlug: string;
  aiEnhanced?: boolean;
  modelUsed?: string;
}

export interface StudioBriefSnapshot {
  title: string;
  text: string;
  urls: string[];
  missing?: number[];
  count?: number;
  sourceLabel?: string;
  reflection?: string;
  instruction?: string;
  relatedEventIds?: string[];
  generatedDraft?: StudioBriefGeneratedDraft;
  createdAt: number;
  admin: boolean;
}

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
  const payload = JSON.stringify(clean);
  try {
    window.sessionStorage.setItem(STUDIO_BUNDLE_KEY, payload);
  } catch {
    // Ignore sessionStorage failures.
  }
  try {
    window.localStorage.setItem(STUDIO_BUNDLE_FALLBACK_KEY, payload);
  } catch {
    // Ignore localStorage failures.
  }
}

export function clearStudioBundle(): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(STUDIO_BUNDLE_KEY);
  } catch {
    // Ignore sessionStorage failures.
  }
  try {
    window.localStorage.removeItem(STUDIO_BUNDLE_FALLBACK_KEY);
  } catch {
    // Ignore localStorage failures.
  }
}

export function consumeStudioBundle(eventId?: string): StudioMaterialBundle | null {
  if (typeof window === "undefined") return null;
  try {
    let raw = window.sessionStorage.getItem(STUDIO_BUNDLE_KEY);
    let fromFallback = false;
    if (!raw) {
      raw = window.localStorage.getItem(STUDIO_BUNDLE_FALLBACK_KEY);
      fromFallback = true;
    }
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") {
      clearStudioBundle();
      return null;
    }
    const obj = parsed as Record<string, unknown>;
    if (typeof obj.eventId !== "string" || !obj.eventId.trim()) {
      clearStudioBundle();
      return null;
    }
    const createdAt = typeof obj.createdAt === "number" ? obj.createdAt : Date.now();
    if (fromFallback && Date.now() - createdAt > BUNDLE_TTL_MS) {
      clearStudioBundle();
      return null;
    }
    if (eventId && obj.eventId !== eventId) {
      return null;
    }
    clearStudioBundle();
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

export function saveStudioBriefSnapshot(
  input: Omit<StudioBriefSnapshot, "createdAt"> & { createdAt?: number }
): string {
  const key =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `brief-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  if (typeof window === "undefined") return key;
  const snapshot: StudioBriefSnapshot = {
    ...input,
    createdAt: typeof input.createdAt === "number" ? input.createdAt : Date.now(),
  };
  const serialized = JSON.stringify(snapshot);
  try {
    window.sessionStorage.setItem(STUDIO_BRIEF_SESSION_PREFIX + key, serialized);
  } catch {
    // Fall back to localStorage below if sessionStorage fails.
  }
  try {
    const now = Date.now();
    const rawMap = JSON.parse(window.localStorage.getItem(STUDIO_BRIEF_FALLBACK_KEY) || "{}");
    const map: Record<string, StudioBriefSnapshot> =
      rawMap && typeof rawMap === "object" && !Array.isArray(rawMap) ? rawMap : {};
    const validEntries = Object.entries(map)
      .filter(
        ([k, v]) =>
          /^[\w-]{1,80}$/.test(k) &&
          v &&
          typeof v === "object" &&
          typeof v.createdAt === "number" &&
          now - v.createdAt <= BRIEF_TTL_MS
      )
      .sort((a, b) => b[1].createdAt - a[1].createdAt)
      .slice(0, MAX_FALLBACK_BRIEFS - 1);
    const nextMap: Record<string, StudioBriefSnapshot> = Object.fromEntries(validEntries);
    nextMap[key] = snapshot;
    window.localStorage.setItem(STUDIO_BRIEF_FALLBACK_KEY, JSON.stringify(nextMap));
  } catch {
    // Ignore localStorage quota/privacy errors if sessionStorage already succeeded.
  }
  return key;
}

export function readStudioBriefSnapshot(
  key: string,
  expectedAdmin: boolean
): StudioBriefSnapshot | null {
  if (typeof window === "undefined" || !/^[\w-]{1,80}$/.test(key)) return null;
  let candidate: unknown = null;
  try {
    const sessionRaw = window.sessionStorage.getItem(STUDIO_BRIEF_SESSION_PREFIX + key);
    if (sessionRaw) candidate = JSON.parse(sessionRaw);
  } catch {
    candidate = null;
  }
  if (!candidate) {
    try {
      const rawMap = JSON.parse(window.localStorage.getItem(STUDIO_BRIEF_FALLBACK_KEY) || "{}");
      if (rawMap && typeof rawMap === "object" && !Array.isArray(rawMap)) {
        candidate = (rawMap as Record<string, unknown>)[key] ?? null;
      }
    } catch {
      candidate = null;
    }
  }
  if (!candidate || typeof candidate !== "object") return null;
  const snap = candidate as Record<string, unknown>;
  if (
    snap.admin !== expectedAdmin ||
    typeof snap.text !== "string" ||
    typeof snap.title !== "string" ||
    !(snap.title.trim() || snap.text.trim()) ||
    !Array.isArray(snap.urls) ||
    typeof snap.createdAt !== "number" ||
    !Number.isFinite(snap.createdAt) ||
    Date.now() - snap.createdAt > BRIEF_TTL_MS
  ) {
    return null;
  }
  return candidate as StudioBriefSnapshot;
}
