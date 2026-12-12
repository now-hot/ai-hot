"use client";

import { useEffect, useRef, useState } from "react";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  ArrowRight, ArrowUpRight, Check, ChevronDown, Copy, GitFork, LoaderCircle, PenLine,
  RefreshCw, Search, Star, Terminal, TrendingUp,
} from "lucide-react";
import { apiFetch, formatCompactNumber, formatRelativeTime } from "@/lib/api";
import type { DeepRepoItem, DeepReposResponse } from "@/lib/types";

const languages: Record<string, string> = {
  Python: "#3572a5", TypeScript: "#3178c6", JavaScript: "#e8bc1d", Go: "#00add8",
  Rust: "#ce704c", "C++": "#ec5990", "Jupyter Notebook": "#da5b0b", Java: "#b07219",
};
const kinds = [["all", "全部项目"], ["trending", "热门项目"], ["release", "版本追踪"]] as const;
const columns = "grid grid-cols-[26px_minmax(0,1fr)_20px] items-center gap-x-2 sm:gap-x-4 md:grid-cols-[36px_minmax(0,1fr)_100px_78px_96px_20px] lg:grid-cols-[36px_minmax(0,1fr)_135px_90px_84px_106px_24px]";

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
    <div className="mb-5 ml-[34px] space-y-4 break-words pr-1 text-[13px] leading-relaxed text-ink-2 sm:ml-[42px] md:ml-[52px] md:pr-8">
      {repo.readme_overview_zh && repo.readme_overview_zh !== repo.about_zh && <p>{repo.readme_overview_zh}</p>}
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
    if (loaded.current.query === query && loaded.current.revision === revision) {
      setLoading(false);
      setFailed(!data);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setFailed(false);
    const timer = window.setTimeout(async () => {
      try {
        const res = await apiFetch(`/api/repos?${query}`, { cache: "no-store", signal: controller.signal });
        if (!res.ok) throw new Error();
        const next: DeepReposResponse = await res.json();
        if (controller.signal.aborted) return;
        loaded.current = { query, revision };
        setData(next);
        setOpen(null);
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, query.includes("&q=") ? 260 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, revision, data]);

  const repos = [...(data?.repos ?? [])];
  if (sort === "stars") repos.sort((a, b) => b.stars - a.stars);
  if (sort === "recent") repos.sort((a, b) => Date.parse(b.last_activity_at) - Date.parse(a.last_activity_at));
  const peak = Math.max(1, ...repos.map(r => r.stars_today));
  const filtered = kind !== "all" || !!language || !!q;
  const reset = () => { setQ(""); setKind("all"); setLanguage(""); };

  return (
    <section>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-baseline gap-4">
          <h1 className="text-2xl font-bold text-ink">开源热榜</h1>
          {data && <span className="text-xs tabular-nums text-ink-3">{repos.length < data.total && `已显示 ${repos.length} / `}{data.total} 个项目</span>}
        </div>
        <div role="group" aria-label="项目类型" className="flex w-full rounded-lg border border-line bg-subtle p-0.5 sm:w-auto">
          {kinds.map(([value, label]) => (
            <button type="button" key={value} aria-pressed={value === kind} onClick={() => { setKind(value); setLanguage(""); }}
              className={`h-[30px] flex-1 whitespace-nowrap rounded-md px-2 text-xs font-medium sm:px-4 ${kind === value ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2 hover:text-ink"}`}>
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-2 sm:gap-3">
        <label className="relative w-full sm:w-auto sm:min-w-48 sm:flex-1 lg:max-w-md">
          <Search className="pointer-events-none absolute left-3 top-2.5 text-ink-3" size={16} />
          <input type="search" value={q} maxLength={120} onChange={e => setQ(e.target.value)} aria-label="搜索仓库"
            placeholder="搜索仓库、技术或标签" className="h-9 w-full rounded-lg border border-line bg-surface pl-9 pr-2 text-[13px] placeholder:text-ink-3" />
        </label>
        <select aria-label="编程语言" value={language} onChange={e => setLanguage(e.target.value)}
          className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-surface px-2 text-xs text-ink-2 sm:max-w-40">
          <option value="">全部语言</option>
          {data?.languages.map(lang => <option key={lang} value={lang}>{lang}</option>)}
        </select>
        <select aria-label="项目排序" value={sort} onChange={e => setSort(e.target.value)}
          className="h-9 min-w-0 flex-1 rounded-lg border border-line bg-surface px-2 text-xs text-ink-2 sm:max-w-32 lg:ml-auto">
          <option value="growth">日增优先</option><option value="stars">星标总数</option><option value="recent">最近更新</option>
        </select>
        <button type="button" className="tool-button" title="刷新热榜" aria-label="刷新热榜" disabled={loading} onClick={() => setRevision(v => v + 1)}>
          {loading ? <LoaderCircle size={16} className="animate-spin" /> : <RefreshCw size={16} />}
        </button>
      </div>
      {failed && <div className="flex items-center gap-3 py-3 text-sm text-ink-2" role="alert">
        {data ? "更新失败，仍显示上次结果。" : "热榜暂时无法加载。"}
        <button type="button" className="text-accent-fg" onClick={() => setRevision(v => v + 1)}>重试</button>
      </div>}
      <div aria-busy={loading}>
        <div className={`${columns} border-y border-line bg-subtle py-2 text-right text-xs text-ink-3`}>
          <span className="text-center">#</span>
          <span className="text-left">仓库</span>
          <span className="hidden text-left lg:block">语言</span>
          <span className="hidden md:block">星标</span>
          <span className="hidden md:block">Fork</span>
          <span className="hidden md:block">单日新增星标</span>
        </div>
        {repos.map((r, index) => {
          const expanded = open === r.repo;
          const languageLabel = r.language && (
            <span className="flex min-w-0 items-center gap-1.5 text-xs text-ink-2">
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: languages[r.language] || "rgb(var(--text-3))" }} />
              <span className="truncate">{r.language}</span>
            </span>
          );
          return (
            <article key={r.repo} className="border-b border-line">
              <button type="button" aria-expanded={expanded} aria-label={`${r.repo} 项目详情`}
                onClick={() => setOpen(expanded ? null : r.repo)}
                className={`${columns} group w-full py-4 text-left tabular-nums transition-colors hover:bg-subtle`}>
                <span className={`text-center text-sm font-semibold ${index < 3 ? "text-accent-fg" : "text-ink-3"}`}>
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span className="min-w-0">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="break-all text-[15px] font-semibold text-ink group-hover:text-accent-fg">
                      <span className="font-normal text-ink-2">{r.repo.slice(0, r.repo.lastIndexOf("/") + 1)}</span>{r.repo.slice(r.repo.lastIndexOf("/") + 1)}
                    </span>
                    {r.kind === "release" && <span className="break-all text-xs font-medium text-emerald-700 dark:text-emerald-300">{r.latest_tag || "版本更新"}</span>}
                  </span>
                  <span className={`mt-1 break-words text-[13px] leading-5 text-ink-2 ${expanded ? "block" : "line-clamp-2 md:line-clamp-1"}`}>{r.about_zh || r.title_zh}</span>
                  <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3 lg:hidden">
                    {languageLabel}
                    {r.stars > 0 && <span className="inline-flex items-center gap-1 md:hidden"><Star size={13} />{formatCompactNumber(r.stars)}</span>}
                    {r.forks > 0 && <span className="inline-flex items-center gap-1 md:hidden"><GitFork size={13} />{formatCompactNumber(r.forks)}</span>}
                    {r.stars_today > 0 && <span className="inline-flex items-center gap-1 font-medium text-emerald-700 dark:text-emerald-300 md:hidden"><TrendingUp size={13} />+{r.stars_today}/天</span>}
                  </span>
                </span>
                <span className="hidden lg:block">{languageLabel || "−"}</span>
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
