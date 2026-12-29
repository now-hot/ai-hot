// Shared by the server page and the client feed so the cache key for the
// first page is built in exactly one place.

export const FEED_PAGE_SIZE = 45;

export type FeedTab = "all" | "featured" | "official" | "news" | "repos" | "discourse" | "bookmarked";
export type FeedSort = "heat" | "recent" | "importance";

export interface FeedQuery {
  tab: FeedTab;
  sort: FeedSort;
  page: number;
  category: string;
  hours: number | null;
  q: string;
  entity: string;
  firstPartyOnly: boolean;
}

export const DEFAULT_FEED: FeedQuery = {
  tab: "all", sort: "heat", page: 0, category: "", hours: 48, q: "", entity: "", firstPartyOnly: false,
};

export function buildEventsPath(f: FeedQuery, bookmarkedOnly: boolean): string {
  const params = new URLSearchParams(f.tab === "featured"
    ? { featured: "true", limit: "30", compact: "true" }
    : { sort: f.sort, limit: String(FEED_PAGE_SIZE + 1), compact: "true" });
  if (f.page > 0) params.set("offset", String(FEED_PAGE_SIZE * f.page));
  if (f.category) params.set("category", f.category);
  if (f.hours !== null) params.set("hours", String(f.hours));
  if (f.tab === "news") params.set("content_kind", "news");
  if (f.tab === "discourse") params.set("content_kind", "discourse");
  if (f.tab === "repos") params.set("credibility", "code_verified");
  if (f.tab === "official" || f.firstPartyOnly) params.set("first_party_only", "true");
  if (bookmarkedOnly) params.set("bookmarked_only", "true");
  if (f.q.trim()) params.set("q", f.q.trim());
  if (f.entity) params.set("entity", f.entity);
  return `/api/events?${params}`;
}

const URL_TABS: FeedTab[] = ["all", "featured", "official", "bookmarked"];
const URL_SORTS: FeedSort[] = ["heat", "recent", "importance"];
const URL_HOURS = [24, 48, 168];

function defaultHours(tab: FeedTab) {
  return tab === "bookmarked" ? null : 48;
}

/** Page URL query for the current filters. Defaults are omitted. */
export function feedToSearch(f: FeedQuery): string {
  const p = new URLSearchParams();
  if (f.tab !== "all") p.set("tab", f.tab);
  if (f.sort !== "heat") p.set("sort", f.sort);
  if (f.hours !== defaultHours(f.tab)) p.set("hours", f.hours === null ? "all" : String(f.hours));
  if (f.category) p.set("cat", f.category);
  if (f.firstPartyOnly) p.set("official", "1");
  if (f.entity) p.set("entity", f.entity);
  if (f.q.trim()) p.set("q", f.q.trim());
  return p.toString();
}

/** Filters from a shared link, or null when the link carries only defaults. */
export function feedFromSearch(sp: URLSearchParams): FeedQuery | null {
  const tabParam = sp.get("tab") as FeedTab;
  const tab = URL_TABS.includes(tabParam) ? tabParam : "all";
  const sortParam = sp.get("sort") as FeedSort;
  const rawHours = sp.get("hours");
  const f: FeedQuery = {
    tab,
    sort: URL_SORTS.includes(sortParam) ? sortParam : "heat",
    page: 0,
    category: (sp.get("cat") ?? "").slice(0, 40),
    hours: rawHours === "all" ? null : URL_HOURS.includes(Number(rawHours)) ? Number(rawHours) : defaultHours(tab),
    q: (sp.get("q") ?? "").slice(0, 160),
    entity: (sp.get("entity") ?? "").slice(0, 80),
    firstPartyOnly: sp.get("official") === "1",
  };
  return feedToSearch(f) ? f : null;
}
