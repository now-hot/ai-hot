"use client";

import { useState } from "react";
import { Check, Copy, ImageDown, Share2 } from "lucide-react";
import { CATEGORY_LABELS, CREDIBILITY_META } from "@/lib/api";

export interface ShareableEventInfo {
  id: string;
  slug?: string;
  title: string;
  title_zh?: string | null;
  summary?: string | null;
  summary_zh?: string | null;
  category: string;
  credibility_status: string;
  heat_score: number;
  importance_score?: number;
  source_count: number;
  source_names?: string[];
  entities_json?: string[];
}

function wrapLines(ctx: CanvasRenderingContext2D, text: string, maxWidth: number, maxLines: number): string[] {
  const lines: string[] = [];
  let current = "";
  for (const ch of text) {
    if (ch === "\n") {
      if (current.trim()) lines.push(current.trim());
      current = "";
      if (lines.length >= maxLines) break;
      continue;
    }
    const candidate = current + ch;
    if (ctx.measureText(candidate).width > maxWidth && current) {
      lines.push(current.trim());
      current = ch;
      if (lines.length >= maxLines) break;
    } else {
      current = candidate;
    }
  }
  if (current.trim() && lines.length < maxLines) {
    lines.push(current.trim());
  }
  if (lines.length === maxLines && text.length > lines.join("").length + 2) {
    lines[maxLines - 1] = lines[maxLines - 1].slice(0, -1) + "…";
  }
  return lines;
}

function buildShareCopy(event: ShareableEventInfo): string {
  const title = (event.title_zh || event.title).trim();
  const summary = (event.summary_zh || event.summary || "").replace(/\s+/g, " ").trim().slice(0, 120);
  const cred = CREDIBILITY_META[event.credibility_status]?.label || "行业情报";
  const srcLabel = event.source_names?.[0]
    ? `${event.source_names[0]}${event.source_count > 1 ? ` 等 ${event.source_count} 源` : ""}`
    : `${event.source_count} 个独立信源`;
  const origin = typeof window !== "undefined" ? window.location.origin : "https://aihot.toolscc.xyz";
  const url = `${origin}/events/${encodeURIComponent(event.id)}`;

  const lines = [`【${cred}】${title}`];
  if (summary && summary.toLowerCase() !== title.toLowerCase()) {
    lines.push(summary);
  }
  lines.push(`来源：${srcLabel} ｜ 热度 ${Math.round(event.heat_score)}`);
  lines.push(`${url} via @nowXono`);
  return lines.join("\n");
}

function downloadShareCard(event: ShareableEventInfo): void {
  const canvas = document.createElement("canvas");
  canvas.width = 1200;
  canvas.height = 630;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  // Editorial dark gradient background
  const bg = ctx.createLinearGradient(0, 0, 1200, 630);
  bg.addColorStop(0, "#0b1120");
  bg.addColorStop(0.55, "#111b33");
  bg.addColorStop(1, "#1e1b4b");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 1200, 630);

  // Subtle decorative glow
  const glow = ctx.createRadialGradient(1040, 110, 20, 1040, 110, 340);
  glow.addColorStop(0, "rgba(56, 189, 248, 0.25)");
  glow.addColorStop(1, "rgba(56, 189, 248, 0)");
  ctx.fillStyle = glow;
  ctx.fillRect(680, 0, 520, 460);

  // Inner card border
  ctx.strokeStyle = "rgba(148, 163, 184, 0.22)";
  ctx.lineWidth = 2;
  ctx.strokeRect(36, 36, 1128, 558);

  // Top badge row
  const cred = CREDIBILITY_META[event.credibility_status]?.label || "行业情报";
  const cat = CATEGORY_LABELS[event.category] || event.category;
  ctx.font = "600 22px system-ui, -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif";
  ctx.fillStyle = "#38bdf8";
  ctx.fillText(`AI HOT  ·  ${cred}  ·  ${cat}`, 76, 108);

  // Heat pill top-right
  const heatText = `热度 ${Math.round(event.heat_score)}  |  ${event.source_count} 源`;
  ctx.fillStyle = "#fbbf24";
  ctx.textAlign = "right";
  ctx.fillText(heatText, 1124, 108);
  ctx.textAlign = "left";

  // Main headline
  const title = (event.title_zh || event.title).trim();
  ctx.fillStyle = "#f8fafc";
  ctx.font = "700 44px system-ui, -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif";
  const titleLines = wrapLines(ctx, title, 1040, 3);
  let y = 192;
  for (const ln of titleLines) {
    ctx.fillText(ln, 76, y);
    y += 60;
  }

  // Summary excerpt
  const summary = (event.summary_zh || event.summary || "").replace(/\s+/g, " ").trim();
  if (summary && summary.toLowerCase() !== title.toLowerCase()) {
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "400 25px system-ui, -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif";
    const sumLines = wrapLines(ctx, summary, 1040, 3);
    y += 16;
    for (const ln of sumLines) {
      ctx.fillText(ln, 76, y);
      y += 38;
    }
  }

  // Entities tags
  const ents = (event.entities_json || []).slice(0, 5);
  if (ents.length > 0) {
    ctx.font = "500 20px system-ui, -apple-system, 'PingFang SC', sans-serif";
    ctx.fillStyle = "#94a3b8";
    ctx.fillText(ents.map((e) => `#${e}`).join("   "), 76, 504);
  }

  // Footer divider + source & brand attribution
  ctx.strokeStyle = "rgba(148, 163, 184, 0.25)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(76, 526);
  ctx.lineTo(1124, 526);
  ctx.stroke();

  const srcText = event.source_names?.length
    ? `来源：${event.source_names.slice(0, 3).join(" / ")}`
    : `多源事实追踪（${event.source_count} 个信源）`;
  ctx.fillStyle = "#94a3b8";
  ctx.font = "500 20px system-ui, -apple-system, 'PingFang SC', sans-serif";
  ctx.fillText(srcText.slice(0, 60), 76, 566);

  ctx.textAlign = "right";
  ctx.fillStyle = "#e2e8f0";
  ctx.fillText("aihot.toolscc.xyz  ·  @nowXono", 1124, 566);

  const link = document.createElement("a");
  const slugSafe = (event.slug || event.id).replace(/[^a-zA-Z0-9_-]/g, "").slice(0, 32) || "event";
  link.download = `aihot-card-${slugSafe}.png`;
  link.href = canvas.toDataURL("image/png");
  link.click();
}

export function ShareEventControl({
  event,
  compact = false,
}: {
  event: ShareableEventInfo;
  compact?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [downloaded, setDownloaded] = useState(false);

  async function handleCopy() {
    const text = buildShareCopy(event);
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Fallback textarea copy
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    }
  }

  function handleCard() {
    downloadShareCard(event);
    setDownloaded(true);
    window.setTimeout(() => setDownloaded(false), 1800);
  }

  if (compact) {
    return (
      <div className="inline-flex items-center gap-1">
        <button
          type="button"
          onClick={() => void handleCopy()}
          title="复制分享文案（含链接与 @nowXono）"
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-ink-3 transition hover:bg-subtle hover:text-accent-fg"
        >
          {copied ? <Check className="h-3 w-3 text-emerald-500" /> : <Share2 className="h-3 w-3" />}
          {copied ? "已复制" : "分享"}
        </button>
        <button
          type="button"
          onClick={handleCard}
          title="生成并下载分享图卡 (PNG)"
          className="inline-flex items-center rounded-md p-1 text-ink-3 transition hover:bg-subtle hover:text-accent-fg"
        >
          {downloaded ? <Check className="h-3 w-3 text-emerald-500" /> : <ImageDown className="h-3 w-3" />}
        </button>
      </div>
    );
  }

  return (
    <div className="inline-flex items-center gap-1.5">
      <button
        type="button"
        onClick={() => void handleCopy()}
        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-subtle px-2.5 text-xs font-medium text-ink-2 transition hover:border-line-strong hover:text-ink"
      >
        {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
        {copied ? "已复制分享文案" : "复制分享文案"}
      </button>
      <button
        type="button"
        onClick={handleCard}
        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-subtle px-2.5 text-xs font-medium text-ink-2 transition hover:border-line-strong hover:text-ink"
      >
        {downloaded ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <ImageDown className="h-3.5 w-3.5" />}
        {downloaded ? "图卡已下载" : "生成分享图"}
      </button>
    </div>
  );
}
