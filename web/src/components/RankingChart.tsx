"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ChevronLeft, ChevronRight, Download, Images } from "lucide-react";
import { logos, modelBrand } from "@/lib/entityLogos";
import type { Board, Row } from "@/components/RankingsClient";

const colors: Record<string, string> = {
  openai: "var(--rank-openai,#334155)", gpt: "var(--rank-openai,#334155)", claude: "#cd694a", anthropic: "#cd694a", google: "#20995e",
  gemini: "#20995e", qwen: "#8056d7", deepseek: "#3567ed", grok: "#58607a", kimi: "#1685d8",
  glm: "#4165be", llama: "#0c85e8", minimax: "#e6506a", mistral: "#e58a11", nvidia: "#72a310",
  morph: "#604bc2", liquid: "#258f95", liquidai: "#258f95", "豆包": "#178faf",
};
const palette = ["#4270cb", "#80883b", "#a35b9c", "#49799c", "#248779", "#b2722c"];
const ink = "rgb(var(--text))";
const muted = "rgb(var(--text-3))";
const line = "rgb(var(--border-strong))";
const surface = "rgb(var(--surface))";

function colorOf(row: Row) {
  const key = modelBrand(row.name, row.organization);
  const hash = [...key].reduce((n, c) => n * 31 + c.charCodeAt(0) | 0, 0);
  return colors[key] || palette[Math.abs(hash) % palette.length];
}

function shortLines(name: string) {
  const parts = name.split(/(?<=[ _-])/);
  let first = parts.shift()!;
  while (parts.length && first.length + parts[0].length <= 16) first += parts.shift();
  const second = first.slice(16) + parts.join("");
  return [first.slice(0, 16).trim(), second.length > 17 ? second.slice(0, 16) + "…" : second.trim()];
}

async function chartImage(svg: SVGSVGElement, title: string, subtitle: string, source: string) {
  const canvas = document.createElement("canvas");
  const clone = svg.cloneNode(true) as SVGSVGElement;
  const width = Math.max(svg.viewBox.baseVal.width + 48, 740);
  const height = svg.viewBox.baseVal.height + 130;
  const offset = (width - svg.viewBox.baseVal.width) / 2;
  clone.setAttribute("viewBox", `${-offset} -76 ${width} ${height}`);
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));
  clone.setAttribute("style", "--text:22 31 49;--text-3:75 90 113;--surface:255 255 255;--border-strong:203 212 226;--accent-fg:27 77 201;--accent-soft:235 242 255");
  clone.querySelectorAll("[data-tip]").forEach(node => node.remove());
  await Promise.all(Array.from(clone.querySelectorAll("image"), async node => {
    const href = node.getAttribute("href");
    if (!href || href.startsWith("data:")) return;
    const response = await fetch(href, { mode: "same-origin" });
    if (!response.ok) throw new Error("logo");
    const bytes = new Uint8Array(await response.arrayBuffer());
    node.setAttribute("href", "data:image/svg+xml;base64," + btoa(Array.from(bytes, b => String.fromCharCode(b)).join("")));
  }));
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    canvas.width = width * 2;
    canvas.height = height * 2;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("canvas");
    ctx.scale(2, 2);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(image, 0, 0, width, height);
    ctx.fillStyle = "#172137";
    ctx.font = "bold 22px sans-serif";
    ctx.fillText("AI HOT  /  " + title, 24, 34, width - 48);
    ctx.fillStyle = "#445470";
    ctx.font = "14px sans-serif";
    ctx.fillText(subtitle, 24, 59, width - 48);
    ctx.font = "13px sans-serif";
    ctx.fillText(source, 24, height - 20, width - 48);
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(), "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}

type ChartProps = {
  tab: Board; rows: Row[]; selected: Row; onSelect: (id: string) => void;
  subtitle: string; source: string; title: string;
};

export function RankingChart({ tab, rows, selected, onSelect, subtitle, source, title }: ChartProps) {
  const svg = useRef<SVGSVGElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const [area, setArea] = useState(880);
  const [pageSize, setPageSize] = useState(12);
  const [page, setPage] = useState(0);
  const [hovered, setHovered] = useState<Row | null>(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const scatter = tab === "value";
  const speed = tab === "speed";
  const heat = tab === "heat";
  const size = scatter || heat ? rows.length : pageSize;
  const start = page * size;
  const visible = rows.slice(start, start + size);
  const compact = area < 620;
  const left = scatter ? 40 : compact ? 52 : 60;
  const right = scatter ? 25 : 12;
  const width = Math.max(area, scatter ? 280 : left + right + visible.length * (compact ? 50 : 52));
  const top = 30;
  const bottom = compact ? 222 : 284;
  const height = bottom + (scatter ? 63 : heat ? 116 : 150);
  const span = width - left - right;
  const step = span / Math.max(visible.length, 1);
  const barWidth = Math.max(16, Math.min(64, step * 0.69));
  const peak = Math.max(scatter ? 0.000001 : 1, ...rows.map(row => row.score));
  const interval = heat ? Math.max(1, Math.ceil(peak / 5)) : tab === "coding" ? 20 : Math.max(1, Math.ceil(peak / 50) * 10);
  const yMin = scatter ? Math.floor(Math.min(...rows.map(r => r.model!.intelligence!)) / 5) * 5 : 0;
  const yMax = scatter ? Math.ceil((Math.max(...rows.map(r => r.model!.intelligence!)) + 1) / 5) * 5 : interval * 5;
  const logCost = scatter && rows[0].score > 0;
  const xMin = logCost ? Math.log10(rows[0].score) - 0.08 : 0;
  const xMax = logCost ? Math.log10(peak) + 0.08 : peak * 1.05;

  useEffect(() => {
    const box = viewport.current!;
    const observer = new ResizeObserver(() => setArea(box.clientWidth));
    observer.observe(box);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 2600);
    return () => window.clearTimeout(timer);
  }, [notice]);

  function pageTo(next: number, count = size) {
    setPage(next);
    setHovered(null);
    viewport.current?.scrollTo({ left: 0 });
    const first = rows[next * count];
    onSelect(first.id);
  }
  async function save(copy: boolean) {
    if (!svg.current || saving) return;
    setSaving(true);
    setNotice("");
    try {
      if (copy && (!navigator.clipboard?.write || !window.ClipboardItem)) throw new Error("clipboard");
      const range = rows.length > size ? `  ·  第 ${start + 1}–${start + visible.length} 项` : "";
      const annotation = scatter ? `  ·  选中 ${selected.name}  $${selected.score} / 智能指数 ${selected.model!.intelligence!}` : "";
      const image = chartImage(svg.current, title + range, subtitle + annotation, source);
      if (copy) {
        await navigator.clipboard.write([new ClipboardItem({ "image/png": image })]);
        setNotice("图表已复制，可直接粘贴");
      } else {
        const url = URL.createObjectURL(await image);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = `AI-HOT-${tab}-${page + 1}.png`;
        anchor.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 10000);
        setNotice("已导出 PNG");
      }
    } catch {
      setNotice(copy ? "未能复制，请下载 PNG" : "未能导出，请重试");
    } finally {
      setSaving(false);
    }
  }

  const ticks = Array.from({ length: 6 }, (_, i) => yMin + (yMax - yMin) * i / 5);
  const xTicks = !logCost ? [0, peak / 2, peak] : Array.from({ length: Math.ceil(xMax) - Math.floor(xMin) + 1 }, (_, i) => i + Math.floor(xMin))
    .flatMap(e => (span / (xMax - xMin) < 142 ? [1] : [1, 2, 5]).map(n => n * Math.pow(10, e)))
    .filter(n => Math.log10(n) >= xMin && Math.log10(n) <= xMax);
  if (scatter && xTicks.length < 2) {
    xTicks.length = 0;
    xTicks.push(rows[0].score);
    if (x(peak) - x(rows[0].score) > 65) xTicks.push(peak);
  }
  const y = (n: number) => bottom - (n - yMin) / (yMax - yMin) * (bottom - top);
  function x(n: number) {
    return left + ((logCost ? Math.log10(n) : n) - xMin) / (xMax - xMin) * span;
  }
  const points = visible.map((row, i) => {
    const cx = scatter ? x(row.score) : left + (i + 0.5) * step;
    const cy = y(scatter ? row.model!.intelligence! : row.score);
    const value = scatter ? `$${row.score} · 智能指数 ${row.model!.intelligence!}` :
      tab === "coding" ? row.score.toFixed(1) + "%" : String(row.score);
    return { row, cx, cy, value, color: colorOf(row) };
  });
  const hover = points.find(p => p.row === hovered);
  const focus = points.find(p => p.row === selected);
  // The PNG must remain useful without hover. Label the selected point and the
  // strongest model at each price, skipping labels that would cover other points.
  const labels: { name: string; x: number; y: number; width: number; point: typeof points[number] }[] = [];
  if (scatter) {
    let best = -Infinity;
    const leaders = points.filter(p => {
      if (p.row.model!.intelligence! <= best) return false;
      best = p.row.model!.intelligence!;
      return true;
    });
    for (const point of new Set([focus, ...leaders.reverse(), ...points])) {
      if (labels.length >= (compact ? 4 : 9)) break;
      if (!point) continue;
      const { cx, cy, row } = point;
      const name = row.name.length > 24 ? row.name.slice(0, 23) + "…" : row.name;
      const w = name.length * 7 + 6;
      const above = Math.min(width - w - 2, Math.max(left, cx - w / 2));
      for (const [lx, ly] of [[cx + 13, cy], [cx - w - 13, cy], [above, cy - 20], [above, cy + 20]]) {
        if (lx < left || lx + w >= width || ly < top - 7 || ly > bottom - 8) continue;
        if (labels.some(l => l.x < lx + w && l.x + l.width > lx && Math.abs(l.y - ly) < 18)) continue;
        if (points.some(p => p.cx > lx - 8 && p.cx < lx + w + 8 && Math.abs(p.cy - ly) < 14)) continue;
        labels.push({ name, x: lx, y: ly, width: w, point });
        break;
      }
    }
  }
  const tip = hover;
  const tipWidth = Math.min(248, width - 18);
  const tipHeight = 58;
  const orderLabel = scatter ? "左上方费用更低、能力更高" : speed ? "输出速度（tokens/s）" :
    tab === "coding" ? "FrontierCode 得分" : "智能指数";
  return (
    <div className="border-t border-line px-3 pb-1 dark:[--rank-openai:#a2afc3] sm:px-5 xl:px-6">
      <div className="flex flex-wrap items-center justify-between gap-1 pb-1 pt-3 text-[13px] text-ink-2">
        <div className="flex flex-wrap items-center gap-3">
          {heat ? <>
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-[#3662dd]" />新闻</span>
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-[#19a993]" />讨论</span>
          </> : <span className="font-semibold text-ink">{orderLabel}</span>}
        </div>
        <div className="flex items-center gap-1">
          {!scatter && !heat &&
            <select value={pageSize} aria-label="每组模型数量" className="h-8 rounded-lg border border-line bg-surface px-1 text-xs"
              onChange={e => { setPageSize(Number(e.target.value)); pageTo(0, Number(e.target.value)); }}>
              {[5, 8, 12, 20, 30].map(n => <option key={n} value={n}>每组 {n} 款</option>)}
            </select>}
          <button type="button" disabled={saving} className="inline-flex h-8 items-center gap-1.5 rounded-lg px-1 font-medium text-accent-fg hover:bg-subtle sm:px-2" onClick={() => void save(true)}>
            {notice.startsWith("图表已") ? <Check size={15} /> : <Images size={15} />}复制图片
          </button>
          <button type="button" disabled={saving} className="tool-button h-8 w-8" title="下载 PNG" aria-label="下载 PNG" onClick={() => void save(false)}><Download size={16} /></button>
        </div>
      </div>
      {notice && <p role="status" className="pt-1 text-right text-xs text-accent-fg">{notice}</p>}
      <div ref={viewport} className="overflow-x-auto overscroll-x-contain [scrollbar-width:thin]" onMouseLeave={() => setHovered(null)}>
        <svg ref={svg} width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="group" aria-label={title + "图表"}
          className="block max-w-none" fontFamily="'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif" fontSize="12">
          {ticks.map(n => (
            <g key={n}>
              <line x1={left} x2={width - right} y1={y(n)} y2={y(n)} stroke={line} strokeDasharray={n === 0 ? "0" : "2 4"} />
              <text x={left - 10} y={y(n) + 4} fill={muted} textAnchor="end">{n}{tab === "coding" ? "%" : ""}</text>
            </g>
          ))}
          {scatter && <>
            {xTicks.map(n => (
              <g key={n}>
                <line x1={x(n)} x2={x(n)} y1={top} y2={bottom} stroke={line} strokeDasharray="2 4" />
                <text x={x(n)} y={bottom + 21} fill={muted} textAnchor="middle">{"$" + Number(n.toPrecision(4))}</text>
              </g>
            ))}
            <text x={left} y={16} fill={muted}>智能指数 ↑</text>
            <text x={left + span / 2} y={height - 12} fill={muted} textAnchor="middle">每任务成本（美元{logCost ? " · 对数轴" : ""}）</text>
          </>}
          {points.map(({ row, cx, cy, value, color }) => {
            const active = row === selected;
            const logo = logos[modelBrand(row.name, row.organization)]?.src;
            const label = shortLines(row.name);
            const emphasized = row === hovered || active;
            return (
              <g key={row.id} role="button" tabIndex={0} aria-pressed={active}
                aria-label={`${row.rank ? "第 " + row.rank + " 名，" : ""}${row.name}，${value}${speed ? " tokens/s" : ""}`}
                onClick={() => { onSelect(row.id); setHovered(null); }}
                onMouseEnter={() => setHovered(row)} onMouseLeave={() => setHovered(null)}
                onFocus={() => setHovered(row)} onBlur={() => setHovered(null)}
                onKeyDown={e => {
                  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(row.id); }
                }}
                style={{ cursor: "pointer" }}>
                {scatter ? <>
                  <circle cx={cx} cy={cy} r={10} fill="transparent" />
                  <circle cx={cx} cy={cy} r={emphasized ? 6.5 : 5} fill={color} stroke={surface} strokeWidth="1.4" />
                </> : <>
                  <rect x={cx - step / 2} y={2} width={step} height={bottom + 36} rx={7}
                    fill={emphasized ? "rgb(var(--accent-soft))" : "transparent"} fillOpacity={emphasized ? 0.74 : 0} />
                  {row.series ? <>
                    <rect x={cx - barWidth / 2} y={cy} width={barWidth} height={bottom - cy} rx="4" fill="#19a993" />
                    <rect x={cx - barWidth / 2} y={y(row.series.news)} width={barWidth} height={bottom - y(row.series.news)} rx="2" fill="#3662dd" />
                  </> : (
                    <rect x={cx - barWidth / 2} y={cy} width={barWidth} height={bottom - cy} rx="4" fill={color} />
                  )}
                  <text x={cx} y={cy - 8} fill={ink} textAnchor="middle" fontWeight="650" fontSize={step < 61 ? 11 : 13}>{value}</text>
                  {logo ? <>
                    <rect x={cx - 12} y={bottom + 7} width="24" height="24" rx={6} fill="white" />
                    <image href={logo} x={cx - 9.5} y={bottom + 9.5} width="19" height="19" />
                  </> : <text x={cx} y={bottom + 24} fill={color} fontWeight="700" textAnchor="middle">{row.name.slice(0, 1)}</text>}
                  <text transform={`translate(${cx + 3},${bottom + 44}) rotate(-55)`} textAnchor="end"
                    fontWeight={active ? "700" : "500"} fill={active ? "rgb(var(--accent-fg))" : ink}>
                    <tspan x="0">{label[0]}</tspan>{label[1] && <tspan x={0} dy={14}>{label[1]}</tspan>}
                  </text>
                </>}
              </g>
            );
          })}
          {labels.map(({ name, x, y, width: w, point }) => (
            <g key={point.row.id} pointerEvents="none">
              <line x1={point.cx} y1={point.cy} x2={Math.max(x, Math.min(x + w - 6, point.cx))} y2={y} stroke={point.color} strokeOpacity="0.72" />
              <text x={x} y={y + 4} fontSize="11.5" stroke={surface} strokeWidth="3.5" paintOrder="stroke"
                fontWeight={point === focus ? 700 : 500} fill={point === focus ? "rgb(var(--accent-fg))" : ink}>{name}</text>
            </g>
          ))}
          {scatter && focus && <circle cx={focus.cx} cy={focus.cy} r="9" stroke={ink} strokeWidth="1.8" fill="none" pointerEvents="none" />}
          {tip && (
            <g data-tip="true" pointerEvents="none" transform={`translate(${Math.max(4, Math.min(width - tipWidth - 4, tip.cx - tipWidth / 2))},${tip.cy < 83 ? tip.cy + 18 : tip.cy - tipHeight - 18})`}>
              <rect width={tipWidth} height={tipHeight} rx={9} fill="#172237" stroke="#45546d" />
              <text x={12} y={22} fill="white" fontWeight="600">{tip.row.rank && `#${tip.row.rank}　`}{tip.row.name.length > 27 ? tip.row.name.slice(0, 26) + "…" : tip.row.name}</text>
              <text x={12} y={43} fill="#dbe6fc">
                {heat ? tip.row.organization : speed ? tip.value + " tokens/s"
                  : scatter ? tip.value : tip.value + "  ·  " + (tip.row.organization || "机构未标注").slice(0, 22)}
              </text>
            </g>
          )}
        </svg>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3.5 text-xs text-ink-3">
        <span>{width > area + 1 ? "左右滑动，点击看详情" : scatter ? "选择散点查看模型与报价" : "选择模型查看详情"}</span>
        <div className="flex items-center gap-2 tabular-nums">
          {rows.length > size && <button type="button" className="tool-button h-8 w-8 disabled:opacity-35" disabled={!page} onClick={() => pageTo(page - 1)} aria-label="上一组"><ChevronLeft size={15} /></button>}
          {start + 1} – {start + visible.length} / {rows.length}
          {rows.length > size && <button type="button" className="tool-button h-8 w-8 disabled:opacity-35" disabled={start + size >= rows.length} onClick={() => pageTo(page + 1)} aria-label="下一组"><ChevronRight size={15} /></button>}
        </div>
      </div>
    </div>
  );
}
