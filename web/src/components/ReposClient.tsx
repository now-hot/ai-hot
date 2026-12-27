"use client";

import { useEffect, useRef, useState } from "react";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  ArrowRight, ArrowUpRight, Check, ChevronDown, Copy, GitFork, LoaderCircle, PenLine,
  RefreshCw, Search, Star, Tag, Terminal, TrendingUp,
} from "lucide-react";
import { formatCompactNumber, formatRelativeTime } from "@/lib/api";
import { fetchJsonCached, seedCachedJson } from "@/lib/clientCache";
import type { DeepRepoItem, DeepReposResponse } from "@/lib/types";

const languages: Record<string, string> = {
  Python: "#3572a5", TypeScript: "#3178c6", JavaScript: "#e8bc1d", Go: "#00add8",
  Rust: "#ce704c", "C++": "#ec5990", "Jupyter Notebook": "#da5b0b", Java: "#b07219",
};
const kinds = [["all", "全部项目"], ["trending", "热门项目"], ["release", "版本追踪"]] as const;
const columns = "grid grid-cols-[26px_minmax(0,1fr)_20px] items-center gap-x-2 px-3 sm:gap-x-4 sm:px-5 md:grid-cols-[36px_minmax(0,1fr)_100px_78px_96px_20px] lg:grid-cols-[36px_minmax(0,1fr)_135px_90px_84px_106px_24px]";

function RepoDetails({ repo }: { repo: DeepRepoItem }) {
  const [copied, setCopied] = useState<"done" | "error" | null>(null);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(null), 2400);
    return () => clearTimeout(timer);
  }, [copied]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(repo.install_hint);
      setCopied("done");
    } catch {
      setCopied("error");
    }
  }

  return (
    <div className="mb-5 space-y-4 px-4 text-sm leading-7 text-ink-2 [overflow-wrap:anywhere] sm:ml-[42px] sm:px-5 md:ml-[52px] md:pr-14">
      {repo.readme_overview_zh && repo.readme_overview_zh !== repo.about_zh && <p>{repo.readme_overview_zh.replace(/\[[^\]]+\]:\s*https?:\/\/\S+/g, "").trim()}</p>}
      {[
        { title: "项目亮点", items: repo.feature_highlights_zh },
        { title: "版本更新", items: repo.release_highlights_zh },
      ].map(({ title, items }) => items.length > 0 && (
        <div key={title}>
          <h3 className="mb-1 font-semibold text-ink">{title}</h3>
          <ul className="list-disc space-y-1 pl-4 marker:text-accent-fg">
            {items.map((item, index) => <li key={index}>{item}</li>)}
          </ul>
        </div>
      ))}
      {repo.install_hint && (
        <div>
          <div className="flex items-center gap-2 rounded-md bg-subtle px-3 py-1 text-ink">
            <Terminal size={15} className="shrink-0 text-ink-3" />
            <code className="min-w-0 flex-1 whitespace-pre-wrap break-all py-1 text-xs">{repo.install_hint}</code>
            <button type="button" className="tool-button shrink-0" title="复制安装命令" aria-label="复制安装命令" onClick={copy}>
              {copied === "done" ? <Check size={16} className="text-emerald-600" /> : <Copy size={16} />}
            </button>
          </div>
          {copied && <p role="status" className="mt-1 text-xs text-ink-2">{copied === "done" ? "已复制" : "无法访问剪贴板，请手动复制"}</p>}
        </div>
      )}
      {repo.related_discussions.length > 0 && (
        <div className="space-y-1">
          <h3 className="font-semibold text-ink">相关讨论</h3>
          {repo.related_discussions.map(d => (
            <a key={d.id} href={d.url} target="_blank" rel="noreferrer" className="block hover:text-accent-fg">
              {d.title_zh} <span className="text-xs text-ink-3">{d.source_name} <ArrowUpRight size={13} className="inline" /></span>
            </a>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-3">
        <span>{formatRelativeTime(repo.last_activity_at)}</span>
        {repo.topics.map(t => <span key={t}>#{t}</span>)}
        {repo.entities.map(ent => (
          <Link key={ent} href={`/entities/${encodeURIComponent(ent)}`} className="hover:text-accent-fg">#{ent}</Link>
        ))}
      </div>
      <div className="flex flex-wrap gap-4 text-xs font-medium text-accent-fg">
        <Link href={`/events/${repo.event_id}`} className="inline-flex items-center gap-1 hover:underline">深度拆解 <ArrowRight size={14} /></Link>
        <Link href={`/studio?event=${encodeURIComponent(repo.event_id)}&skill=github-repo-review`} className="inline-flex items-center gap-1 hover:underline">
          <PenLine size={14} />写开源测评
        </Link>
        <a href={repo.repo_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:underline">
          GitHub <ArrowUpRight size={14} />
        </a>
      </div>
    </div>
  );
}

export function ReposClient({ initialData }: { initialData: DeepReposResponse | null }) {
  const [data, setData] = useState(initialData);
  const [kind, setKind] = useState<(typeof kinds)[number][0]>("all");
  const [language, setLanguage] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("growth");
  const [open, setOpen] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(!initialData);
  const params = new URLSearchParams({ kind, limit: "100" });
  if (language) params.set("language", language);
  if (q.trim()) params.set("q", q.trim());
  const query = params.toString();
  const loaded = useRef({ query, revision });

  useEffect(() => {
    if (initialData) {
      seedCachedJson(`/api/repos?${loaded.current.query}`, initialData);
    }
  }, []);

  useEffect(() => {
    if (loaded.current.query === query && loaded.current.revision === revision) {
      setLoading(false);
      setFailed(!data);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    const isManualRefresh = loaded.current.query === query && loaded.current.revision !== revision;
    const timer = window.setTimeout(async () => {
      try {
        const next = await fetchJsonCached<DeepReposResponse>(`/api/repos?${query}`, {
          freshMs: 45_000,
          force: isManualRefresh,
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        loaded.current = { query, revision };
        setData(next);
        setOpen(null);
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, query.includes("&q=") ? 240 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, revision, data]);

  const repos = [...(data?.repos ?? [])];
  if (sort === "growth") repos.sort((a, b) => b.stars_today - a.stars_today);
  if (sort === "stars") repos.sort((a, b) => b.stars - a.stars);
  if (sort === "recent") repos.sort((a, b) => Date.parse(b.last_activity_at) - Date.parse(a.last_activity_at));
  const peak = Math.max(1, ...repos.map(r => r.stars_today));
  const filtered = kind !== "all" || !!language || !!q;
  const reset = () => { setQ(""); setKind("all"); setLanguage(""); };

  return (
    <section className="page-panel mobile-sheet overflow-hidden max-sm:-my-3 max-sm:border-t-0">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 pb-3 pt-3.5 sm:px-6 sm:py-5">
        <div className="flex items-baseline gap-4">
          <h1 className="section-title">开源热榜</h1>
          {data && <span className="text-xs tabular-nums text-ink-3">{repos.length < data.total && `已显示 ${repos.length} / `}{data.total} 个项目</span>}
        </div>
        <div role="group" aria-label="项目类型" className="section-tabs w-full sm:w-auto">
          {kinds.map(([value, label]) => (
            <button type="button" key={value} aria-pressed={value === kind} onClick={() => { setKind(value); setLanguage(""); if (value === "release") setSort("recent"); else if (kind === "release") setSort("growth"); }}
              className="flex-1 max-[360px]:px-1">
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 px-4 pb-4 sm:gap-3 sm:px-6 sm:pb-5">
        <label className="relative w-full sm:w-auto sm:min-w-48 sm:flex-1 lg:max-w-md">
          <Search className="pointer-events-none absolute left-3 top-2.5 text-ink-3" size={16} />
          <input type="search" value={q} maxLength={120} onChange={e => setQ(e.target.value)} aria-label="搜索仓库"
            placeholder="搜索仓库、技术或标签" className="h-9 w-full rounded-lg border border-line bg-subtle pl-9 pr-2 text-[13px] placeholder:text-ink-3 focus:bg-surface" />
        </label>
        <select aria-label="编程语言" value={language} onChange={e => setLanguage(e.target.value)}
          className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink-2 sm:max-w-40">
          <option value="">全部语言</option>
          {data?.languages.map(lang => <option key={lang} value={lang}>{lang}</option>)}
        </select>
        <select hidden={kind === "release"} aria-label="项目排序" value={sort} onChange={e => setSort(e.target.value)}
          className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink-2 sm:max-w-32 lg:ml-auto">
          {kind !== "release" && <><option value="growth">日增优先</option><option value="stars">星标总数</option></>}<option value="recent">最近更新</option>
        </select>
        <button type="button" className="tool-button" title="刷新热榜" aria-label="刷新热榜" disabled={loading} onClick={() => setRevision(v => v + 1)}>
          {loading ? <LoaderCircle size={16} className="animate-spin" /> : <RefreshCw size={16} />}
        </button>
      </div>
      {failed && <div className="flex items-center gap-3 px-4 py-3 text-sm text-ink-2 sm:px-6" role="alert">
        {data ? "更新失败，仍显示上次结果。" : "热榜暂时无法加载。"}
        <button type="button" className="text-accent-fg" onClick={() => setRevision(v => v + 1)}>重试</button>
      </div>}
      <div aria-busy={loading}>
        <div className={`${columns} border-y border-line bg-subtle py-2 text-right text-xs text-ink-3`}>
          <span className="text-center">#</span>
          <span className="text-left">仓库</span>
          {kind === "release" ? (
            <span className="hidden md:col-span-3 md:block lg:col-span-4">最近版本与更新时间</span>
          ) : (
            <>
              <span className="hidden text-left lg:block">语言</span>
              <span className="hidden md:block">星标</span>
              <span className="hidden md:block">Fork</span>
              <span className="hidden md:block">{kind === "all" ? "日增 / 更新" : "单日新增星标"}</span>
            </>
          )}
        </div>
        {repos.map((r, index) => {
          const expanded = open === r.repo;
          const versionRow = r.kind === "release" && (kind === "release" || !(r.stars || r.forks || r.stars_today));
          const description = (r.about_zh || r.title_zh)
            .replace(/\[[^\]]+\]:\s*https?:\/\/\S+/g, "")
            .replace(/!\[[^\]]*\]\([^)]+\)/g, "")
            .replace(/\[([^\]]+)\]\(https?:\/\/[^)]+\)/g, "$1")
            .trim();
          const preview = r.kind === "release" && r.release_highlights_zh[0] ? r.release_highlights_zh[0] : description;
          const version = r.kind === "release" && (
            <span className="inline-flex min-w-0 items-center gap-1.5 text-xs font-medium text-accent-fg">
              <Tag size={13} className="shrink-0" />
              <span className="break-all">{r.latest_tag || "版本更新"}</span>
            </span>
          );
          const languageLabel = r.language && (
            <span className="flex min-w-0 items-center gap-1.5 text-xs text-ink-2">
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: languages[r.language] || "rgb(var(--text-3))" }} />
              <span className="truncate">{r.language}</span>
            </span>
          );
          return (
            <article key={r.repo} className="border-b border-line last:border-b-0">
              <button type="button" aria-expanded={expanded} aria-label={`${r.repo} 项目详情`}
                onClick={() => setOpen(expanded ? null : r.repo)}
                className={`${columns} group w-full py-4 text-left tabular-nums transition-colors hover:bg-surface-hover aria-expanded:bg-surface-hover`}>
                <span className={`brand-type text-center text-[15px] ${index < 3 && sort === "growth" ? "text-orange-700 dark:text-orange-300" : "text-ink-3"}`}>
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="min-w-0">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="break-all text-[16px] font-semibold text-ink group-hover:text-accent-fg">
                      <span className="font-normal text-ink-2">{r.repo.slice(0, r.repo.lastIndexOf("/") + 1)}</span>{r.repo.slice(r.repo.lastIndexOf("/") + 1)}
                    </span>
                    {!versionRow && version}
                  </span>
                  <span className={`mt-1 text-[13px] leading-[1.65] text-ink-2 [overflow-wrap:anywhere] ${expanded ? "block" : "line-clamp-2 md:line-clamp-1"}`}>{expanded ? description : preview}</span>
                  <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3 empty:hidden lg:hidden">
                    {versionRow && <span className="inline-flex min-w-0 max-w-full flex-wrap items-center gap-x-3 gap-y-1 md:hidden">{version}<time dateTime={r.last_activity_at}>{formatRelativeTime(r.last_activity_at)}</time></span>}
                    {languageLabel}
                    {r.stars > 0 && <span className="inline-flex items-center gap-1 md:hidden"><Star size={13} />{formatCompactNumber(r.stars)}</span>}
                    {r.forks > 0 && <span className="inline-flex items-center gap-1 md:hidden"><GitFork size={13} />{formatCompactNumber(r.forks)}</span>}
                    {r.stars_today > 0 && <span className="inline-flex items-center gap-1 font-medium text-emerald-700 dark:text-emerald-300 md:hidden"><TrendingUp size={13} />+{r.stars_today}/天</span>}
                  </span>
                </span>
                {versionRow ? (
                  <span className="hidden min-w-0 items-center justify-end gap-6 md:col-span-3 md:flex lg:col-span-4">
                    {languageLabel}
                    {version}
                    <time className="shrink-0 text-xs text-ink-3" dateTime={r.last_activity_at}>{formatRelativeTime(r.last_activity_at)}</time>
                  </span>
                ) : <>
                <span className="hidden lg:block">{languageLabel}</span>
                <span className="hidden items-center justify-end gap-1.5 text-[13px] text-ink-2 md:flex">
                  <Star size={14} className="text-amber-500" />{r.stars ? formatCompactNumber(r.stars) : "−"}
                </span>
                <span className="hidden items-center justify-end gap-1.5 text-[13px] text-ink-2 md:flex">
                  <GitFork size={14} className="text-ink-3" />{r.forks ? formatCompactNumber(r.forks) : "−"}
                </span>
                <span className="hidden text-right text-[13px] font-semibold text-emerald-700 dark:text-emerald-300 md:block">
                  {r.stars_today > 0 ? <>
                    +{r.stars_today.toLocaleString("zh-CN")}
                    <span className="mt-1.5 block h-1 rounded-full bg-line">
                      <span className="block h-full rounded-full bg-emerald-500" style={{ width: `${100 * r.stars_today / peak}%` }} />
                    </span>
                  </> : <span className="text-ink-3">−</span>}
                </span>
                </>}
                <ChevronDown size={16} className={expanded ? "rotate-180 text-accent-fg" : "text-ink-3"} />
              </button>
              {expanded && <RepoDetails repo={r} />}
            </article>
          );
        })}
        {!repos.length && !failed && (
          <div className="py-16 text-center text-sm text-ink-3" role="status">
            {loading ? "正在加载热榜…" : filtered ? "没有符合条件的项目" : "暂无开源项目"}
            {filtered && !loading && <button type="button" onClick={reset} className="ml-3 text-accent-fg">清除筛选</button>}
          </div>
        )}
      </div>
    </section>
  );
}
