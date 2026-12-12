"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Copy,
  Flame,
  GitBranch,
  GitFork,
  MessageSquareText,
  PenTool,
  Search,
  Star,
  Terminal,
} from "lucide-react";
import { apiFetch, formatCompactNumber, formatRelativeTime } from "@/lib/api";
import type { DeepReposResponse } from "@/lib/types";

export function ReposClient({ initialData }: { initialData: DeepReposResponse }) {
  const [data, setData] = useState<DeepReposResponse>(initialData);
  const [kind, setKind] = useState<"all" | "trending" | "release">("all");
  const [language, setLanguage] = useState("");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(false);
  const [copiedRepo, setCopiedRepo] = useState<string | null>(null);

  async function reload(overrides?: { kind?: "all" | "trending" | "release"; language?: string; q?: string }) {
    const nextKind = overrides?.kind ?? kind;
    const nextLang = overrides?.language ?? language;
    const nextQ = overrides?.q ?? q;

    setLoading(true);
    try {
      const params = new URLSearchParams({ kind: nextKind, limit: "50" });
      if (nextLang) params.set("language", nextLang);
      if (nextQ.trim()) params.set("q", nextQ.trim());
      const res = await apiFetch(`/api/repos?${params.toString()}`, { cache: "no-store" });
      if (res.ok) setData(await res.json());
    } finally {
      setLoading(false);
    }
  }

  function copyCmd(repo: string, cmd: string) {
    navigator.clipboard?.writeText(cmd);
    setCopiedRepo(repo);
    setTimeout(() => setCopiedRepo(null), 1500);
  }

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-teal-700 dark:text-teal-300">
              <GitBranch className="h-4 w-4" />
              GITHUB AI OPEN-SOURCE INTELLIGENCE
            </div>
            <h1 className="font-editorial mt-1 text-2xl font-bold text-ink">
              GitHub AI 开源项目深度拆解库
            </h1>
            <p className="mt-1 text-xs leading-relaxed text-ink-2">
              自动深度解析 GitHub Trending 与主流 AI 编程/推理引擎仓库的 README 核心能力、实质版本改动、安装命令，并双向关联站内新闻与社区热评
            </p>
          </div>

          <div className="flex rounded-xl border border-line bg-subtle p-0.5 text-xs">
            {(
              [
                ["all", "全部项目"],
                ["trending", "今日热榜"],
                ["release", "头部版本追踪"],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => {
                  setKind(val);
                  void reload({ kind: val });
                }}
                className={`rounded-lg px-3 py-1.5 font-semibold transition ${
                  kind === val ? "bg-surface text-accent-fg shadow-sm" : "text-ink-3 hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void reload();
            }}
            className="relative min-w-[220px] flex-1"
          >
            <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-ink-3" />
            <input
              type="text"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="搜索仓库名、技术能力、主题标签（回车搜索）..."
              className="w-full rounded-xl border border-line bg-subtle/80 py-2 pl-8 pr-3 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
            />
          </form>

          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => {
                setLanguage("");
                void reload({ language: "" });
              }}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                language === ""
                  ? "border-accent/40 bg-accent-soft text-accent-fg"
                  : "border-line bg-subtle text-ink-2 hover:text-ink"
              }`}
            >
              全部语言 ({data.total})
            </button>
            {data.languages.map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => {
                  setLanguage(lang);
                  void reload({ language: lang });
                }}
                className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                  language === lang
                    ? "border-accent/40 bg-accent-soft text-accent-fg"
                    : "border-line bg-subtle text-ink-2 hover:text-ink"
                }`}
              >
                {lang}
              </button>
            ))}
          </div>
        </div>
      </section>

      {loading ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-60 animate-pulse rounded-2xl border border-line bg-surface" />
          ))}
        </div>
      ) : data.repos.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line-strong bg-surface p-12 text-center text-xs text-ink-3">
          当前筛选条件下暂无开源项目记录。
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {data.repos.map((r) => (
            <article
              key={r.repo}
              className="flex flex-col justify-between rounded-2xl border border-line bg-surface p-5 shadow-card transition hover:border-line-strong hover:shadow-elevated"
            >
              <div>
                {/* Header */}
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-md border px-2 py-0.5 text-[10px] font-bold ${
                          r.kind === "trending"
                            ? "border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300"
                            : "border-teal-600/30 bg-teal-500/10 text-teal-800 dark:text-teal-300"
                        }`}
                      >
                        {r.kind === "trending" ? "GitHub 热榜" : `版本 ${r.latest_tag || "Release"}`}
                      </span>
                      {r.language && (
                        <span className="rounded-md border border-line bg-subtle px-2 py-0.5 text-[10px] font-medium text-ink-2">
                          {r.language}
                        </span>
                      )}
                      <span className="font-mono-num text-[10px] text-ink-3">
                        {formatRelativeTime(r.last_activity_at)}
                      </span>
                    </div>

                    <a
                      href={r.repo_url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono-num mt-2 inline-flex items-center gap-1.5 text-base font-bold text-ink hover:text-accent-fg"
                    >
                      <span>{r.repo}</span>
                      <ArrowUpRight className="h-4 w-4 shrink-0" />
                    </a>
                  </div>

                  <div className="font-mono-num flex shrink-0 items-center gap-2.5 text-xs text-ink-2">
                    {r.stars > 0 && (
                      <span className="inline-flex items-center gap-1">
                        <Star className="h-3.5 w-3.5 text-amber-500" />
                        {formatCompactNumber(r.stars)}
                      </span>
                    )}
                    {r.forks > 0 && (
                      <span className="inline-flex items-center gap-1 text-ink-3">
                        <GitFork className="h-3.5 w-3.5" />
                        {formatCompactNumber(r.forks)}
                      </span>
                    )}
                    {r.stars_today > 0 && (
                      <span className="inline-flex items-center gap-0.5 rounded-md bg-accent-soft px-1.5 py-0.5 text-[11px] font-bold text-accent-fg">
                        <Flame className="h-3 w-3" />+{r.stars_today}/天
                      </span>
                    )}
                  </div>
                </div>

                {/* Chinese Positioning + README Deep Overview */}
                {r.about_zh && (
                  <p className="mt-2.5 text-sm font-medium leading-relaxed text-ink">{r.about_zh}</p>
                )}
                {r.readme_overview_zh && r.readme_overview_zh !== r.about_zh && (
                  <p className="mt-1.5 line-clamp-3 text-xs leading-relaxed text-ink-2">
                    {r.readme_overview_zh}
                  </p>
                )}

                {/* Feature / Release Highlights */}
                {(r.feature_highlights_zh.length > 0 || r.release_highlights_zh.length > 0) && (
                  <div className="mt-3 rounded-xl border border-line bg-subtle/50 p-3">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-teal-800 dark:text-teal-300">
                      {r.feature_highlights_zh.length > 0 ? "README 核心亮点" : "最新版本实质更新"}
                    </div>
                    <ul className="mt-1.5 space-y-1">
                      {(r.feature_highlights_zh.length > 0 ? r.feature_highlights_zh : r.release_highlights_zh)
                        .slice(0, 4)
                        .map((item, i) => (
                          <li key={i} className="flex items-start gap-2 text-xs leading-relaxed text-ink-2">
                            <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-600 dark:bg-teal-400" />
                            <span>{item}</span>
                          </li>
                        ))}
                    </ul>
                  </div>
                )}

                {/* Quickstart Install Command */}
                {r.install_hint && (
                  <div className="mt-3 flex items-center justify-between gap-2 rounded-xl border border-line bg-subtle/70 px-3 py-1.5">
                    <div className="flex items-center gap-2 overflow-x-auto">
                      <Terminal className="h-3.5 w-3.5 shrink-0 text-ink-3" />
                      <code className="font-mono-num whitespace-nowrap text-[11px] text-ink">{r.install_hint}</code>
                    </div>
                    <button
                      type="button"
                      onClick={() => copyCmd(r.repo, r.install_hint)}
                      className="inline-flex shrink-0 items-center gap-1 text-[10px] font-medium text-ink-2 hover:text-ink"
                    >
                      <Copy className="h-3 w-3" />
                      {copiedRepo === r.repo ? "已复制" : "复制"}
                    </button>
                  </div>
                )}

                {/* Linked Community Discussions */}
                {r.related_discussions.length > 0 && (
                  <div className="mt-3 space-y-1 rounded-xl border border-amber-500/25 bg-amber-500/[0.06] p-2.5">
                    <div className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-amber-800 dark:text-amber-300">
                      <MessageSquareText className="h-3 w-3" />
                      社区热议关联
                    </div>
                    {r.related_discussions.map((d) => (
                      <a
                        key={d.id}
                        href={d.url}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center justify-between gap-2 text-xs text-ink hover:text-accent-fg"
                      >
                        <span className="truncate">{d.title_zh}</span>
                        <span className="shrink-0 text-[10px] text-ink-3">{d.source_name} ↗</span>
                      </a>
                    ))}
                  </div>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
                <div className="flex flex-wrap gap-1">
                  {r.topics.slice(0, 4).map((t) => (
                    <span
                      key={t}
                      className="rounded-md border border-line bg-subtle px-1.5 py-0.5 text-[10px] text-ink-3"
                    >
                      {t}
                    </span>
                  ))}
                  {r.topics.length === 0 &&
                    r.entities.slice(0, 3).map((ent) => (
                      <Link
                        key={ent}
                        href={`/entities/${encodeURIComponent(ent)}`}
                        className="rounded-md bg-subtle px-2 py-0.5 text-[10px] font-medium text-ink-2 hover:text-accent-fg"
                      >
                        #{ent}
                      </Link>
                    ))}
                </div>

                <div className="flex items-center gap-3">
                  <Link
                    href={`/studio?event=${encodeURIComponent(r.event_id)}&skill=github-repo-review`}
                    className="inline-flex items-center gap-1 rounded-lg border border-accent/35 bg-accent-soft px-2.5 py-1 text-xs font-semibold text-accent-fg transition hover:bg-accent hover:text-white"
                  >
                    <PenTool className="h-3 w-3" />
                    写开源测评
                  </Link>
                  <Link
                    href={`/events/${r.event_id}`}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-accent-fg hover:underline"
                  >
                    查看深度拆解 →
                  </Link>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
