"use client";

import { useEffect, useState } from "react";
import {
  ArrowUpRight, BookOpen, Check, Clock3, Code2, Copy, Download, FileText, Flame,
  LoaderCircle, RefreshCw, Rss, Search, Star,
} from "lucide-react";
import { WritingPreview } from "@/components/WritingPreview";
import { CATEGORY_LABELS, PUBLIC_SITE } from "@/lib/api";

const base = "/api/v1/agent";
const views = [
  ["latest", "最新", Clock3], ["featured", "精选", Star], ["hot", "热点", Flame], ["search", "搜索", Search],
  ["brief", "简报", FileText], ["rss.xml", "RSS", Rss],
] as const;
const field = "mt-2 h-10 w-full rounded-lg border border-line-strong bg-surface px-2 text-sm text-ink";
const action = "inline-flex h-10 items-center justify-center gap-2 rounded-lg px-3 text-[13px] font-semibold transition-colors";

function CopyButton({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1800);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      window.prompt("请手动复制", value);
    }
  }

  return (
    <button type="button" className={`${action} bg-accent text-white hover:brightness-95 disabled:opacity-50`}
      onClick={copy} disabled={!value} aria-live="polite">
      {copied ? <Check size={16} /> : <Copy size={16} />}
      <span className="grid"><span className={`col-start-1 row-start-1 ${copied ? "invisible" : ""}`}>{label}</span>
        {copied && <span className="col-start-1 row-start-1">已复制</span>}</span>
    </button>
  );
}

function Preview({ url, rss, raw, expand }: { url: string; rss: boolean; raw: boolean; expand?: () => void }) {
  const [body, setBody] = useState("");
  const [items, setItems] = useState<{title: string; link: string; description: string}[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      const timeout = window.setTimeout(() => controller.abort("timeout"), 15000);
      try {
        const response = await fetch(url, { signal: controller.signal, credentials: "omit", cache: "no-store", redirect: "error" });
        if (!response.ok || !response.headers.get("content-type")?.startsWith(rss ? "application/rss+xml" : "text/markdown")) {
          throw new Error();
        }
        const text = await response.text();
        if (!text.trim()) throw new Error();
        if (rss) {
          const channel = new DOMParser().parseFromString(text, "application/xml").querySelector("rss > channel");
          if (!channel) throw new Error();
          setItems(Array.from(channel.querySelectorAll("item"), (item) => ({
            title: item.querySelector("title")?.textContent || "",
            link: item.querySelector("link")?.textContent || "",
            description: new DOMParser().parseFromString(item.querySelector("description")?.textContent || "", "text/html").body.textContent || "",
          })));
        }
        setBody(text);
      } catch {
        if (controller.signal.reason === "timeout") setError("请求超时，请重试");
        else if (!controller.signal.aborted) setError("暂时无法获取数据，请重试");
      } finally {
        window.clearTimeout(timeout);
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [url, rss]);

  if (error) return <p role="alert" className="text-sm text-ink-2">{error}</p>;
  if (!body) return <p role="status" className="flex items-center gap-2 text-sm text-ink-3">
    <LoaderCircle className="motion-safe:animate-spin" size={16} />正在读取新闻…</p>;
  if (raw) return <pre className="whitespace-pre-wrap text-[13px] leading-6 text-ink-2 [overflow-wrap:anywhere]">{body}</pre>;
  if (rss ? !items.length : body.trimEnd().endsWith("暂无符合条件的新闻事件。")) return (
    <div role="status">
      {rss ? <p className="text-sm text-ink-3">暂无符合条件的新闻事件</p> : <WritingPreview content={body} />}
      {expand && <button type="button" className="mt-4 inline-flex items-center gap-2 text-sm font-medium text-accent-fg hover:underline"
        onClick={expand}><Clock3 size={16} />查看近 7 天</button>}
    </div>
  );
  if (!rss) return <WritingPreview content={body} />;
  return (
    <ol className="divide-y divide-line">
      {items.map(({ title, link, description }, index) => (
        <li key={index} className="py-4 first:pt-0">
          <h3 className="font-semibold">{/^https?:\/\//i.test(link)
            ? <a href={link} target="_blank" rel="noreferrer" className="hover:text-accent-fg">{title}</a>
            : title}</h3>
          <p className="mt-1 text-sm leading-6 text-ink-2">{description}</p>
        </li>
      ))}
    </ol>
  );
}

export default function AgentPage() {
  const [origin, setOrigin] = useState("");
  const [view, setView] = useState<typeof views[number][0]>("latest");
  const [period, setPeriod] = useState("daily");
  const [range, setRange] = useState("24h");
  const [category, setCategory] = useState("");
  const [limit, setLimit] = useState("10");
  const [query, setQuery] = useState("");
  const [raw, setRaw] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => setOrigin(window.location.origin), []);

  const rss = view === "rss.xml";
  const brief = view === "brief";
  const validLimit = Number.isInteger(Number(limit)) && Number(limit) >= 1 && Number(limit) <= 30;
  const params = new URLSearchParams({ window: range, limit: String(Number(limit)) });
  if (category) params.set("category", category);
  if ((rss || view === "search") && query.trim()) params.set("q", query.trim());
  const url = origin && (brief || validLimit) && (view !== "search" || query.trim())
    ? `${origin}${base}/${brief ? period : `${view}?${params}`}` : "";
  const prompt = origin ? `请从 ${origin}${base}/skill.zip 下载 now-aihot Skill，检查包内的 now-aihot/SKILL.md，确认站点为 ${origin} 后安装到当前客户端的 skills 目录。如有同名 Skill，请先询问我。完成后查询最近 24 小时的 AI 热点，附时间范围和来源。` : "";

  return (
    <div className="page-panel mobile-sheet px-4 pb-4 pt-3.5 max-sm:-my-3 max-sm:border-t-0 sm:px-6 sm:pt-5 lg:px-8">
      <header className="page-heading gap-3 pb-4">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <h1 className="section-title">Agent 接入</h1>
          <a href={base} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[13px] text-accent-fg hover:underline">
            接口文档 <ArrowUpRight size={15} />
          </a>
        </div>
        <div className="flex flex-wrap gap-2">
          <a className={`${action} border border-line-strong hover:bg-subtle`} href={`${base}/skill.zip`} download>
            <Download size={16} />下载 Skill
          </a>
          <CopyButton label="复制安装提示词" value={prompt} />
        </div>
      </header>

      <div role="group" aria-label="内容类型" className="flex justify-between gap-1 border-b border-line sm:justify-start sm:gap-7">
        {views.map(([key, name, Icon]) => (
          <button type="button" key={key} aria-pressed={view === key} onClick={() => setView(key)}
            className={`flex h-12 items-center gap-1.5 border-b-2 px-0.5 text-sm font-medium transition-colors hover:text-accent-fg ${view === key ? "border-accent text-accent-fg" : "border-transparent text-ink-2"}`}>
            <Icon size={16} className="max-[419px]:hidden" />{name}
          </button>
        ))}
      </div>

      <div className="grid md:grid-cols-[minmax(300px,34%)_minmax(0,1fr)]">
        <section aria-label="请求参数" className="min-w-0 space-y-5 border-b border-line py-5 text-[13px] font-medium text-ink-2 md:border-b-0 md:border-r md:pr-6 lg:pr-9">
          {brief ? (
            <label className="block">简报类型
              <select value={period} onChange={e => setPeriod(e.target.value)} className={field}>
                <option value="edition">公开日报 · 最新一期</option>
                <option value="daily">日报 · 最近 24 小时</option>
                <option value="weekly">周报 · 最近 7 天</option>
                <option value="monthly">月报 · 最近 30 天</option>
              </select>
            </label>
          ) : (
            <>
              {(view === "search" || rss) && (
                <label className="block">关键词{rss ? "（可选）" : ""}
                  <input type="search" value={query} onChange={e => setQuery(e.target.value)} className={field}
                    placeholder="公司、模型或话题" maxLength={80} required={!rss} />
                </label>
              )}
              <fieldset>
                <legend>时间范围</legend>
                <div className="mt-2 grid grid-cols-3 rounded-lg bg-subtle p-1">
                  {[["24h", "24 小时"], ["7d", "7 天"], ["30d", "30 天"]].map(([key, name]) => (
                    <button type="button" key={key} aria-pressed={range === key} onClick={() => setRange(key)}
                      className={`h-8 rounded-md ${range === key ? "bg-surface text-accent-fg shadow-sm" : "hover:text-ink"}`}>{name}</button>
                  ))}
                </div>
              </fieldset>
              <div className="grid grid-cols-[minmax(0,1fr)_6rem] gap-3">
                <label>新闻分类
                  <select value={category} onChange={e => setCategory(e.target.value)} className={field}>
                    <option value="">全部分类</option>
                    {Object.entries(CATEGORY_LABELS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
                  </select>
                </label>
                <label>返回上限
                  <input type="number" value={limit} onChange={e => setLimit(e.target.value)} className={field}
                    inputMode="numeric" aria-invalid={!validLimit} min={1} max={30} placeholder="1–30" required />
                  {!validLimit && <span role="alert" className="mt-1 block text-xs text-rose-600 dark:text-rose-300">限 1 到 30 条</span>}
                </label>
              </div>
            </>
          )}

          <div>
            <h2 className="flex items-center justify-between">{rss ? "订阅地址" : "请求地址"}
              <span className="font-mono text-xs text-ink-3">GET · {rss ? "XML" : "Markdown"}</span>
            </h2>
            <code className="mt-2 block min-h-16 select-all rounded-lg bg-subtle p-3 text-[13px] leading-5 text-ink [overflow-wrap:anywhere]">{url || "—"}</code>
            <div className="mt-3 flex gap-2">
              <CopyButton key={url} value={url} label={rss ? "复制订阅地址" : "复制地址"} />
              {url && <a href={url} className={`${action} hover:bg-subtle`} target="_blank" rel="noreferrer">打开 <ArrowUpRight size={16} /></a>}
            </div>
          </div>
          <dl className="space-y-2 border-t border-line pt-4 text-xs leading-5 text-ink-3">
            <div className="flex gap-4"><dt className="w-12 font-mono">HTTP</dt><dd>公开新闻 · 匿名只读</dd></div>
            <div className="flex gap-4"><dt className="w-12 font-mono">MCP</dt><dd>{PUBLIC_SITE || process.env.NEXT_PUBLIC_ADMIN_MODE === "true" ? "仅限私有接入" : "POST /mcp · 令牌按部署配置"}</dd></div>
          </dl>
        </section>
        <section aria-label="返回内容" className="min-w-0 pt-3 md:pl-6 lg:pl-9">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold">{rss ? "订阅预览" : "响应预览"}</h2>
            <div className="flex items-center gap-1">
              <button className={`tool-button ${raw ? "bg-accent-soft text-accent-fg" : ""}`} aria-pressed={raw} aria-label="查看源码"
                title={raw ? "返回预览" : "查看源码"} onClick={() => setRaw(!raw)}>{raw ? <BookOpen size={17} /> : <Code2 size={17} />}</button>
              <button className="tool-button disabled:opacity-40" title="刷新预览" aria-label="刷新预览" disabled={!url}
                onClick={() => setRefresh(n => n + 1)}><RefreshCw size={16} /></button>
            </div>
          </div>
          <div key={`${refresh}:${url}`} className="min-h-40 pb-3 md:h-[max(420px,calc(100dvh-360px))] md:overflow-y-auto md:pr-4">
            {origin && (url ? <Preview url={url} rss={rss} raw={raw}
              expand={!brief && range === "24h" ? () => setRange("7d") : undefined} /> :
              <p role="status" className="text-sm text-ink-3">{!validLimit ? "等待有效的返回上限" : "等待搜索关键词"}</p>)}
          </div>
        </section>
      </div>
    </div>
  );
}
