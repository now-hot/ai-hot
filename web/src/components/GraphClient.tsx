"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";
import { select } from "d3-selection";
import { zoom, zoomIdentity, zoomTransform, type ZoomBehavior } from "d3-zoom";
import { ArrowUpRight, ChevronDown, ChevronRight, Focus, Maximize2, Minimize2, Minus, Plus, Scan, Search } from "lucide-react";
import { PageLink as Link } from "@/components/PageNavigation";
import { apiFetch, CREDIBILITY_META, formatRelativeTime } from "@/lib/api";
import type { KnowledgeGraphNode as Entity, KnowledgeGraphResponse } from "@/lib/types";
import openai from "@lobehub/icons-static-svg/icons/openai.svg";
import anthropic from "@lobehub/icons-static-svg/icons/anthropic.svg";
import claude from "@lobehub/icons-static-svg/icons/claude-color.svg";
import codex from "@lobehub/icons-static-svg/icons/codex-color.svg";
import gemini from "@lobehub/icons-static-svg/icons/gemini-color.svg";
import google from "@lobehub/icons-static-svg/icons/google-color.svg";
import huggingface from "@lobehub/icons-static-svg/icons/huggingface-color.svg";
import nvidia from "@lobehub/icons-static-svg/icons/nvidia-color.svg";
import deepmind from "@lobehub/icons-static-svg/icons/deepmind-color.svg";
import langchain from "@lobehub/icons-static-svg/icons/langchain-color.svg";
import meta from "@lobehub/icons-static-svg/icons/meta-color.svg";
import qwen from "@lobehub/icons-static-svg/icons/qwen-color.svg";
import microsoft from "@lobehub/icons-static-svg/icons/microsoft-color.svg";
import mcp from "@lobehub/icons-static-svg/icons/mcp.svg";
import alibaba from "@lobehub/icons-static-svg/icons/alibaba-color.svg";
import moonshot from "@lobehub/icons-static-svg/icons/moonshot.svg";
import minimax from "@lobehub/icons-static-svg/icons/minimax-color.svg";
import opencode from "@lobehub/icons-static-svg/icons/opencode.svg";
import deepseek from "@lobehub/icons-static-svg/icons/deepseek-color.svg";
import dify from "@lobehub/icons-static-svg/icons/dify-color.svg";
import cursor from "@lobehub/icons-static-svg/icons/cursor.svg";
import unsloth from "@lobehub/icons-static-svg/icons/unsloth-color.svg";
import openhands from "@lobehub/icons-static-svg/icons/openhands-color.svg";
import ollama from "@lobehub/icons-static-svg/icons/ollama.svg";
import github from "@lobehub/icons-static-svg/icons/github.svg";
import grok from "@lobehub/icons-static-svg/icons/grok.svg";
import xai from "@lobehub/icons-static-svg/icons/xai.svg";
import kimi from "@lobehub/icons-static-svg/icons/kimi-color.svg";
import mistral from "@lobehub/icons-static-svg/icons/mistral-color.svg";
import perplexity from "@lobehub/icons-static-svg/icons/perplexity-color.svg";
import bytedance from "@lobehub/icons-static-svg/icons/bytedance-color.svg";
import openrouter from "@lobehub/icons-static-svg/icons/openrouter.svg";

const logos: Record<string, { src: string }> = {
  openai, codex, claude, anthropic, gemini, google, huggingface, nvidia, deepmind, langchain,
  qwen, microsoft, mcp, alibaba, moonshot, minimax, opencode, deepseek, dify, cursor, unsloth,
  openhands, ollama, github, grok, xai, kimi, mistral, perplexity, bytedance, openrouter,
  claudecode: claude, gpt: openai, llama: meta, meta,
};

const groups = {
  lab: { label: "公司与实验室", color: "#3679f4" },
  model: { label: "模型", color: "#11aa89" },
  coding: { label: "编程与 Agent", color: "#9163df" },
  infra: { label: "基础设施", color: "#e89034" },
  topic: { label: "生态主题", color: "#db5d88" },
};

function category(node: Entity) {
  return groups[node.group as keyof typeof groups] ?? groups.topic;
}

function logo(node: Entity) {
  return logos[node.name.toLowerCase().replace(/[ ._-]/g, "")]?.src;
}

function Mark({ node, size }: { node: Entity; size: number }) {
  const src = logo(node);
  return src ? (
    <img src={src} alt="" width={size} height={size} className="shrink-0 rounded bg-white p-0.5" />
  ) : (
    <span style={{ width: size, color: category(node).color }} className="shrink-0 text-center font-bold">
      {node.name.slice(0, 1)}
    </span>
  );
}

type Point = { node: Entity; x: number; y: number; r: number; label: string };

// Settle the simulation before drawing. Never mutate the API's edges or rerun it on hover.
function layout(nodes: Entity[], edges: KnowledgeGraphResponse["edges"], width: number, height: number) {
  const peak = Math.max(1, ...nodes.map(n => n.event_count));
  const points: Point[] = nodes.map((node, i) => {
    const angle = i * 2.4;
    const distance = Math.sqrt(i / nodes.length) * 0.44;
    return {
      node,
      x: width * (0.5 + Math.cos(angle) * distance),
      y: height * (0.47 + Math.sin(angle) * distance),
      r: 15 + Math.sqrt(node.event_count / peak) * 19,
      label: node.name.length > 16 ? node.name.slice(0, 15) + "…" : node.name,
    };
  });
  if (!points.length) return points;
  const ids = new Set(nodes.map(n => n.id));
  const links = edges.filter(e => ids.has(e.source) && ids.has(e.target)).map(e => ({ ...e }));
  Object.assign(points[0], { fx: width / 2, fy: height * 0.46 });
  const spacing = Math.min(1.35, Math.sqrt(width * height / nodes.length) / 134);
  const simulation = forceSimulation(points)
    .force("link", forceLink<Point, (typeof links)[number]>(links)
      .id(p => p.node.id)
      .distance(e => spacing * (178 - Math.min(62, e.weight * 6)))
      .strength(e => 0.12 + Math.min(0.44, e.weight * 0.045)))
    .force("charge", forceManyBody().strength(-1100).distanceMax(310 * spacing))
    .force("x", forceX(width / 2).strength(0.095 * height / width))
    .force("y", forceY(height * 0.47).strength(0.095 * width / height))
    .force("separation", forceCollide<Point>(p => Math.max(p.r + 25, p.label.length * 3.9 + 10)).iterations(3))
    .stop();
  for (let i = 0; i < 180; i++) {
    simulation.tick();
    for (const p of points) {
      const margin = Math.max(p.r + 16, p.label.length * 4.4 + 12);
      p.x = Math.max(margin, Math.min(width - margin, p.x));
      p.y = Math.max(p.r + 20, Math.min(height - p.r - 35, p.y));
    }
  }
  return points;
}

const windows = [[48, "48 小时"], [168, "7 天"], [720, "30 天"]] as const;

export function GraphClient({ initialData }: { initialData: KnowledgeGraphResponse }) {
  const [data, setData] = useState(initialData);
  const [selectedId, setSelected] = useState<string | undefined>(initialData.nodes[0]?.id);
  const [hover, setHover] = useState<string | null>(null);
  const [edgeId, setEdge] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [more, setMore] = useState(false);
  const [focused, setFocused] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [pending, setPending] = useState<number | null>(null);
  const [failed, setFailed] = useState<number | null>(null);
  const request = useRef<AbortController | null>(null);
  const map = useRef<SVGSVGElement>(null);
  const layer = useRef<SVGGElement>(null);
  const inspector = useRef<HTMLElement>(null);
  const zoomer = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const small = size.w > 0 && size.w < 560;
  const current = data.nodes.find(n => n.id === selectedId) ?? data.nodes[0];
  const neighbors = useMemo(() => data.edges.flatMap(edge => {
    if (edge.source !== current?.id && edge.target !== current?.id) return [];
    const node = data.nodes.find(n => n.id === (edge.source === current.id ? edge.target : edge.source));
    return node ? [{ node, edge }] : [];
  }).sort((a,b) => b.edge.weight - a.edge.weight), [data, current]);
  const focusOnly = focused || small;
  const shown = useMemo(() => {
    if (!focusOnly || !current) return data.nodes;
    const nearby = neighbors.slice(0, small ? 8 : undefined).map(item => item.node);
    return [current, ...nearby];
  }, [data, current, neighbors, small, focusOnly]);

  const w = Math.max(small ? 376 : 780, size.w);
  const h = Math.max(small ? 440 : 520, size.h);
  const measured = size.w > 0 && size.h > 0;
  const positions = useMemo(() => measured ? layout(shown, data.edges, w, h) : [], [measured, shown, data.edges, w, h]);
  const point = new Map(positions.map(p => [p.node.id, p]));
  const active = hover || current?.id;
  const highlighted = new Set<string>([active]);
  for (const e of data.edges) {
    if (e.source === active) highlighted.add(e.target);
    if (e.target === active) highlighted.add(e.source);
  }

  useEffect(() => {
    const svg = map.current!;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width && height) setSize({ w: Math.round(width), h: Math.round(height) });
    });
    observer.observe(svg);
    return () => { observer.disconnect(); request.current?.abort(); };
  }, []);

  useEffect(() => {
    if (!measured) return;
    const svg = select(map.current!);
    const behavior = zoom<SVGSVGElement, unknown>()
      .filter(function (event) {
        // At the default scale a one-finger swipe should scroll to the details.
        if (event.type === "touchstart") return event.touches.length > 1 || zoomTransform(this).k > 1;
        return (!event.ctrlKey || event.type === "wheel") && !event.button;
      })
      .scaleExtent([0.65, 3.5]).translateExtent([[-w/2,-h/2],[w*1.5,h*1.5]])
      .clickDistance(5)
      .on("zoom", (event) => layer.current?.setAttribute("transform", event.transform.toString()));
    zoomer.current = behavior;
    svg.call(behavior).on("dblclick.zoom", null).call(behavior.transform, zoomIdentity);
    return () => { svg.on(".zoom", null); };
  }, [measured, w, h, shown]);

  useEffect(() => {
    if (!expanded) return;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function close(e: KeyboardEvent) { if (e.key === "Escape") setExpanded(false); }
    window.addEventListener("keydown", close);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", close);
    };
  }, [expanded]);

  function adjust(factor: number) {
    const behavior = zoomer.current;
    if (!behavior || !map.current) return;
    const target = select(map.current);
    if (factor) target.call(behavior.scaleBy, factor);
    else target.call(behavior.transform, zoomIdentity);
  }

  function choose(id: React.SetStateAction<string | undefined>) {
    setSelected(id);
    setEdge(null);
    setMore(false);
    setQuery("");
    setSearchOpen(false);
    setHover(null);
    inspector.current?.scrollTo({ top: 0 });
  }

  async function changeWindow(hours: number) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setPending(hours);
    setFailed(null);
    try {
      const response = await apiFetch(`/api/graph?hours=${hours}&limit_nodes=26`, { cache: "no-store", signal: controller.signal });
      if (!response.ok) throw new Error();
      const next: KnowledgeGraphResponse = await response.json();
      if (controller.signal.aborted) return;
      setData(next);
      choose(id => next.nodes.some(n => n.id === id) ? id : next.nodes[0]?.id);
    } catch {
      if (!controller.signal.aborted) setFailed(hours);
    } finally {
      if (!controller.signal.aborted) setPending(null);
    }
  }

  const matches = data.nodes.filter(n => n.name.toLowerCase().includes(query.trim().toLowerCase()));
  const maxWeight = neighbors[0]?.edge.weight || 1;
  const hours = pending ?? data.summary.window_hours;
  return (
    <div className={expanded ? "fixed inset-0 z-50 flex flex-col overflow-y-auto bg-canvas p-4 sm:p-7" : "flex flex-col lg:h-[calc(100dvh-9rem)] lg:min-h-[610px]"}>
      <div className="mb-5 flex shrink-0 flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1">
          <h1 className="text-2xl font-bold text-ink">知识图谱</h1>
          <span className="text-xs tabular-nums text-ink-3">
            {data.nodes.length} 个实体 · {data.summary.total_edges} 条关联 · {data.summary.events_scanned} 起事件
          </span>
        </div>
        <div className="flex w-full items-center gap-3 sm:w-auto">
          <div className="relative min-w-0 flex-1 sm:w-52"
            onBlur={e => {
              if (!e.currentTarget.contains(e.relatedTarget)) {
                setSearchOpen(false);
                setQuery("");
              }
            }}
            onKeyDown={e => {
              if (e.key === "Escape" && searchOpen) {
                e.stopPropagation();
                setSearchOpen(false);
                setQuery("");
              }
            }}>
            <Search className="pointer-events-none absolute left-3 top-2.5 text-ink-3" size={16} />
            <input type="search" aria-label="搜索实体" value={query}
              onFocus={() => setSearchOpen(true)} onClick={() => setSearchOpen(true)}
              onChange={e => { setQuery(e.target.value); setSearchOpen(true); }}
              onKeyDown={e => {
                if (e.key === "Enter" && !e.nativeEvent.isComposing && searchOpen && matches[0]) { choose(matches[0].id); adjust(0); }
              }}
              placeholder="搜索实体" className="h-9 w-full rounded-lg border border-line bg-surface pl-9 pr-2 text-[13px] text-ink placeholder:text-ink-3" />
            {searchOpen && (
              <div className="absolute left-0 top-11 z-20 max-h-64 w-56 overflow-y-auto rounded-lg border border-line bg-surface p-1 shadow-elevated">
                {matches.length === 0 && <p className="p-3 text-sm text-ink-3">未找到实体</p>}
                {matches.map(n => (
                  <button key={n.id} type="button" onClick={() => { choose(n.id); adjust(0); }}
                    className="flex w-full items-center gap-2 rounded-md p-2 text-left text-sm hover:bg-subtle">
                    <Mark node={n} size={21} /><span className="truncate">{n.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <div role="group" aria-label="时间范围" className="flex shrink-0 rounded-lg border border-line bg-subtle p-0.5">
            {windows.map(([value, label]) => (
              <button key={value} type="button" aria-pressed={value === hours} onClick={() => void changeWindow(value)}
                className={`h-[30px] rounded-md px-2.5 text-xs font-medium sm:px-4 ${value === hours ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2 hover:text-ink"}`}>
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>
      {failed && (
        <div role="alert" className="mb-3 flex items-center gap-3 text-sm text-ink-2">
          图谱更新失败，已保留原数据。
          <button type="button" className="text-accent-fg" onClick={() => void changeWindow(failed)}>重试</button>
        </div>
      )}
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_320px] lg:grid-rows-[minmax(0,1fr)] xl:grid-cols-[minmax(0,1fr)_348px] xl:gap-8">
        <section aria-label="实体关系图" aria-busy={pending !== null}
          className={`relative flex min-w-0 flex-col overflow-hidden rounded-lg border border-line bg-[#f9fbff] dark:bg-[#191c23] lg:h-full ${expanded ? "h-[calc(100dvh-10rem)] min-h-[360px]" : "h-[520px] sm:h-[610px]"}`}>
          <div className="absolute inset-0 opacity-50 [background-image:radial-gradient(rgb(var(--border-strong))_0.8px,transparent_1px)] [background-size:18px_18px]" />
          <div className="relative z-10 flex items-center justify-between gap-2 px-3 pt-3 sm:px-4">
            {small ? (
              <span className="whitespace-nowrap text-xs font-semibold text-ink-2">核心关联 · {Math.max(0, shown.length - 1)}</span>
            ) : (
              <button type="button" onClick={() => setFocused(!focused)} aria-pressed={focused}
                className={`flex h-9 items-center gap-2 rounded-lg border border-line px-3 text-xs font-medium shadow-card ${focused ? "bg-accent-soft text-accent-fg" : "bg-surface text-ink-2 hover:text-accent-fg"}`}>
                <Focus size={15} />{focused ? "显示全部" : "聚焦关联"}
              </button>
            )}
            <div className="flex rounded-lg border border-line bg-surface shadow-card">
              <button type="button" className="tool-button" title="缩小" aria-label="缩小" onClick={() => adjust(0.8)}><Minus size={16} /></button>
              <button type="button" className="tool-button" title="放大" aria-label="放大" onClick={() => adjust(1.25)}><Plus size={16} /></button>
              <button type="button" className="tool-button" title="重置视图" aria-label="重置视图" onClick={() => adjust(0)}><Scan size={16} /></button>
              <div className="my-2 border-l border-line" />
              <button type="button" className="tool-button" title={expanded ? "退出全屏" : "全屏"} aria-label={expanded ? "退出全屏" : "全屏"} onClick={() => setExpanded(!expanded)}>
                {expanded ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
              </button>
            </div>
          </div>
          <svg ref={map} viewBox={`0 0 ${w} ${h}`} role="group" aria-label="实体共现网络"
            className="relative min-h-0 w-full flex-1 cursor-grab active:cursor-grabbing">
            <g ref={layer}>
              {data.edges.map(edge => {
                const start = point.get(edge.source), end = point.get(edge.target);
                if (!start || !end) return null;
                const direct = edge.source === active || edge.target === active;
                const weight = Math.sqrt(edge.weight);
                return (
                  <line key={edge.source + ":" + edge.target}
                    x1={start.x} y1={start.y} x2={end.x} y2={end.y}
                    stroke={direct ? "rgb(var(--accent-fg))" : "rgb(var(--text-3))"}
                    strokeOpacity={direct ? Math.min(.8, .24 + weight * .14) : .21}
                    strokeWidth={direct ? 0.6 + weight * .75 : .6 + weight * .4}
                    className="transition-colors" />
                );
              })}
              {positions.map(({ node, x, y, r, label }) => {
                const selected = node.id === current?.id;
                const highlight = node.id === active;
                const color = category(node).color;
                const src = logo(node);
                return (
                  <g key={node.id} transform={`translate(${x},${y})`} role="button" tabIndex={0}
                    aria-label={`${node.name}，${node.event_count} 起事件`} aria-pressed={selected}
                    className="cursor-pointer outline-none transition-opacity"
                    opacity={hover && !highlighted.has(node.id) ? 0.45 : 1}
                    onMouseEnter={() => setHover(node.id)} onMouseLeave={() => setHover(null)}
                    onFocus={() => setHover(node.id)} onBlur={() => setHover(null)}
                    onClick={() => choose(node.id)}
                    onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(node.id); } }}>
                    <title>{`${node.name} · ${node.event_count} 起事件`}</title>
                    {(selected || highlight) && <circle r={r + 8} fill={color} opacity={0.14} />}
                    <circle r={r} fill="white" stroke={color} strokeWidth={selected || highlight ? 2.7 : 1.6}
                      strokeOpacity={highlighted.has(node.id) ? 1 : 0.66} className="drop-shadow-[0_2px_3px_rgba(40,70,120,0.09)]" />
                    {src ? <image href={src} x={-r * 0.57} y={-r * 0.57} width={r * 1.14} height={r * 1.14} />
                      : <text textAnchor="middle" y={5} fontSize={r * 0.7} fontWeight="700" fill={color}>{node.name.slice(0,2)}</text>}
                    <text textAnchor="middle" y={r + 19} strokeWidth="5" strokeLinejoin="round" paintOrder="stroke"
                      className="fill-ink stroke-[#f9fbff] dark:stroke-[#191c23]"
                      fontSize={selected ? 15 : 13} fontWeight={selected || highlight ? 700 : 550}>
                      {label}
                    </text>
                    {shown.length === 1 && (
                      <text textAnchor="middle" y={r + 44} fontSize={13} className="fill-ink-3">
                        当前图谱暂无共现记录
                      </text>
                    )}
                  </g>
                );
              })}
            </g>
          </svg>
          {!current && <div className="pointer-events-none absolute inset-0 grid place-items-center text-sm text-ink-3">该时段暂无实体</div>}
          <div className="relative flex flex-wrap justify-center gap-x-4 gap-y-2 px-2 pb-4 pt-1 text-[11px] text-ink-2 sm:gap-x-6 sm:text-xs">
            {Object.entries(groups).filter(([id]) => shown.some(node => node.group === id)).map(([id, group]) => (
              <span key={id} className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ background: group.color }} />{group.label}</span>
            ))}
          </div>
          {pending && <div className="absolute inset-x-0 top-0 h-0.5 animate-pulse bg-accent" />}
        </section>

        {current && (
          <aside ref={inspector} aria-label="实体详情" className="min-w-0 lg:overflow-y-auto lg:pr-3">
            <div className="flex items-center gap-3 pt-1">
              <Mark node={current} size={42} />
              <div className="min-w-0 flex-1">
                <h2 className="break-words text-xl font-bold text-ink">{current.name}</h2>
                <div className="mt-0.5 flex items-center gap-1.5 text-xs text-ink-3">
                  <span className="h-2 w-2 rounded-full" style={{ background: category(current).color }} />
                  {category(current).label}
                </div>
              </div>
              <Link href={`/entities/${encodeURIComponent(current.name)}`}
                className="flex shrink-0 items-center gap-1 text-xs font-medium text-accent-fg hover:underline">
                完整档案 <ArrowUpRight size={14} />
              </Link>
            </div>
            <dl className="my-6 grid grid-cols-3 divide-x divide-line text-center">
              {[
                ["关联事件", current.event_count],
                ["观点热议", current.discourse_count],
                ["开源动态", current.repo_count],
              ].map(([label, value]) => (
                <div key={label} className="flex flex-col-reverse gap-1">
                  <dt className="text-xs text-ink-3">{label}</dt>
                  <dd className="text-xl font-semibold tabular-nums text-ink">{value}</dd>
                </div>
              ))}
            </dl>
            <section className="border-t border-line py-5">
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-ink">关联实体 <span className="ml-1 text-xs font-normal text-ink-3">{neighbors.length}</span></h3>
                <span className="text-xs text-ink-3">共现次数</span>
              </div>
              {neighbors.length === 0 && <p className="pt-2 text-sm text-ink-3">暂无共现记录</p>}
              {neighbors.slice(0, more ? undefined : 5).map(({ node, edge }) => (
                <div key={node.id}>
                  <div className="flex items-center rounded-md hover:bg-subtle">
                    <button type="button" onClick={() => { choose(node.id); adjust(0); }}
                      className="flex h-10 min-w-0 flex-1 items-center gap-2.5 text-left text-[13px] font-medium text-ink hover:text-accent-fg">
                      <Mark node={node} size={22} />
                      <span className="flex-1 truncate">{node.name}</span>
                      <span aria-hidden="true" className="h-1.5 w-[34%] overflow-hidden rounded-full bg-subtle">
                        <span className="block h-full rounded-full bg-accent" style={{ width: `${100 * edge.weight / maxWeight}%` }} />
                      </span>
                    </button>
                    <button type="button" aria-label={`${node.name} 共现 ${edge.weight} 次，查看共同事件`}
                      aria-expanded={edgeId === node.id} title="共同事件"
                      onClick={() => setEdge(edgeId === node.id ? null : node.id)}
                      className="flex h-10 w-14 items-center justify-end gap-2 text-[13px] tabular-nums text-ink-2 hover:text-accent-fg">
                      {edge.weight}
                      <ChevronRight size={14} className={edgeId === node.id ? "rotate-90" : ""} />
                    </button>
                  </div>
                  {edgeId === node.id && (
                    <div className="mb-2 ml-2.5 space-y-2 border-l-2 border-accent/30 py-1 pl-3 text-xs leading-5 text-ink-2">
                      {edge.shared_events.map(ev => (
                        <Link key={ev.id} href={`/events/${ev.id}`} className="line-clamp-2 break-words hover:text-accent-fg">{ev.title_zh}</Link>
                      ))}
                      {!edge.shared_events.length && "暂无事件详情"}
                    </div>
                  )}
                </div>
              ))}
              {neighbors.length > 5 && (
                <button type="button" onClick={() => { setMore(!more); setEdge(null); }} aria-expanded={more}
                  className="mt-2 flex items-center gap-1 text-xs font-medium text-accent-fg">
                  {more ? "收起" : `查看全部 ${neighbors.length} 个实体`}
                  <ChevronDown size={14} className={more ? "rotate-180" : ""} />
                </button>
              )}
            </section>
            <section className="border-t border-line pt-5">
              <h3 className="mb-3 text-sm font-semibold text-ink">热门动态</h3>
              {current.sample_events.length === 0 && <p className="text-sm text-ink-3">暂无相关动态</p>}
              {current.sample_events.map(ev => (
                <Link key={ev.id} href={`/events/${ev.id}`} className="group mb-4 block">
                  <div className="line-clamp-2 break-words text-[13px] font-medium leading-5 text-ink group-hover:text-accent-fg">{ev.title_zh}</div>
                  <div className="mt-1 flex items-center gap-2 text-xs text-ink-3">
                    {(CREDIBILITY_META[ev.credibility_status] ?? CREDIBILITY_META.unverified).label}
                    <span>·</span>{formatRelativeTime(ev.last_activity_at)}
                  </div>
                </Link>
              ))}
            </section>
          </aside>
        )}
      </div>
    </div>
  );
}
