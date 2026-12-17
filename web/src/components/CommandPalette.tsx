"use client";

import { useEffect, useRef, useState } from "react";
import { usePageNavigation } from "@/components/PageNavigation";
import {
  Activity,
  ArrowUpRight,
  ChartNoAxesColumn,
  FileText,
  GitBranch,
  Orbit,
  MessageSquareText,
  Network,
  PenTool,
  Plug,
  Radio,
  Search,
  Settings2,
  LoaderCircle,
  Newspaper,
  BookOpen,
  CalendarRange,
  Compass,
  RefreshCw,
  X,
  Zap,
} from "lucide-react";
import { apiFetch, PUBLIC_SITE } from "@/lib/api";

interface CommandResult {
  events: { id: string; title_zh: string; category: string; credibility_status: string; heat_score: number }[];
  discourse: { id: string; title_zh: string; source_name: string; url: string }[];
  express?: { id: string; author_name: string; author_handle: string; text_zh: string; url: string }[];
  entities: { name: string; count: number }[];
}

const QUICK_ROUTES = [
  { href: "/", label: "今日情报", icon: Radio },
  { href: "/express", label: "AI 速递", icon: Zap, keywords: "X 速递 推特 一手 账号 监测 翻译 创始人 官方 express twitter" },
  { href: "/digest", label: "AI 日报", icon: FileText, keywords: "日报 简报 早报 头条 主线 多轮 brief edition" },
  { href: "/digest?view=weekly", label: "AI 周报", icon: CalendarRange, keywords: "周报 本周 汇总 主线 复盘 weekly" },
  { href: "/insights", label: "深度解读", icon: BookOpen, keywords: "解读 长文 深度 分析 文章 insight article" },
  { href: "/topics", label: "专题追踪", icon: Compass, keywords: "专题 赛道 追踪 实体 时间线 档案 topic track" },
  { href: "/discourse", label: "社区热议", icon: MessageSquareText },
  { href: "/rankings", label: "AI 排行榜", icon: ChartNoAxesColumn, keywords: "模型 排名 榜单 编程 能力 热度 推理 速度 性价比 model ranking leaderboard" },
  { href: "/repos", label: "开源热榜", icon: GitBranch },
  { href: "/muse", label: "Muse 生态导航", icon: Orbit, keywords: "Meta Muse 连接器 邀请码 Telegram TG Bot 工具 工作流" },
  { href: "/graph", label: "主题与图谱", icon: Network, keywords: "主题 实体 榜单 图谱 company model topic" },
  { href: "/studio", label: "发帖工坊", icon: PenTool, keywords: "写作 文章 发帖 公众号 头条" },
  { href: "/studio?tab=library", label: "写作技能库", icon: PenTool, keywords: "skill skills 模板 提示词 导入 收藏" },
  { href: "/agent", label: "Agent 接入", icon: Plug, keywords: "skill rss api mcp 订阅" },
  { href: "/sources", label: "信源监控", icon: Activity, privateOnly: true },
  { href: "/settings", label: PUBLIC_SITE ? "个人 AI" : "平台设置", icon: Settings2 },
].filter(route => !PUBLIC_SITE || !route.privateOnly);

export function CommandPalette({ onClose }: { onClose: () => void }) {
  const router = usePageNavigation();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<CommandResult | null>(null);
  const [retry, setRetry] = useState(0);
  const [failed, setFailed] = useState(false);
  const term = q.trim();

  useEffect(() => {
    const element = dialog.current!;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    element.showModal();
    input.current?.focus();
    return () => {
      element.close();
      document.body.style.overflow = overflow;
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const timer = window.setTimeout(async () => {
      try {
        const res = await apiFetch(`/api/search/command?q=${encodeURIComponent(term)}`, { cache: "no-store", signal });
        if (!res.ok) throw new Error();
        const data: CommandResult = await res.json();
        if (!signal.aborted) setResults(data);
      } catch {
        if (!signal.aborted) setFailed(true);
      }
    }, term ? 180 : 0);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [term, retry]);

  function go(href: string) {
    onClose();
    router.push(href);
  }

  const routes = QUICK_ROUTES.filter(route => [route.label, route.keywords].some(text => text?.toLowerCase().includes(term.toLowerCase())));
  const empty = results && !routes.length && !results.entities.length && !results.events.length && !results.discourse.length && !(results.express?.length);
  const row = "flex w-full min-w-0 items-center gap-3 rounded-md px-2.5 py-2.5 text-left text-[13px] font-medium text-ink hover:bg-subtle focus-visible:bg-accent-soft focus-visible:text-accent-fg";
  const heading = "mb-1 px-2.5 text-xs font-medium text-ink-3";

  return (
    <dialog ref={dialog} aria-label="全局搜索"
      className="fixed inset-x-0 bottom-auto top-[8dvh] mx-auto my-0 w-[calc(100%-2rem)] max-w-2xl overflow-hidden rounded-lg border border-line bg-surface text-ink shadow-elevated backdrop:bg-black/35"
      onCancel={onClose}
      onClick={e => { if (e.target === e.currentTarget) onClose(); }}
      onKeyDown={e => {
        if (e.nativeEvent.isComposing || !list.current) return;
        const options = Array.from(list.current.querySelectorAll<HTMLElement>("button, a"));
        const index = options.indexOf(document.activeElement as HTMLElement);
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const next = index + (e.key === "ArrowDown" ? 1 : -1);
          if (index === -1 && e.key === "ArrowUp") options.at(-1)?.focus();
          else (options[next] ?? input.current)?.focus();
        } else if (e.target === input.current && e.key === "Enter" && term) {
          e.preventDefault();
          options[0]?.click();
        }
      }}>
      <div className="flex items-center gap-2.5 border-b border-line px-3 py-2 sm:pl-5">
        <Search size={18} className="shrink-0 text-ink-3" />
        <input ref={input} type="text" maxLength={120} value={q} aria-label="全局搜索关键词"
          onChange={e => {
            if (term !== e.target.value.trim()) {
              setResults(null);
              setFailed(false);
              list.current?.scrollTo({ top: 0 });
            }
            setQ(e.target.value);
          }}
          placeholder="搜索事件、实体、观点或页面"
          className="h-10 min-w-0 flex-1 bg-transparent text-sm placeholder:text-ink-3 focus:outline-none" />
        {!results && !failed && <LoaderCircle aria-label="检索中" size={16} className="shrink-0 animate-spin text-accent-fg" />}
        <button type="button" onClick={onClose} className="tool-button" aria-label="关闭搜索" title="关闭搜索"><X size={18} /></button>
      </div>
      <div ref={list} className="max-h-[min(68dvh,630px)] space-y-4 overflow-y-auto overscroll-contain p-3">
        {routes.length > 0 && (
          <section>
            <h2 className={heading}>快速访问</h2>
            <div className="grid grid-cols-2 sm:grid-cols-4">
              {routes.map(({ href, label, icon: Icon }) => (
                <button key={href} type="button" onClick={() => go(href)} className={row}>
                  <Icon size={16} className="shrink-0 text-accent-fg" />{label}
                </button>
              ))}
            </div>
          </section>
        )}
        {failed && (
          <div role="alert" className="flex items-center justify-center gap-3 py-6 text-sm text-ink-2">
            搜索暂时不可用
            <button type="button" className="flex items-center gap-1 text-accent-fg" onClick={() => {
              setFailed(false);
              setRetry(n => n + 1);
              input.current?.focus();
            }}><RefreshCw size={14} />重试</button>
          </div>
        )}
        {empty && <p role="status" className="py-8 text-center text-sm text-ink-3">没有找到相关内容</p>}
        {!!results?.entities.length && (
          <section>
            <h2 className={heading}>实体档案</h2>
            <div className="grid grid-cols-2 sm:grid-cols-3">
              {results.entities.map(ent => (
                <button key={ent.name} type="button" onClick={() => go(`/entities/${encodeURIComponent(ent.name)}`)} className={row}>
                  <span className="truncate">{ent.name}</span>
                  <span className="text-xs tabular-nums text-ink-3">{ent.count}</span>
                </button>
              ))}
            </div>
          </section>
        )}
        {!!results?.events.length && (
          <section>
            <h2 className={heading}>{term ? "相关事件" : "热门事件"}</h2>
            {results.events.map(ev => (
              <button key={ev.id} type="button" onClick={() => go(`/events/${ev.id}`)} className={row}>
                <Newspaper size={15} className="shrink-0 text-ink-3" />
                <span className="line-clamp-2 flex-1 break-words">{ev.title_zh}</span>
                <span className="hidden shrink-0 text-xs font-normal tabular-nums text-ink-3 sm:block">热度 {Math.round(ev.heat_score)}</span>
              </button>
            ))}
          </section>
        )}
        {!!results?.express?.length && (
          <section>
            <h2 className={heading}>AI 速递（一手监测账号）</h2>
            {results.express.map(ep => (
              <button key={ep.id} type="button" onClick={() => go(`/express?post=${encodeURIComponent(ep.id)}`)} className={row}>
                <Zap size={15} className="shrink-0 text-accent-fg" />
                <span className="line-clamp-2 flex-1 break-words">{ep.text_zh}</span>
                <span className="max-w-[30%] truncate text-xs text-ink-3">{ep.author_name}</span>
              </button>
            ))}
          </section>
        )}
        {!!results?.discourse.length && (
          <section>
            <h2 className={heading}>社区热议</h2>
            {results.discourse.map(d => (
              <a key={d.id} href={d.url} target="_blank" rel="noreferrer" onClick={onClose} className={row}>
                <span className="line-clamp-2 flex-1 break-words">{d.title_zh}</span>
                <span className="max-w-[30%] truncate text-xs text-ink-3">{d.source_name}</span>
                <ArrowUpRight size={14} className="shrink-0 text-ink-3" />
              </a>
            ))}
          </section>
        )}
      </div>
    </dialog>
  );
}
