"use client";

import { apiFetch, PUBLIC_SITE } from "@/lib/api";

interface CacheEntry<T> {
  data: T;
  fetchedAt: number;
}

const MAX_ENTRIES = 180;
const store = new Map<string, CacheEntry<unknown>>();
const inflight = new Map<string, Promise<unknown>>();

function setEntry<T>(key: string, data: T): void {
  if (store.has(key)) store.delete(key);
  store.set(key, { data, fetchedAt: Date.now() });
  while (store.size > MAX_ENTRIES) {
    const oldest = store.keys().next().value;
    if (oldest !== undefined) store.delete(oldest);
    else break;
  }
}

export function getCachedJson<T>(path: string, maxAgeMs = 120_000): T | undefined {
  const hit = store.get(path);
  if (!hit) return undefined;
  if (Date.now() - hit.fetchedAt > maxAgeMs) {
    store.delete(path);
    return undefined;
  }
  return hit.data as T;
}

export function seedCachedJson<T>(path: string, data: T): void {
  setEntry(path, data);
}

export function clearClientCache(prefix?: string): void {
  if (!prefix) {
    store.clear();
    return;
  }
  for (const key of Array.from(store.keys())) {
    if (key.startsWith(prefix)) store.delete(key);
  }
}

function awaitWithSignal<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise;
  return new Promise<T>((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const onAbort = () => reject(new DOMException("Aborted", "AbortError"));
    signal.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (val) => {
        signal.removeEventListener("abort", onAbort);
        resolve(val);
      },
      (err) => {
        signal.removeEventListener("abort", onAbort);
        reject(err);
      }
    );
  });
}

/**
 * Fetch JSON with in-flight deduplication and short-lived in-memory SWR cache.
 * On PUBLIC_SITE, allows browser HTTP cache + ETag 304 instead of forcing `no-store`.
 */
export async function fetchJsonCached<T>(
  path: string,
  options?: {
    freshMs?: number;
    force?: boolean;
    signal?: AbortSignal;
  }
): Promise<T> {
  const freshMs = options?.freshMs ?? 15_000;
  const force = Boolean(options?.force);

  if (!force) {
    const cached = getCachedJson<T>(path, freshMs);
    if (cached !== undefined) return cached;
  }

  if (force) {
    const res = await apiFetch(path, {
      cache: "no-store",
      signal: options?.signal,
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = (await res.json()) as T;
    setEntry(path, data);
    return data;
  }

  let shared = inflight.get(path) as Promise<T> | undefined;
  if (!shared) {
    shared = (async () => {
      const res = await apiFetch(path, {
        cache: PUBLIC_SITE ? "default" : "no-store",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as T;
      setEntry(path, data);
      return data;
    })();
    inflight.set(path, shared);
    shared.finally(() => {
      if (inflight.get(path) === shared) inflight.delete(path);
    });
    // Prevent unhandled rejection when all callers abort early
    shared.catch(() => {});
  }

  return await awaitWithSignal(shared, options?.signal);
}

/** Fire-and-forget hover/idle prefetch into client SWR cache (max 1 in-flight per URL). */
export function prefetchJson(path: string, freshMs = 30_000): void {
  if (typeof window === "undefined") return;
  if (getCachedJson(path, freshMs) !== undefined || inflight.has(path)) return;
  void fetchJsonCached(path, { freshMs }).catch(() => {});
}
