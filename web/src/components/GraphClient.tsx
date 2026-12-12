"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, Flame, GitBranch, MessageSquareText, Network } from "lucide-react";
import { apiFetch, CREDIBILITY_META, formatRelativeTime } from "@/lib/api";
import type { KnowledgeGraphNode, KnowledgeGraphResponse } from "@/lib/types";

const GROUP_STYLE: Record<string, { label: string; fill: string; badgeClass: string }> = {
  lab: {
    label: "大厂与实验室",
    fill: "#c4501b",
    badgeClass: "border-orange-500/30 bg-orange-500/10 text-orange-800 dark:text-orange-300",
  },
  model: {
    label: "核心模型家族",
    fill: "#15803d",
    badgeClass: "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
  },
  coding: {
    label: "AI 编程与 Agent",
    fill: "#4338ca",
    badgeClass: "border-indigo-500/30 bg-indigo-500/10 text-indigo-800 dark:text-indigo-300",
  },
  infra: {
    label: "推理引擎与开源基建",
    fill: "#0f766e",
    badgeClass: "border-teal-500/30 bg-teal-500/10 text-teal-800 dark:text-teal-300",
  },
  topic: {
    label: "生态与主题",
    fill: "#b45309",
    badgeClass: "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  },
};

function computeGraphLayout(nodes: KnowledgeGraphNode[]) {
  // Deterministic concentric editorial layout: highest-activity entities near center, others arranged cleanly on rings
  const cx = 420;
  const cy = 285;
  const coords = new Map<string, { x: number; y: number; r: number }>();

  nodes.forEach((node, idx) => {
    const r = Math.min(34, Math.max(15, 13 + Math.sqrt(node.event_count) * 4.2));
    if (idx === 0) {
      coords.set(node.id, { x: cx, y: cy, r: Math.min(36, r + 3) });
      return;
    }
    if (idx <= 7) {
      const angle = ((idx - 1) / 7) * Math.PI * 2 - Math.PI / 2;
      coords.set(node.id, {
        x: cx + Math.cos(angle) * 145,
        y: cy + Math.sin(angle) * 112,
        r,
      });
      return;
    }
    const outerCount = Math.max(1, nodes.length - 8);
    const angle = ((idx - 8) / outerCount) * Math.PI * 2 - Math.PI / 4;
    coords.set(node.id, {
      x: cx + Math.cos(angle) * 305,
      y: cy + Math.sin(angle) * 215,
      r,
    });
  });

  return coords;
}

export function GraphClient({ initialData }: { initialData: KnowledgeGraphResponse }) {
  const [data, setData] = useState<KnowledgeGraphResponse>(initialData);
  const [hours, setHours] = useState(initialData.summary.window_hours || 168);
  const [selectedId, setSelectedId] = useState<string | null>(initialData.nodes[0]?.id || null);
  const [loading, setLoading] = useState(false);

  const layout = useMemo(() => computeGraphLayout(data.nodes), [data.nodes]);

  const selectedNode = useMemo(
    () => data.nodes.find((n) => n.id === selectedId) || data.nodes[0] || null,
    [data.nodes, selectedId]
  );

  const neighborIds = useMemo(() => {
    if (!selectedNode) return new Set<string>();
    const set = new Set<string>([selectedNode.id]);
    for (const e of data.edges) {
      if (e.source === selectedNode.id) set.add(e.target);
      if (e.target === selectedNode.id) set.add(e.source);
    }
    return set;
  }, [data.edges, selectedNode]);

  const connectedEdges = useMemo(() => {
    if (!selectedNode) return [];
    return data.edges.filter((e) => e.source === selectedNode.id || e.target === selectedNode.id);
  }, [data.edges, selectedNode]);

  async function switchWindow(nextHours: number) {
    setHours(nextHours);
    setLoading(true);
    try {
      const res = await apiFetch(`/api/graph?hours=${nextHours}&limit_nodes=26`, { cache: "no-store" });
      if (res.ok) {
        const next: KnowledgeGraphResponse = await res.json();
        setData(next);
        setSelectedId(next.nodes[0]?.id || null);
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-indigo-700 dark:text-indigo-300">
              <Network className="h-4 w-4" />
              INTERACTIVE AI KNOWLEDGE GRAPH
            </div>
            <h1 className="font-editorial mt-1 text-2xl font-bold text-ink">
              AI 行业实体知识图谱与事件脉络
            </h1>
            <p className="mt-1 text-xs text-ink-2">
              基于全网新闻、GitHub 开源仓库与社区热议自动构建实体共现网络；点击任意节点即可下钻查看其关联实体、事件与观点
            </p>
          </div>

          <div className="flex rounded-xl border border-line bg-subtle p-0.5 text-xs">
            {(
              [
                [48, "近 48h"],
                [168, "近 7 天"],
                [720, "近 30 天"],
              ] as const
            ).map(([h, label]) => (
              <button
                key={h}
                type="button"
                onClick={() => void switchWindow(h)}
                className={`rounded-lg px-3 py-1.5 font-semibold transition ${
                  hours === h ? "bg-surface text-accent-fg shadow-sm" : "text-ink-3 hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {/* Legend */}
        <div className="mt-3.5 flex flex-wrap items-center gap-3 border-t border-line pt-3 text-[11px] text-ink-2">
          {Object.entries(GROUP_STYLE).map(([k, meta]) => (
            <span key={k} className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: meta.fill }} />
              {meta.label}
            </span>
          ))}
          <span className="font-mono-num ml-auto text-ink-3">
            {data.summary.total_nodes} 实体节点 · {data.summary.total_edges} 条关联边 · 扫描 {data.summary.events_scanned} 起事件
          </span>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Interactive SVG Canvas */}
        <section className="overflow-hidden rounded-2xl border border-line bg-surface p-3 shadow-card lg:col-span-8">
          {loading ? (
            <div className="flex h-[560px] items-center justify-center text-xs text-ink-3">
              正在重构知识图谱...
            </div>
          ) : data.nodes.length === 0 ? (
            <div className="flex h-[460px] items-center justify-center text-xs text-ink-3">
              当前时间窗口暂无足够实体数据。
            </div>
          ) : (
            <svg viewBox="0 0 840 570" className="h-[520px] w-full select-none sm:h-[570px]">
              {/* Co-occurrence Edges */}
              {data.edges.map((edge, idx) => {
                const p1 = layout.get(edge.source);
                const p2 = layout.get(edge.target);
                if (!p1 || !p2) return null;
                const active =
                  selectedNode &&
                  (edge.source === selectedNode.id || edge.target === selectedNode.id);
                return (
                  <line
                    key={idx}
                    x1={p1.x}
                    y1={p1.y}
                    x2={p2.x}
                    y2={p2.y}
                    stroke={active ? "var(--accent)" : "var(--border-strong)"}
                    strokeOpacity={active ? 0.85 : 0.35}
                    strokeWidth={active ? Math.min(4.5, 1.4 + edge.weight * 0.65) : Math.min(2.5, 0.9 + edge.weight * 0.3)}
                    className="transition-all duration-200"
                  />
                );
              })}

              {/* Entity Nodes */}
              {data.nodes.map((node) => {
                const pos = layout.get(node.id);
                if (!pos) return null;
                const g = GROUP_STYLE[node.group] || GROUP_STYLE.topic;
                const isSelected = selectedNode?.id === node.id;
                const isNeighbor = neighborIds.has(node.id);
                const dimmed = selectedNode !== null && !isNeighbor;

                return (
                  <g
                    key={node.id}
                    onClick={() => setSelectedId(node.id)}
                    className="cursor-pointer transition-opacity duration-200"
                    style={{ opacity: dimmed ? 0.28 : 1 }}
                  >
                    {isSelected && (
                      <circle
                        cx={pos.x}
                        cy={pos.y}
                        r={pos.r + 6}
                        fill="none"
                        stroke="var(--accent)"
                        strokeWidth={2.5}
                        strokeDasharray="4 3"
                      />
                    )}
                    <circle
                      cx={pos.x}
                      cy={pos.y}
                      r={pos.r}
                      fill={g.fill}
                      fillOpacity={isSelected ? 1 : 0.88}
                      stroke="var(--surface)"
                      strokeWidth={2}
                    />
                    <text
                      x={pos.x}
                      y={pos.y + 3}
                      textAnchor="middle"
                      fill="#ffffff"
                      fontSize={pos.r >= 22 ? 11 : 9.5}
                      fontWeight={700}
                      className="pointer-events-none"
                    >
                      {node.event_count}
                    </text>
                    <text
                      x={pos.x}
                      y={pos.y + pos.r + 14}
                      textAnchor="middle"
                      fill="var(--text)"
                      fontSize={isSelected ? 12.5 : 11}
                      fontWeight={isSelected ? 700 : 600}
                      className="pointer-events-none"
                    >
                      {node.name}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
        </section>

        {/* Right Entity Dossier Inspector */}
        <aside className="rounded-2xl border border-line bg-surface p-5 shadow-card lg:col-span-4">
          {selectedNode ? (
            <div className="space-y-4">
              <div className="flex items-start justify-between gap-2 border-b border-line pb-3">
                <div>
                  <span
                    className={`rounded-md border px-2 py-0.5 text-[10px] font-bold ${
                      (GROUP_STYLE[selectedNode.group] || GROUP_STYLE.topic).badgeClass
                    }`}
                  >
                    {(GROUP_STYLE[selectedNode.group] || GROUP_STYLE.topic).label}
                  </span>
                  <h2 className="font-editorial mt-1.5 text-xl font-bold text-ink">{selectedNode.name}</h2>
                </div>
                <Link
                  href={`/entities/${encodeURIComponent(selectedNode.name)}`}
                  className="inline-flex items-center gap-1 rounded-lg bg-accent-soft px-2.5 py-1 text-xs font-semibold text-accent-fg hover:underline"
                >
                  完整档案
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </div>

              <div className="grid grid-cols-3 gap-2 text-center">
                <div className="rounded-xl border border-line bg-subtle/70 p-2.5">
                  <div className="font-mono-num text-lg font-bold text-ink">{selectedNode.event_count}</div>
                  <div className="text-[10px] text-ink-3">关联事件</div>
                </div>
                <div className="rounded-xl border border-line bg-subtle/70 p-2.5">
                  <div className="font-mono-num text-lg font-bold text-amber-700 dark:text-amber-300">
                    {selectedNode.discourse_count}
                  </div>
                  <div className="flex items-center justify-center gap-0.5 text-[10px] text-ink-3">
                    <MessageSquareText className="h-2.5 w-2.5" />
                    观点热议
                  </div>
                </div>
                <div className="rounded-xl border border-line bg-subtle/70 p-2.5">
                  <div className="font-mono-num text-lg font-bold text-teal-700 dark:text-teal-300">
                    {selectedNode.repo_count}
                  </div>
                  <div className="flex items-center justify-center gap-0.5 text-[10px] text-ink-3">
                    <GitBranch className="h-2.5 w-2.5" />
                    开源项目
                  </div>
                </div>
              </div>

              {/* Connected Neighbors */}
              {connectedEdges.length > 0 && (
                <div>
                  <div className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-3">
                    共现关联实体（点击切换节点）
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {connectedEdges.slice(0, 10).map((e, i) => {
                      const other = e.source === selectedNode.id ? e.target : e.source;
                      return (
                        <button
                          key={i}
                          type="button"
                          onClick={() => setSelectedId(other)}
                          className="inline-flex items-center gap-1 rounded-lg border border-line bg-subtle px-2.5 py-1 text-xs font-medium text-ink transition hover:border-accent hover:bg-accent-soft hover:text-accent-fg"
                        >
                          <span>{other}</span>
                          <span className="font-mono-num text-[10px] text-ink-3">×{e.weight}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Top Related Events */}
              <div>
                <div className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-3">
                  近期代表性动态
                </div>
                <div className="space-y-2">
                  {selectedNode.sample_events.map((ev) => {
                    const cred = CREDIBILITY_META[ev.credibility_status] || CREDIBILITY_META.unverified;
                    return (
                      <Link
                        key={ev.id}
                        href={`/events/${ev.id}`}
                        className="block rounded-xl border border-line bg-subtle/50 p-3 transition hover:border-accent/60 hover:bg-subtle"
                      >
                        <div className="line-clamp-2 text-xs font-semibold leading-snug text-ink">
                          {ev.title_zh}
                        </div>
                        <div className="mt-1.5 flex items-center justify-between text-[10px] text-ink-3">
                          <span>{cred.label} · {formatRelativeTime(ev.last_activity_at)}</span>
                          <span className="font-mono-num inline-flex items-center gap-0.5 text-accent-fg">
                            <Flame className="h-2.5 w-2.5" />
                            {Math.round(ev.heat_score)}
                          </span>
                        </div>
                      </Link>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            <p className="text-xs text-ink-3">点击左侧任意实体节点查看关联详情。</p>
          )}
        </aside>
      </div>
    </div>
  );
}
