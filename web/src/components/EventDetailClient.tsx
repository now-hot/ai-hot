"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowUpRight, BookOpen, History, PenLine, Sparkles } from "lucide-react";
import { fetchJsonCached, seedCachedJson } from "@/lib/clientCache";
import { writeStudioBundle } from "@/lib/eventDraftBundle";
import type { EventDetail } from "@/lib/types";
import { EventReaderPane } from "@/components/EventReaderPane";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import { ShareEventControl } from "@/components/ShareEventControl";

const PROFILE_STORAGE_KEY = "aihot.profile.v1";
const PROFILE_OPTIONS = [
  { id: "news", label: "新闻速览" },
  { id: "creator", label: "创作者选题" },
  { id: "research", label: "研究工程" },
] as const;

type ProfileId = (typeof PROFILE_OPTIONS)[number]["id"];

function readSavedProfile(): ProfileId {
  if (typeof window === "undefined") return "news";
  const raw = window.localStorage.getItem(PROFILE_STORAGE_KEY);
  return raw === "creator" || raw === "research" ? raw : "news";
}

export function EventDetailClient({ initialEvent }: { initialEvent: EventDetail }) {
  const [event, setEvent] = useState<EventDetail>(initialEvent);
  const [profile, setProfile] = useState<ProfileId>("news");
  const [switching, setSwitching] = useState(false);
  const router = useRouter();
  const { push } = usePageNavigation();
  const fromFeed = useSearchParams().get("from") === "feed";
  const hasNetwork = event.entities_json.length || event.related_events?.length || event.related_repos?.length;

  async function loadProfile(nextProfile: ProfileId) {
    setProfile(nextProfile);
    try {
      window.localStorage.setItem(PROFILE_STORAGE_KEY, nextProfile);
    } catch {
      // ignore storage errors
    }
    if (event.profile_view?.profile === nextProfile) return;
    setSwitching(true);
    try {
      const next = await fetchJsonCached<EventDetail>(
        `/api/events/${encodeURIComponent(event.id)}?profile=${encodeURIComponent(nextProfile)}`,
        { freshMs: 30_000 }
      );
      setEvent(next);
    } catch {
      // keep existing event view on transient network failure
    } finally {
      setSwitching(false);
    }
  }

  useEffect(() => {
    seedCachedJson(`/api/events/${encodeURIComponent(initialEvent.id)}?profile=news`, initialEvent);
    const saved = readSavedProfile();
    if (saved !== "news") {
      void loadProfile(saved);
    }
  }, [initialEvent.id]);

  function openCreatorInStudio() {
    const view = event.profile_view;
    writeStudioBundle({
      eventId: event.id,
      eventTitle: event.title_zh || event.title,
      selectedFacts: [
        ...(view?.topic_hook ? [view.topic_hook] : []),
        ...(view?.angles || []),
      ].filter(Boolean),
      selectedQuotes: [],
      myReflection: view?.studio_seed || "",
      createdAt: Date.now(),
    });
    push(`/studio?event=${encodeURIComponent(event.id)}&platform=x_post`);
  }

  const view = event.profile_view;
  const prior = event.prior_context || [];
  const showProfilePanel = profile !== "news" && view && view.profile === profile;

  return (
    <div className={`page-panel mobile-sheet mx-auto px-4 pb-12 max-sm:-my-3 max-sm:border-t-0 sm:px-7 lg:px-9 ${hasNetwork ? "max-w-6xl" : "max-w-[890px]"}`}>
      <div className="sticky top-[101px] z-20 mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface py-2 text-[13px] font-medium text-ink-2 lg:static lg:mb-5 lg:min-h-14">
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

        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="读者档案视角" className="inline-flex rounded-lg border border-line bg-subtle p-0.5 text-xs">
            {PROFILE_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                disabled={switching}
                aria-pressed={profile === opt.id}
                onClick={() => void loadProfile(opt.id)}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  profile === opt.id
                    ? "bg-surface text-accent-fg shadow-sm"
                    : "text-ink-3 hover:text-ink"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <ShareEventControl event={event} />
        </div>
      </div>

      {showProfilePanel && (
        <section className="mb-4 rounded-2xl border border-accent/25 bg-accent-soft/45 p-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold text-ink">
              {profile === "creator" ? <Sparkles className="h-4 w-4 text-accent-fg" /> : <BookOpen className="h-4 w-4 text-accent-fg" />}
              <span>{view.label_zh}</span>
              <span className="text-xs font-normal text-ink-3">· {view.target_audience}</span>
            </div>
            {profile === "creator" && (
              <button
                type="button"
                onClick={openCreatorInStudio}
                className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white hover:brightness-105"
              >
                <PenLine className="h-3.5 w-3.5" />
                带选题进发帖工坊
              </button>
            )}
          </div>

          {profile === "creator" && (
            <div className="mt-3 space-y-2 text-xs leading-relaxed text-ink-2">
              {view.topic_hook && (
                <p>
                  <strong className="text-ink">选题钩子：</strong>
                  {view.topic_hook}
                </p>
              )}
              {view.angles && view.angles.length > 0 && (
                <div>
                  <strong className="text-ink">切入角度：</strong>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {view.angles.map((ang) => (
                      <li key={ang}>{ang}</li>
                    ))}
                  </ul>
                </div>
              )}
              {view.controversy_points && view.controversy_points.length > 0 && (
                <p>
                  <strong className="text-ink">争议讨论点：</strong>
                  {view.controversy_points.join("；")}
                </p>
              )}
            </div>
          )}

          {profile === "research" && (
            <div className="mt-3 space-y-2 text-xs leading-relaxed text-ink-2">
              {view.background && (
                <p>
                  <strong className="text-ink">研究背景：</strong>
                  {view.background}
                </p>
              )}
              {view.technical_details && view.technical_details.length > 0 && (
                <div>
                  <strong className="text-ink">技术细节与硬信号：</strong>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {view.technical_details.map((detail) => (
                      <li key={detail}>{detail}</li>
                    ))}
                  </ul>
                </div>
              )}
              {view.papers_and_repos && view.papers_and_repos.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <strong className="text-ink">关联论文/仓库：</strong>
                  {view.papers_and_repos.map((ref) => (
                    <a
                      key={ref.url}
                      href={ref.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-0.5 text-[11px] font-medium text-accent-fg hover:border-accent"
                    >
                      {ref.label}
                      <ArrowUpRight className="h-3 w-3" />
                    </a>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {prior.length > 0 && (
        <section className="mb-4 rounded-xl border border-line bg-subtle/70 p-3.5 text-xs">
          <div className="mb-2 flex items-center gap-1.5 font-semibold text-ink">
            <History className="h-3.5 w-3.5 text-accent-fg" />
            近 30 天前情脉络（{prior.length}）
          </div>
          <ul className="space-y-1.5">
            {prior.map((item) => {
              const isExternal = Boolean(item.url && /^https?:\/\//i.test(item.url));
              return (
                <li key={item.event_id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-ink-2">
                  <span className="font-mono-num text-[11px] text-ink-3">{item.date}</span>
                  {isExternal ? (
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 font-medium text-ink hover:text-accent-fg hover:underline"
                    >
                      {item.title}
                      <ArrowUpRight className="h-3 w-3" />
                    </a>
                  ) : (
                    <Link
                      href={item.url || `/events/${encodeURIComponent(item.event_id)}`}
                      className="font-medium text-ink hover:text-accent-fg hover:underline"
                    >
                      {item.title}
                    </Link>
                  )}
                  <span className="rounded bg-surface px-1.5 py-0.5 text-[10px] text-ink-3">{item.relation_label}</span>
                  {item.track_slug && item.track_title && (
                    <Link
                      href={`/topics/${encodeURIComponent(item.track_slug)}`}
                      className="rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] text-ink-2 hover:text-accent-fg"
                    >
                      {item.track_title}
                    </Link>
                  )}
                  {item.edition_date && (
                    <Link href={`/digest?view=edition&date=${item.edition_date}`} className="text-[10px] text-accent-fg hover:underline">
                      入选 {item.edition_date} 日报
                    </Link>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      <EventReaderPane key={event.id} event={event} onEventUpdated={setEvent} />
    </div>
  );
}
