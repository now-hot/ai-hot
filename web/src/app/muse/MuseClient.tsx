"use client";

import { useEffect, useRef, useState, type CSSProperties } from "react";
import { useSearchParams } from "next/navigation";
import dynamic from "next/dynamic";
import {
  ArrowRight, ArrowUpRight, ArrowUpDown, Bell, BookOpen, Bookmark, Boxes, ChevronRight,
  CalendarDays, CircleAlert, Film, FolderGit2, Globe2, History, Inbox, Layers, ListChecks, MessageCircle, Music,
  Network, Newspaper, PanelsTopLeft, Plus, Puzzle, RefreshCw, Rss, Search, Send, ShieldCheck,
  Star, Ticket, UsersRound, Workflow, Wrench, X, type LucideIcon,
} from "lucide-react";
import { PageLink } from "@/components/PageNavigation";
import { PUBLIC_SITE } from "@/lib/api";
import { dateLabel, expiry, museRequest, outside, provenance, type Kind, type MuseCatalog, type Resource } from "./catalog";
import { Details, Panel, SubmitForm, Subscribe } from "./MusePanels";
import s from "./muse.module.css";

const Review = dynamic(() => import("./Review"));
const bookmarksKey = "aihot.muse.saved.v1";
const categories: Record<Kind, [LucideIcon, string]> = {
  bot: [Send, "#1389c8"], connector: [Puzzle, "#395de5"], tool: [Wrench, "#107b74"],
  skill: [Boxes, "#7053bb"], guide: [BookOpen, "#b56424"], workflow: [Workflow, "#167668"],
  invite: [Ticket, "#245ce2"], community: [UsersRound, "#c25739"], news: [Newspaper, "#245ce2"],
};
const glyphs: Record<string, [LucideIcon, string]> = {
  "muse-connect": [MessageCircle, "#177867"], "muse-hub": [PanelsTopLeft, "#334b78"],
  "awesome-connectors": [Network, "#6e49bd"], "muse-learn": [Layers, "#7258bd"],
  "muse-film": [Film, "#b53d65"], "muse-mobile": [Globe2, "#107b74"],
  "muse-privacy": [ShieldCheck, "#136d66"], "muse-telegram": [Send, "#265ec3"],
  "muse-spotify": [Music, "#168145"], "connector-calendly": [CalendarDays, "#2664be"],
  "connector-clickup": [ListChecks, "#7346af"], "connector-asana": [ListChecks, "#cc4254"],
  "connector-airtable": [Layers, "#cf7213"], "connector-linear": [Layers, "#5545b6"],
};
const sorts = { picks: "编辑推荐", fresh: "最近收录", updated: "最近推送", stars: "Stars 最多", growth: "七日增长" };
type Sort = keyof typeof sorts;
type Modal = "submit" | "invite" | "rss" | "review" | null;

function ResourceMark({ item }: { item: Resource }) {
  const [Icon, color] = glyphs[item.id] || categories[item.kind];
  return (
    <div className={s.mark} style={{ "--icon": color } as CSSProperties} aria-hidden="true">
      {item.origin === "official" && item.kind !== "guide" ?
        <svg viewBox="0 0 42 28" width="28" fill="none"><path d="M21 14C16 6 13 3 10 3C5 3 2 13 2 19C2 26 9 27 13 21L20 10C24 4 27 3 30 3C36 3 40 13 40 19C40 26 33 27 29 22L21 12" stroke="currentColor" strokeWidth="4.6" strokeLinecap="round" /></svg>
        : item.id === "tg-bridge" ?
          <svg width="25" viewBox="0 0 24 24" fill="currentColor"><path d="M2 11 21 3Q23 2.4 22.5 5L19.4 20Q19 22 17 21L11.6 17Q10 16 11.5 14.6L18.2 8Q19 7.1 17.8 7.8L8 14.3Q7 15 5.5 14.5L2 13.2Q-.4 12.2 2 11Z"/></svg>
          : <Icon size={23} strokeWidth={1.9} />}
    </div>
  );
}

function Wave() {
  return (
    <svg className={s.wave} viewBox="0 0 780 214" fill="none" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id="muse-ink" x1="0" y1="0" x2="780" y2="50" gradientUnits="userSpaceOnUse">
          <stop stopColor="#4fb8ff" stopOpacity="0" /><stop offset=".27" stopColor="#4198ff" />
          <stop offset=".53" stopColor="#bafaff" /><stop offset=".78" stopColor="#5eacff" /><stop offset="1" stopColor="#7f8aff" />
        </linearGradient>
      </defs>
      <g stroke="url(#muse-ink)" strokeWidth="1.1">
        {Array.from({ length: 42 }, (_, i) =>
          <path key={i} opacity={0.9 - i * 0.012}
            d={`M -40 ${175 + i} C 128 ${175 + i * 4} 196 ${26 - i * 1.85} 302 ${69 - i * 0.55} S 415 ${260 - i * 5.7} 522 ${126 - i * 1.2} S 686 ${-25 + i * 5.4} 820 ${142 - i * 2}`} />
        )}
        {Array.from({ length: 28 }, (_, i) =>
          <path key={i} opacity={0.26 + i * 0.013}
            d={`M -20 ${74 + i * 3} C 164 ${210 - i * 3} 250 ${-50 + i * 3} 396 ${146 + i * 2} S 554 ${-20 + i * 9} 816 ${135 - i * 6}`} />
        )}
      </g>
    </svg>
  );
}

export function MuseClient({ initial }: { initial: MuseCatalog | null }) {
  const params = useSearchParams();
  const [data, setData] = useState(initial);
  const [now, setNow] = useState(Date.parse(initial?.now || "") || 0);
  const [saved, setSaved] = useState<string[]>([]);
  const [storageWarning, setStorageWarning] = useState(false);
  const [modal, setModal] = useState<Modal>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  const [size, setSize] = useState(18);
  const searchBox = useRef<HTMLInputElement>(null);
  const catalogRef = useRef<HTMLElement>(null);
  const kind = params.get("kind") || "";
  const query = params.get("q") || "";
  const sort = Object.hasOwn(sorts, params.get("sort") || "") ? params.get("sort") as Sort : "picks";
  const scope = params.get("scope") || "";
  const onlySaved = params.get("saved") === "1";
  const itemId = params.get("item");

  useEffect(() => {
    setReady(true);
    function readSaved() {
      try {
        const ids: unknown = JSON.parse(localStorage.getItem(bookmarksKey) || "[]");
        if (Array.isArray(ids)) setSaved(ids.filter(x => typeof x === "string"));
      } catch { setStorageWarning(true); }
    }
    readSaved();
    window.addEventListener("storage", readSaved);
    return () => window.removeEventListener("storage", readSaved);
  }, []);
  useEffect(() => {
    if (!data) return;
    const start = Date.now();
    const tick = () => setNow(Date.parse(data.now) + Date.now() - start);
    tick();
    const timer = setInterval(tick, 15000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [data]);

  function change(values: Record<string, string>, push = false) {
    const url = new URL(window.location.href);
    Object.entries(values).forEach(([key, value]) => {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    });
    if (push) window.history.pushState(null, "", url);
    else window.history.replaceState(null, "", url);
    if (!("item" in values)) setSize(18);
  }

  function toggle(id: string) {
    const next = saved.includes(id) ? saved.filter(x => x !== id) : [...saved, id];
    setSaved(next);
    try { localStorage.setItem(bookmarksKey, JSON.stringify(next)); }
    catch { setStorageWarning(true); }
  }

  async function reload() {
    setLoading(true);
    setFailed(false);
    try { setData(await museRequest<MuseCatalog>("")); }
    catch { setFailed(true); }
    finally { setLoading(false); }
  }

  if (!data) return (
    <div className="page-panel space-y-4 px-5 py-20 text-center">
      <h1 className="section-title justify-center">Muse 生态导航</h1>
      <p role="alert">暂时无法加载资源，请检查服务后重试。</p>
      <button className={s.outline} disabled={loading} onClick={reload}>重新加载</button>
      <a className="ml-3 text-sm text-accent-fg" {...outside} href="https://muse.ai/join">官方注册入口 ↗</a>
    </div>
  );

  const { items, kinds } = data;
  const live = items.filter(x => !x.expires_at || Date.parse(x.expires_at) > now);
  const details = live.find(x => x.id === itemId);
  const invites = live.filter(x => x.kind === "invite");
  const news = [
    ...live.filter(x => x.kind === "news").map(x => ({ id: x.id, title: x.title, time: x.published_at!, event: false })),
    ...data.events.map(x => ({ ...x, event: true })),
  ].sort((a, b) => Date.parse(b.time) - Date.parse(a.time)).slice(0, 5);
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const githubOnly = scope === "github" || ["growth", "stars", "updated"].includes(sort);
  const shown = live.filter(x => {
    if (kind && x.kind !== kind) return false;
    if (onlySaved && !saved.includes(x.id)) return false;
    if (githubOnly && !x.repo) return false;
    if (scope && scope !== "github" && x.origin !== scope) return false;
    const aliases = x.kind === "bot" ? "tgbot 电报 机器人 tg机器人 Telegram机器人" : x.kind === "invite" ? "邀请码 邀请码分享" : "";
    const haystack = [x.title, x.summary, x.url, kinds[x.kind], aliases, provenance[x.origin], ...x.tags].join(" ").toLowerCase();
    return words.every(w => haystack.includes(w));
  });
  if (sort === "fresh") shown.sort((a, b) => Date.parse(b.published_at!) - Date.parse(a.published_at!));
  if (sort === "updated") shown.sort((a, b) => (Date.parse(b.pushed_at!) || 0) - (Date.parse(a.pushed_at!) || 0));
  if (sort === "stars" || sort === "growth") shown.sort((a, b) => (b[sort] ?? -Infinity) - (a[sort] ?? -Infinity));

  function open(id: string) { change({ item: id }, true); }
  function reset(category = "") {
    change({ kind: category, saved: "", q: "", scope: "", sort: "" });
  }
  function jump(category: string) {
    reset(category);
    catalogRef.current?.scrollIntoView({ block: "start" });
  }
  const close = () => setModal(null);
  const closeDetails = () => change({ item: "" });
  const tabs = ["", "connector", "bot", "tool", "skill", "workflow", "guide", "community", "news", "invite"];
  return (
    <div className={s.hub}>
      <section className={s.hero} aria-labelledby="muse-title">
        <Wave />
        <div className={s.intro}>
          <div className="flex items-center gap-4">
            <h1 id="muse-title"><span>Muse</span> 生态导航</h1>
            <a href="https://muse.ai/" className={s.official} {...outside}>访问官网 <ArrowUpRight size={14}/></a>
          </div>
          <p>探索 Meta Muse 连接器、机器人与实用工具</p>
          <div className={s.search}>
            <Search size={19} />
            <input type="search" aria-label="搜索 Muse 资源" ref={searchBox} value={query} maxLength={80}
              onChange={e => change({ q: e.target.value })} placeholder="搜索名称、平台或用途…" />
            {query && <button aria-label="清空搜索" onClick={() => { change({ q: "" }); searchBox.current?.focus(); }}><X size={16} /></button>}
          </div>
        </div>
      </section>

      <div className={s.main}>
        <section className="min-w-0" ref={catalogRef} aria-label="资源目录">
          <div className={s.heading}>
            <h2>资源目录 <span aria-live="polite">{shown.length}</span></h2>
            <div className="flex flex-wrap items-center gap-2">
              <button className={s.outline} aria-pressed={onlySaved} onClick={() => change({ saved: onlySaved ? "" : "1" })}>
                <Bookmark size={15} fill={onlySaved ? "currentColor" : "none"} />收藏{saved.length > 0 && ` ${live.filter(x => saved.includes(x.id)).length}`}
              </button>
              <button className={s.outline} onClick={() => setModal("rss")}><Rss size={14} />订阅</button>
              <button className={s.primary} onClick={() => setModal(kind === "invite" ? "invite" : "submit")}><Plus size={16} />投稿</button>
              {!PUBLIC_SITE && <button className={s.outline} onClick={() => setModal("review")}><Inbox size={15} />审核</button>}
            </div>
          </div>

          <div className={s.tabs} role="group" aria-label="资源分类">
            {tabs.map(k => (
              <button key={k} aria-pressed={kind === k} onClick={() => change({ kind: k, scope: "", sort: "" })}>
                {k === "" ? "全部" : k === "invite" ? "邀请码" : kinds[k as Kind]}
              </button>
            ))}
          </div>

          <div className={s.filters}>
            <select aria-label="来源" value={githubOnly ? "github" : scope} onChange={e => change({ scope: e.target.value, sort: "" })}>
              <option value="">全部来源</option>
              {Object.entries(provenance).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              <option value="github">GitHub 项目</option>
            </select>
            <span className="ml-auto inline-flex items-center gap-1.5">
              <ArrowUpDown size={14} />
              <select aria-label="排序" value={sort} onChange={e => change({ sort: e.target.value,
                scope: ["growth", "stars", "updated"].includes(e.target.value) ? "github" : scope })}>
                {Object.entries(sorts).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
              </select>
            </span>
            <button aria-label="刷新资源" title="刷新资源" className="p-1" disabled={loading} onClick={reload}><RefreshCw size={14} className={loading ? "animate-spin" : ""} /></button>
          </div>
          {storageWarning && <p className={s.notice}>浏览器存储不可用，收藏仅在本页生效。</p>}
          {failed && <p role="alert" className={s.notice}>刷新失败，正在显示上次加载的资源。</p>}
          {sort === "growth" && <p className={s.notice}>按相隔 7 天的 GitHub 星数快照计算。缺少基准的项目显示“样本不足”。</p>}
          {kind === "invite" && <div className={s.notice}>
            <p>先从官方入口确认是否需要邀请码。若页面提示需要邀请，可查阅社区原帖，名额以分享者的最新回复为准。</p>
            <div className="mt-3 flex flex-wrap items-center gap-3 text-accent-fg">
              <a href="https://muse.ai/join" {...outside} className={s.outline}>官方注册 <ArrowUpRight size={13} /></a>
              <a href="https://x.com/search?q=%22muse.ai%22%20%E9%82%80%E8%AF%B7%E7%A0%81&amp;f=live" {...outside}>在 X 查找分享 ↗</a>
              <a href="https://www.reddit.com/search/?q=%22muse.ai%22%20invite&amp;sort=new" {...outside}>在 Reddit 查找 ↗</a>
            </div>
          </div>}

          <div className={s.grid}>
            {shown.slice(0, size).map(item => {
              const selected = saved.includes(item.id);
              return (
                <article className={s.card} key={item.id}>
                  <div className="flex items-start gap-3">
                    <ResourceMark item={item} />
                    <div className="min-w-0 flex-1 self-center">
                      <h3><button onClick={() => open(item.id)} className={s.title}>{item.title}</button></h3>
                      <div className={s.meta}>{provenance[item.origin]}<span>·</span>{item.kind === "community" ? "资源合集" : kinds[item.kind]}</div>
                    </div>
                    <button className={s.save} aria-label={(selected ? "取消收藏 " : "收藏 ") + item.title} aria-pressed={selected} onClick={() => toggle(item.id)}>
                      <Bookmark size={17} fill={selected ? "currentColor" : "none"} />
                    </button>
                  </div>
                  <p>{item.summary}</p>
                  <div className={s.foot}>
                    {item.archived ? <span className="text-amber-700 dark:text-amber-400">已归档</span>
                      : item.expires_at ? <span>{expiry(item.expires_at)}</span>
                      : sort === "growth" ? <span>{item.growth === null ? "样本不足" : `${item.growth > 0 ? "+" : ""}${item.growth} Stars`}</span>
                      : sort === "updated" && item.pushed_at ? <span className="inline-flex items-center gap-1"><History size={13} />{dateLabel(item.pushed_at)}</span>
                      : item.stars !== null ? <span className="inline-flex items-center gap-1" title={item.checked_at ? "采集于 " + dateLabel(item.checked_at) : undefined}>
                        <Star size={14} /> {item.stars}
                      </span> : null}
                    {item.tags.slice(0, item.stars === null ? 2 : 1).map(tag => <span key={tag} className={s.chip}>{tag}</span>)}
                    {item.kind !== "workflow" && item.kind !== "invite" ?
                      <a className={s.visit} {...outside} href={item.url} aria-label={"前往 " + item.title}>{item.repo ? "GitHub" : "访问"}<ArrowUpRight size={14}/></a>
                      : <button className={s.visit} onClick={() => open(item.id)}>{item.kind === "workflow" ? "查看任务" : "查看原帖"} <ArrowRight size={14}/></button>}
                  </div>
                </article>
              );
            })}
          </div>
          {!shown.length && (
            <div className={s.empty}>
              <CircleAlert size={22} />
              <p>{!invites.length && kind === "invite" ? "暂无审核通过且未过期的邀请。" : onlySaved ? "没有符合条件的收藏。" : "没有匹配的资源。"}</p>
              <div className="flex flex-wrap justify-center gap-2">
                {kind === "invite" && <button className={s.primary} onClick={() => setModal("rss")}><Bell size={14}/>订阅邀请</button>}
                <button className={s.outline} onClick={() => reset()}>查看全部资源</button>
              </div>
            </div>
          )}
          {shown.length > size && <button className={s.more} onClick={() => setSize(n => n + 18)}>显示更多 · 还剩 {shown.length - size} 条</button>}
        </section>

        <aside className={s.rail} aria-label="Muse 速览">
          <section className={s.invite}>
            <h2><Ticket size={20} /> 邀请与注册</h2>
            <p>是否需要邀请码，以所在地区的官方注册页面为准。</p>
            <a className={s.officialJoin} href="https://muse.ai/join" {...outside}>前往官方注册 <ArrowUpRight size={15}/></a>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <button onClick={() => jump("invite")}>公开邀请 · {invites.length}</button>
              <button onClick={() => setModal("invite")}><Plus size={14}/>分享邀请</button>
            </div>
          </section>
          <section className={s.side}>
            <h2><FolderGit2 size={18}/> 开源排行 <button aria-label="查看开源排行" className={s.smallLink} onClick={() => {
              change({ kind: "", q: "", saved: "", scope: "github", sort: "stars" });
              catalogRef.current?.scrollIntoView({ block: "start" });
            }}>全部 <ChevronRight size={13}/></button></h2>
            {live.filter(x => x.stars !== null && !x.archived).sort((a,b) => b.stars! - a.stars!).slice(0, 5).map((x, i) => (
              <button key={x.id} className={s.rank} onClick={() => open(x.id)}>
                <span>{i + 1}</span><span>{x.title}</span><small><Star size={12}/>{x.stars}</small>
              </button>
            ))}
            {!live.some(x => x.stars !== null && !x.archived) && <p>暂无公开星数。</p>}
          </section>
          <section className={s.side}>
            <h2><Newspaper size={18} /> 最新动态 <a className={s.smallLink} {...outside} href="https://muse.ai/blog">官方博客 <ArrowUpRight size={13}/></a></h2>
            {news.map(n => {
              const content = <><time dateTime={n.time}>{dateLabel(n.time)}</time><span>{n.title}</span></>;
              return n.event ? <PageLink className={s.news} key={n.id} href={"/events/" + n.id}>{content}</PageLink>
                : <button className={s.news} key={n.id} onClick={() => open(n.id)}>{content}</button>;
            })}
            {!news.length && <p>暂无最新动态。</p>}
          </section>
          <p className="px-1 text-xs leading-5 text-ink-3">AI HOT 独立整理，与 Meta 无隶属关系。社区项目请先核实权限，收藏保存在当前浏览器。</p>
        </aside>
      </div>
      {modal === "rss" && <Subscribe data={data} initialKind={kind} close={close} />}
      {(modal === "submit" || modal === "invite") && <SubmitForm data={data} initialKind={modal === "invite" ? "invite" : Object.hasOwn(kinds, kind) ? kind as Kind : "tool"} close={close} />}
      {modal === "review" && !PUBLIC_SITE && <Review data={data} close={close} refresh={reload} />}
      {ready && itemId && (details ?
        <Details key={details.id} row={details} data={data} close={closeDetails} saved={saved.includes(details.id)} toggle={() => toggle(details.id)} /> :
        <Panel title="资源不可用" close={closeDetails}><p>该资源不存在、已过期或已下架。</p></Panel>)}
    </div>
  );
}
