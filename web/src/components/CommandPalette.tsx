"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  ArrowUpRight,
  FileText,
  GitBranch,
  MessageSquareText,
  Network,
  PenTool,
  Radio,
  Search,
  Settings2,
  Sparkles,
  X,
} from "lucide-react";
import { apiFetch, PUBLIC_SITE } from "@/lib/api";

interface CommandResult {
  events: { id: string; title_zh: string; category: string; credibility_status: string; heat_score: number }[];
  discourse: { id: string; title_zh: string; source_name: string; url: string }[];
  entities: { name: string; count: number }[];
}

const QUICK_ROUTES = [
  { href: "/", label: "今日双屏情报台", desc: "分屏精读、快捷键 J/K 切换", icon: Radio },
  { href: "/repos", label: "GitHub 开源项目深挖", desc: "Trending + README 核心拆解与实测关联", icon: GitBranch },
  { href: "/discourse", label: "观点热议与热评广场", desc: "多立场开发者实测与 HN 深度评论", icon: MessageSquareText },
  { href: "/studio", label: "AI 内容工坊 & Skills", desc: PUBLIC_SITE ? "写作模板与本地稿件" : "按自定义 Skill 一键生成 X/公众号/小红书/短视频帖子", icon: PenTool },
  { href: "/graph", label: "AI 行业知识图谱", desc: "实体共现网络与事件-观点联动", icon: Network },
  { href: "/digest", label: "多周期行业简报", desc: "4h / 每日 / 每周 Markdown 简报", icon: FileText },
  { href: "/sources", label: "信源主题包与健康监控", desc: PUBLIC_SITE ? "信源与采集状态" : "51 个免费信源与延迟指标", icon: Activity },
  { href: "/settings", label: "AI 模型与知拾 MCP", desc: "DeepSeek BYOK 与双向知识库联动", icon: Settings2, privateOnly: true },
].filter((route) => !PUBLIC_SITE || !route.privateOnly);

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<CommandResult | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) {
      setQ("");
      return;
    }
    setTimeout(() => inputRef.current?.focus(), 30);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const res = await apiFetch(`/api/search/command?q=${encodeURIComponent(q.trim())}`, { cache: "no-store" });
        if (!cancelled && res.ok) {
          setResults(await res.json());
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, q.trim() ? 180 : 0);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [open, q]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  function go(href: string) {
    onClose();
    router.push(href);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 px-4 pt-[11vh] backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl overflow-hidden rounded-2xl border border-line-strong bg-surface shadow-elevated"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <Search className="h-4 w-4 text-ink-3" />
          <input
            ref={inputRef}
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="全局检索新闻事件、GitHub 开源项目、观点热评、公司/模型实体..."
            className="flex-1 bg-transparent text-sm text-ink placeholder:text-ink-3 focus:outline-none"
          />
          {loading && <span className="text-[11px] text-ink-3">检索中...</span>}
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-ink-3 hover:bg-subtle hover:text-ink"
            aria-label="关闭"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[62vh] overflow-y-auto p-3 space-y-4">
          {/* Matched Entities */}
          {results?.entities && results.entities.length > 0 && (
            <div>
              <div className="px-2 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-ink-3">
                实体档案
              </div>
              <div className="flex flex-wrap gap-1.5 px-2">
                {results.entities.map((ent) => (
                  <button
                    key={ent.name}
                    type="button"
                    onClick={() => go(`/entities/${encodeURIComponent(ent.name)}`)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-subtle px-2.5 py-1 text-xs font-medium text-ink transition hover:border-accent hover:bg-accent-soft hover:text-accent-fg"
                  >
                    <Sparkles className="h-3 w-3 text-accent" />
                    <span>{ent.name}</span>
                    <span className="font-mono-num text-[10px] text-ink-3">{ent.count}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Matched Events */}
          {results?.events && results.events.length > 0 && (
            <div>
              <div className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-3">
                {q.trim() ? "匹配热点事件" : "当前最热事件"}
              </div>
              <div className="space-y-0.5">
                {results.events.map((ev) => (
                  <button
                    key={ev.id}
                    type="button"
                    onClick={() => go(`/events/${ev.id}`)}
                    className="flex w-full items-center justify-between gap-3 rounded-xl px-2.5 py-2 text-left transition hover:bg-subtle"
                  >
                    <span className="line-clamp-1 text-sm font-medium text-ink">{ev.title_zh}</span>
                    <span className="font-mono-num shrink-0 text-[11px] text-accent-fg">
                      热度 {Math.round(ev.heat_score)}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Matched Community Discourse */}
          {results?.discourse && results.discourse.length > 0 && (
            <div>
              <div className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-3">
                社区观点与热评
              </div>
              <div className="space-y-0.5">
                {results.discourse.map((d) => (
                  <a
                    key={d.id}
                    href={d.url}
                    target="_blank"
                    rel="noreferrer"
                    onClick={onClose}
                    className="flex items-center justify-between gap-3 rounded-xl px-2.5 py-2 transition hover:bg-subtle"
                  >
                    <span className="line-clamp-1 text-xs font-medium text-ink">{d.title_zh}</span>
                    <span className="inline-flex shrink-0 items-center gap-1 text-[11px] text-ink-3">
                      {d.source_name}
                      <ArrowUpRight className="h-3 w-3" />
                    </span>
                  </a>
                ))}
              </div>
            </div>
          )}

          {/* Quick Navigation */}
          {!q.trim() && (
            <div>
              <div className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-3">
                快速跳转工作区
              </div>
              <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
                {QUICK_ROUTES.map(({ href, label, desc, icon: Icon }) => (
                  <button
                    key={href}
                    type="button"
                    onClick={() => go(href)}
                    className="flex items-start gap-2.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-subtle"
                  >
                    <Icon className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
                    <div>
                      <div className="text-xs font-semibold text-ink">{label}</div>
                      <div className="text-[11px] text-ink-3">{desc}</div>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-line bg-subtle/50 px-4 py-2 text-[11px] text-ink-3">
          <div className="flex items-center gap-3">
            <span><kbd className="kbd-key">J</kbd> / <kbd className="kbd-key">K</kbd> 切换情报</span>
            <span><kbd className="kbd-key">S</kbd> 收藏</span>
            <span><kbd className="kbd-key">M</kbd> 已读</span>
          </div>
          <span><kbd className="kbd-key">ESC</kbd> 关闭</span>
        </div>
      </div>
    </div>
  );
}
