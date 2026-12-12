"use client";

import { useState } from "react";
import { ArrowUpRight, Bookmark, Check, ChevronRight, Flame, Search, X } from "lucide-react";
import { PageLink as Link } from "@/components/PageNavigation";
import { CREDIBILITY_META, PUBLIC_SITE } from "@/lib/api";
import { saveReadingState, useReadingState } from "@/lib/reading";
import type { EntityProfile, EventCard } from "@/lib/types";

const day = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "long", day: "numeric" });
const time = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

function rank(names: string[][]) {
  const counts = new Map<string, number>();
  for (const row of names) {
    for (const name of new Set(row)) counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1]);
}

export function EntityTimeline({ profile }: { profile: EntityProfile }) {
  const [view, setView] = useState("全部");
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("");
  const reading = useReadingState();
  const sources = rank(profile.events.map(event => event.source_names));
  const entities = rank(profile.events.map(event => event.entities_json))
    .filter(([name]) => name.toLowerCase() !== profile.entity.toLowerCase()).slice(0, 6);
  const needle = query.trim().toLowerCase();
  const dates = new Map<string, EventCard[]>();
  for (const event of profile.events) {
    if (view === "已核实" && !["official_confirmed", "code_verified"].includes(event.credibility_status)) continue;
    if (view === "社区" && event.content_kind !== "discourse") continue;
    if (view === "开源" && !event.has_repo_intel && !event.deep_brief_json?.repo_intel?.repo) continue;
    if (source && !event.source_names.includes(source)) continue;
    if (needle && ![event.title, event.title_zh, event.summary, event.summary_zh, ...event.entities_json]
      .some(value => value?.toLowerCase().includes(needle))) continue;
    const date = day.format(new Date(event.last_activity_at));
    if (!dates.has(date)) dates.set(date, []);
    dates.get(date)!.push(event);
  }

  return (
    <div className="grid items-start gap-8 pt-5 lg:grid-cols-[minmax(0,1fr)_270px] xl:gap-14">
      <section className="min-w-0" aria-label="事件时间线">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div role="group" aria-label="筛选事件" className="flex rounded-lg border border-line bg-subtle p-0.5">
            {["全部", "已核实", "社区", "开源"].map(label => (
              <button type="button" key={label} onClick={() => setView(label)} aria-pressed={view === label}
                className="h-[30px] rounded-md px-3 text-[13px] font-medium text-ink-2 hover:text-ink aria-pressed:bg-surface aria-pressed:text-accent-fg aria-pressed:shadow-sm">
                {label}
              </button>
            ))}
          </div>
          <div className="flex w-full gap-2 sm:w-auto">
            <label className="relative min-w-0 flex-1 sm:w-52">
              <Search className="absolute left-3 top-2.5 text-ink-3" size={16} />
              <input type="search" aria-label="搜索档案" placeholder="搜索档案" value={query} onChange={e => setQuery(e.target.value)}
                className="h-9 w-full rounded-lg border border-line bg-surface pl-9 pr-2 text-[13px] text-ink placeholder:text-ink-3" />
            </label>
            <select value={source} onChange={e => setSource(e.target.value)} aria-label="筛选来源"
              className="h-9 max-w-[40%] rounded-lg border border-line bg-surface px-2 text-xs text-ink-2 lg:hidden">
              <option value="">全部来源</option>
              {sources.map(([name]) => <option key={name}>{name}</option>)}
            </select>
          </div>
        </div>
        {source && (
          <button type="button" onClick={() => setSource("")} className="mb-4 inline-flex items-center gap-2 text-xs text-accent-fg">
            {source} <X size={14} />
          </button>
        )}
        {!dates.size && (
          <div role="status" className="py-20 text-center text-sm text-ink-3">
            没有匹配的事件
            <button type="button" className="ml-3 font-medium text-accent-fg" onClick={() => { setQuery(""); setView("全部"); setSource(""); }}>
              清除筛选
            </button>
          </div>
        )}
        {[...dates].map(([date, items]) => (
          <section key={date} className="relative ml-1.5 border-l border-line pl-5 sm:pl-7">
            <h2 className="flex items-center gap-3 text-sm font-semibold text-ink">
              <span className="absolute -left-[5px] h-[9px] w-[9px] rounded-full bg-accent ring-4 ring-canvas" />
              {date}
              <span className="text-xs font-normal tabular-nums text-ink-3">{items.length} 起事件</span>
            </h2>
            <div className="divide-y divide-line pb-4">
              {items.map(event => {
                const cred = CREDIBILITY_META[event.credibility_status] ?? CREDIBILITY_META.unverified;
                const flags = reading.get(event.id);
                const title = event.title_zh || event.title;
                const summary = event.summary_zh || event.summary;
                return (
                  <article key={event.id} className="py-3 [overflow-wrap:anywhere]">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
                      <time className="tabular-nums" dateTime={event.last_activity_at}>{time.format(new Date(event.last_activity_at))}</time>
                      <span className="inline-flex items-center gap-1.5">
                        <span className={`h-1.5 w-1.5 rounded-full ${cred.dotClass}`} />{cred.label}
                      </span>
                      <span className="min-w-0 flex-1 truncate">{event.source_names.join(" · ")}</span>
                      {PUBLIC_SITE && (
                        <div className="flex shrink-0">
                          <button type="button" title={flags?.bookmarked ? "取消收藏" : "收藏"} aria-pressed={!!flags?.bookmarked}
                            className="tool-button h-8 w-8 aria-pressed:text-accent-fg"
                            onClick={() => saveReadingState(event, { bookmarked: !flags?.bookmarked })}>
                            <Bookmark size={15} className={flags?.bookmarked ? "fill-current" : ""} />
                          </button>
                          <button type="button" title={flags?.is_read ? "标为未读" : "标为已读"} aria-pressed={!!flags?.is_read}
                            className="tool-button h-8 w-8 aria-pressed:bg-accent-soft aria-pressed:text-accent-fg"
                            onClick={() => saveReadingState(event, { is_read: !flags?.is_read })}>
                            <Check size={16} />
                          </button>
                        </div>
                      )}
                    </div>
                    <Link href={`/events/${event.id}`} className="group block py-1.5">
                      <h3 className={`font-semibold leading-6 group-hover:text-accent-fg ${flags?.is_read ? "text-ink-3" : "text-ink"}`}>{title}</h3>
                      {summary && summary !== title && <p className="mt-1 line-clamp-2 text-sm leading-6 text-ink-2">{summary}</p>}
                    </Link>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 py-1 text-xs text-ink-3">
                      <span className="inline-flex items-center gap-1 tabular-nums" title="热度"><Flame size={13} className="text-amber-600 dark:text-amber-400" />{Math.round(event.heat_score)}</span>
                      {event.entities_json.filter(name => name !== profile.entity).slice(0, 3).map(name => (
                        <Link key={name} href={`/entities/${encodeURIComponent(name)}`} className="hover:text-accent-fg">#{name}</Link>
                      ))}
                      {event.primary_url && <a href={event.primary_url} target="_blank" rel="noreferrer"
                        className="ml-auto inline-flex items-center gap-1 hover:text-accent-fg">原文 <ArrowUpRight size={13} /></a>}
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        ))}
      </section>
      <aside className="min-w-0 space-y-6 lg:sticky lg:top-24">
        <section className="hidden lg:block">
          <h2 className="mb-3 flex items-center justify-between text-sm font-semibold text-ink">
            报道来源 <span className="text-xs font-normal text-ink-3">相关事件</span>
          </h2>
          <div className="max-h-72 overflow-auto pr-2">
            {sources.map(([name, count]) => (
              <button type="button" key={name} aria-pressed={source === name} onClick={() => setSource(name === source ? "" : name)}
                className="flex h-9 w-full items-center gap-2 text-left text-[13px] text-ink-2 hover:text-accent-fg aria-pressed:font-semibold aria-pressed:text-accent-fg">
                <span className="min-w-0 flex-1 truncate">{name}</span>
                <span className="h-1.5 w-20 rounded-full bg-subtle">
                  <span className="block h-full rounded-full bg-accent" style={{ width: `${100 * count / sources[0][1]}%` }} />
                </span>
                <span className="w-5 text-right tabular-nums">{count}</span>
              </button>
            ))}
          </div>
        </section>
        {!!entities.length && (
          <section className="border-t border-line pt-5">
            <h2 className="mb-2 flex items-center justify-between text-sm font-semibold text-ink">
              关联实体 <span className="text-xs font-normal text-ink-3">共现次数</span>
            </h2>
            {entities.map(([name, count]) => (
              <Link key={name} href={`/entities/${encodeURIComponent(name)}`} className="flex h-9 items-center gap-2 text-sm text-ink-2 hover:text-accent-fg">
                <span className="flex-1 truncate">{name}</span>
                <span className="text-xs tabular-nums">{count}</span>
                <ChevronRight size={14} />
              </Link>
            ))}
          </section>
        )}
      </aside>
    </div>
  );
}
