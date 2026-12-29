"use client";

import { useEffect, useRef, useState } from "react";
import { usePageNavigation } from "@/components/PageNavigation";
import {
  Activity,
  ArrowUpRight,
  CalendarRange,
  ChartNoAxesColumn,
  Clock,
  Compass,
  FileText,
  GitBranch,
  LoaderCircle,
  MessageSquareText,
  Network,
  Newspaper,
  Orbit,
  PenTool,
  Plug,
  Radio,
  RefreshCw,
  Search,
  Settings2,
  X,
  Zap,
} from "lucide-react";
import { PUBLIC_SITE } from "@/lib/api";
import { fetchJsonCached, getCachedJson } from "@/lib/clientCache";

interface CommandResult {
  events: { id: string; title_zh: string; category: string; credibility_status: string; heat_score: number }[];
  discourse: { id: string; title_zh: string; source_name: string; url: string }[];
  express?: { id: string; author_name: string; author_handle: string; text_zh: string; url: string }[];
  entities: { name: string; count: number }[];
}

type ResultScope = "all" | "events" | "express" | "discourse";

const RECENT_SEARCH_KEY = "aihot.search.recent.v1";

function readRecentSearches(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_SEARCH_KEY) || "[]");
    if (!Array.isArray(raw)) return [];
    return raw.filter((s): s is string => typeof s === "string" && s.trim().length > 0).slice(0, 6);
  } catch {
    return [];
  }
}

function pushRecentSearch(term: string): string[] {
  const clean = term.trim();
  if (clean.length < 2) return readRecentSearches();
  const next = [clean, ...readRecentSearches().filter((s) => s.toLowerCase() !== clean.toLowerCase())].slice(0, 6);
  try {
    localStorage.setItem(RECENT_SEARCH_KEY, JSON.stringify(next));
  } catch {
    // ignore storage errors
  }
  return next;
}

const QUICK_ROUTES = [
  { href: "/", label: "今日情报", icon: Radio },
  { href: "/express", label: "X 圈动态", icon: Zap, keywords: "X 圈动态 AI 速递 推特 一手 账号 监测 翻译 创始人 官方 express twitter" },
  { href: "/digest", label: "今日日报", icon: FileText, keywords: "日报 简报 早报 头条 主线 多轮 brief edition" },
  { href: "/digest?view=weekly", label: "本周周报", icon: CalendarRange, keywords: "周报 本周 汇总 主线 复盘 weekly" },
  { href: "/topics", label: "专题追踪", icon: Compass, keywords: "专题 赛道 追踪 实体 时间线 档案 topic track" },
  { href: "/graph", label: "关系图谱", icon: Network, keywords: "图谱 关系 实体 关联 company model graph" },
  { href: "/discourse", label: "社区热议", icon: MessageSquareText },
  { href: "/rankings", label: "AI 排行榜", icon: ChartNoAxesColumn, keywords: "模型 排名 榜单 编程 能力 热度 推理 速度 性价比 model ranking leaderboard" },
  { href: "/repos", label: "开源热榜", icon: GitBranch },
  { href: "/muse", label: "Muse 生态导航", icon: Orbit, keywords: "Meta Muse 连接器 邀请码 Telegram TG Bot 工具 工作流" },
  { href: "/studio", label: "发帖工坊", icon: PenTool, keywords: "写作 文章 发帖 公众号 头条" },
  { href: "/studio?tab=library", label: "写作技能库", icon: PenTool, keywords: "skill skills 模板 提示词 导入 收藏" },
  { href: "/agent", label: "Agent 接入", icon: Plug, keywords: "skill rss api mcp 订阅" },
  { href: "/sources", label: "信源监控", icon: Activity, privateOnly: true },
  { href: "/settings", label: PUBLIC_SITE ? "个人 AI" : "平台设置", icon: Settings2 },
].filter((route) => !PUBLIC_SITE || !route.privateOnly);

const CURATED_TRACK_JUMPS = [
  { href: "/topics/agent-coding", label: "赛道 · Agent 与 AI 编程", keywords: "agent claude code codex cursor mcp 编程 智能体" },
  { href: "/topics/frontier-models", label: "赛道 · 前沿大模型竞赛", keywords: "gpt claude gemini grok deepseek qwen llama 大模型 推理" },
  { href: "/topics/open-inference", label: "赛道 · 开源权重与本地推理", keywords: "开源 vllm ollama llama.cpp sglang hugging face 量化 微调" },
  { href: "/topics/compute-chips", label: "赛道 · 算力芯片与基础设施", keywords: "nvidia gpu blackwell tpu 算力 芯片 显卡 数据中心" },
  { href: "/topics/multimodal-video", label: "赛道 · 多模态、图像与视频生成", keywords: "sora veo runway midjourney flux 视频 生图 语音 多模态" },
  { href: "/topics/industry-policy", label: "赛道 · 商业化、融资与安全治理", keywords: "融资 估值 收购 营收 监管 安全 对齐 企业落地" },
];

export function CommandPalette({ onClose }: { onClose: () => void }) {
  const router = usePageNavigation();
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [q, setQ] = useState("");
  const [scope, setScope] = useState<ResultScope>("all");
  const [recent, setRecent] = useState<string[]>([]);
  const [results, setResults] = useState<CommandResult | null>(() =>
    getCachedJson<CommandResult>("/api/search/command?q=", 30_000) ?? null
  );
  const [retry, setRetry] = useState(0);
  const [failed, setFailed] = useState(false);
  const term = q.trim();

  useEffect(() => {
    setRecent(readRecentSearches());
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
    const path = `/api/search/command?q=${encodeURIComponent(term)}`;
    const instant = retry === 0 ? getCachedJson<CommandResult>(path, 30_000) : undefined;
    if (instant) {
      setResults(instant);
      setFailed(false);
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    const timer = window.setTimeout(async () => {
      try {
        const data = await fetchJsonCached<CommandResult>(path, {
          freshMs: 30_000,
          force: retry > 0,
          signal,
        });
        if (!signal.aborted) {
          setResults(data);
          setFailed(false);
        }
      } catch {
        if (!signal.aborted) setFailed(true);
      }
    }, term ? 160 : 0);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [term, retry]);

  function go(href: string) {
    if (term.length >= 2) {
      setRecent(pushRecentSearch(term));
    }
    onClose();
    router.push(href);
  }

  const lower = term.toLowerCase();
  const routes = QUICK_ROUTES.filter((route) =>
    !lower || [route.label, route.keywords].some((text) => text?.toLowerCase().includes(lower))
  );
  const matchedTracks = lower
    ? CURATED_TRACK_JUMPS.filter((tr) =>
        [tr.label, tr.keywords].some((text) => text.toLowerCase().includes(lower))
      )
    : [];

  const evList = scope === "all" || scope === "events" ? results?.events ?? [] : [];
  const expList = scope === "all" || scope === "express" ? results?.express ?? [] : [];
  const discList = scope === "all" || scope === "discourse" ? results?.discourse ?? [] : [];
  const totalContentHits = (results?.events.length ?? 0) + (results?.express?.length ?? 0) + (results?.discourse.length ?? 0);

  const empty =
    results &&
    !routes.length &&
    !matchedTracks.length &&
    !results.entities.length &&
    !evList.length &&
    !discList.length &&
    !expList.length;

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
            const nextVal = e.target.value;
            if (term !== nextVal.trim()) {
              const cached = getCachedJson<CommandResult>(`/api/search/command?q=${encodeURIComponent(nextVal.trim())}`, 30_000);
              setResults(cached ?? null);
              setFailed(false);
              setScope("all");
              list.current?.scrollTo({ top: 0 });
            }
            setQ(nextVal);
          }}
          placeholder="搜索事件、实体、赛道、X 圈动态或页面"
          className="h-10 min-w-0 flex-1 bg-transparent text-sm placeholder:text-ink-3 focus:outline-none" />
        {!results && !failed && <LoaderCircle aria-label="检索中" size={16} className="shrink-0 animate-spin text-accent-fg" />}
        <button type="button" onClick={onClose} className="tool-button" aria-label="关闭搜索" title="关闭搜索"><X size={18} /></button>
      </div>

      {/* Scope Filter Bar when searching with results */}
      {term && totalContentHits > 0 && (
        <div role="group" aria-label="搜索结果范围" className="flex items-center gap-1.5 border-b border-line bg-subtle/50 px-4 py-2 text-xs">
          {(
            [
              ["all", "全部", totalContentHits],
              ["events", "事件", results?.events.length ?? 0],
              ["express", "X 圈动态", results?.express?.length ?? 0],
              ["discourse", "社区热议", results?.discourse.length ?? 0],
            ] as const
          )
            .filter(([k, , cnt]) => k === "all" || cnt > 0)
            .map(([key, label, cnt]) => (
              <button
                key={key}
                type="button"
                aria-pressed={scope === key}
                onClick={() => setScope(key)}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-medium transition ${
                  scope === key
                    ? "bg-accent text-white"
                    : "bg-surface text-ink-2 hover:text-ink"
                }`}
              >
                {label}
                <span className="tabular-nums opacity-75">{cnt}</span>
              </button>
            ))}
        </div>
      )}

      <div ref={list} className="max-h-[min(68dvh,630px)] space-y-4 overflow-y-auto overscroll-contain p-3">
        {!term && recent.length > 0 && (
          <section>
            <div className="mb-1.5 flex items-center justify-between px-2.5 text-xs text-ink-3">
              <span className="inline-flex items-center gap-1 font-medium"><Clock size={12} />最近搜索</span>
              <button
                type="button"
                onClick={() => {
                  setRecent([]);
                  try { localStorage.removeItem(RECENT_SEARCH_KEY); } catch { /* ignore */ }
                }}
                className="hover:text-ink"
              >
                清空
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5 px-2">
              {recent.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => {
                    setQ(item);
                    input.current?.focus();
                  }}
                  className="inline-flex items-center gap-1 rounded-full border border-line bg-subtle px-2.5 py-1 text-xs text-ink-2 hover:border-accent hover:text-accent-fg"
                >
                  {item}
                </button>
              ))}
            </div>
          </section>
        )}

        {routes.length > 0 && scope === "all" && (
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

        {matchedTracks.length > 0 && scope === "all" && (
          <section>
            <h2 className={heading}>行业赛道专题</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2">
              {matchedTracks.map((tr) => (
                <button key={tr.href} type="button" onClick={() => go(tr.href)} className={row}>
                  <Compass size={15} className="shrink-0 text-accent-fg" />
                  <span className="truncate">{tr.label}</span>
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
        {!!results?.entities.length && scope === "all" && (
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
        {!!evList.length && (
          <section>
            <h2 className={heading}>{term ? "相关事件" : "热门事件"}</h2>
            {evList.map(ev => (
              <button key={ev.id} type="button" onClick={() => go(`/events/${ev.id}`)} className={row}>
                <Newspaper size={15} className="shrink-0 text-ink-3" />
                <span className="line-clamp-2 flex-1 break-words">{ev.title_zh}</span>
                <span className="hidden shrink-0 text-xs font-normal tabular-nums text-ink-3 sm:block">热度 {Math.round(ev.heat_score)}</span>
              </button>
            ))}
          </section>
        )}
        {!!expList.length && (
          <section>
            <h2 className={heading}>X 圈动态（一手监测账号）</h2>
            {expList.map(ep => (
              <button key={ep.id} type="button" onClick={() => go(`/express?post=${encodeURIComponent(ep.id)}`)} className={row}>
                <Zap size={15} className="shrink-0 text-accent-fg" />
                <span className="line-clamp-2 flex-1 break-words">{ep.text_zh}</span>
                <span className="max-w-[30%] truncate text-xs text-ink-3">{ep.author_name}</span>
              </button>
            ))}
          </section>
        )}
        {!!discList.length && (
          <section>
            <h2 className={heading}>社区热议</h2>
            {discList.map(d => (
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
