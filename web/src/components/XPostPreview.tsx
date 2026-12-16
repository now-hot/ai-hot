"use client";

import { useEffect, useState } from "react";
import { ArrowUpRight, Check, Copy, Download, Plus, Scissors, Trash2 } from "lucide-react";
import { copyImage, imageFilename, type StudioImage } from "@/lib/studioMedia";

export const X_LIMIT = 280;
export const divider = "\n---\n";
const action = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-2 text-[13px] font-medium hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-40";

export function readParts(content: string): string[] {
  const text = content.replace(/\r\n/g, "\n");
  if (/^---[ \t]*$/m.test(text)) {
    // Split on the line only. Adjacent dividers represent an empty post.
    const parts = text.split(/^---[ \t]*$/m).map(part => part.replace(/^\n|\n$/g, ""));
    // Normalize a fully numbered import before editing or reordering the thread.
    return parts.every((part, i) => part.trimStart().startsWith((i + 1) + "/" + parts.length + " "))
      ? parts.map(part => part.trimStart().replace(/^\d+\/\d+ /, ""))
      : parts;
  }
  // Earlier drafts included a redundant heading and numbered paragraphs, sometimes skipping 4/.
  const legacy = text.replace(/^# [^\n]+\n+(?:> 创作切入点：[^\n]*\n+)?(?=1\/\d* )/, "");
  if (/^1\/\d* /.test(legacy) && /\n2\/\d* /.test(legacy)) {
    return legacy.replace(/^1\/\d* /, "").split(/\n+\d+\/\d* /);
  }
  return [text];
}

// Estimate X's standard weighted limit. Treat links and emoji clusters as indivisible.
const graphemes = typeof Intl.Segmenter === "function" ? new Intl.Segmenter(undefined, { granularity: "grapheme" }) : null;
function* units(text: string) {
  for (const piece of text.split(/(https?:\/\/[^\s，。！？；、<>]+)/gi)) {
    if (/^https?:\/\//i.test(piece)) {
      yield { text: piece, weight: 23 };
      continue;
    }
    for (const part of graphemes?.segment(piece) ?? piece) {
      const cluster = typeof part === "string" ? part : part.segment;
      const normalized = cluster.normalize("NFC");
      const weight = /[\p{Extended_Pictographic}\p{Regional_Indicator}\u20e3]/u.test(normalized)
        ? 2
        : Array.from(normalized).reduce((n, c) => n + (/[\u0000-\u10ff\u2000-\u200d\u2010-\u201f\u2032-\u2037]/u.test(c) ? 1 : 2), 0);
      yield { text: cluster, weight };
    }
  }
}

function lengthOf(text: string) {
  let total = 0;
  for (const unit of units(text)) total += unit.weight;
  return total;
}

function splitLong(text: string, budget: number): string[] {
  const tokens = Array.from(units(text));
  const result = [];
  let start = 0;
  while (start < tokens.length) {
    let end = start, boundary = start, weight = 0;
    while (end < tokens.length && weight + tokens[end].weight <= budget) {
      weight += tokens[end].weight;
      if (weight > budget / 2 && /[\s。！？!?；]/.test(tokens[end].text)) boundary = end + 1;
      end++;
    }
    if (end < tokens.length && boundary > start) end = boundary;
    end = Math.max(end, start + 1);
    result.push(tokens.slice(start, end).map(t => t.text).join(""));
    start = end;
  }
  return result.length ? result : [""];
}

// The same numbered strings go to X, the clipboard and the downloadable package.
export function xPosts(parts: string[]) {
  const numbered = parts.length > 1 && parts.every((part, i) => part.trimStart().startsWith((i + 1) + "/" + parts.length + " "));
  return parts.map((part, i) => {
    const prefix = parts.length > 1 ? (i + 1) + "/" + parts.length + " " : "";
    const body = (numbered ? part.trimStart().slice(prefix.length) : part).trim().normalize("NFC");
    const text = body ? prefix + body : "";
    return { prefix, text, length: lengthOf(text) };
  });
}

export function XPostPreview({ content, thread, onChange, images, disabled = false }: {
  content: string;
  thread: boolean;
  onChange: (content: string, positions?: number[]) => void;
  images: StudioImage[];
  disabled?: boolean;
}) {
  const parts = thread ? readParts(content) : [content];
  const [copied, setCopied] = useState<number | null>(null);
  const [imageNotice, setImageNotice] = useState("");
  const posts = xPosts(parts);
  useEffect(() => {
    if (copied === null) return;
    const timer = window.setTimeout(() => setCopied(null), 1700);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copy(index: number, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(index);
    } catch {
      window.prompt("请手动复制", text);
    }
  }

  function update(next: string[], positions?: number[]) {
    setCopied(null);
    onChange(next.join(divider), positions);
  }

  function split() {
    // Reserve space for both numbers even when the split increases the digit count.
    const maxParts = parts.length + posts.reduce((sum, p) => sum + Math.ceil(p.length / 100), 0);
    const budget = X_LIMIT - String(maxParts).length * 2 - 2;
    const next: string[] = [];
    const positions = parts.map(part => {
      const first = next.length + 1;
      next.push(...(lengthOf(part) > budget ? splitLong(part, budget) : [part]));
      return first;
    });
    update(next, positions);
  }

  const hasOverflow = posts.some(post => post.length > X_LIMIT);
  return (
    <section aria-label={thread ? "X 串帖" : "X 单帖"} className="min-w-0">
      {images.length > 0 && (
        <p className="pb-2 text-xs leading-5 text-ink-2">X 起草仅带入文字。先粘贴帖子，再逐张复制配图或下载后上传。</p>
      )}
      {images.some(image => image.after < 1 || image.after > parts.length) &&
        <p className="pb-2 text-xs text-amber-700 dark:text-amber-300">有配图未关联帖子，请在「图文编排」重新分配。</p>}
      {thread && (
        <div className="flex flex-wrap items-center justify-between gap-1 border-b border-line pb-2">
          <span className="text-sm font-semibold text-ink">串帖 · {parts.length} 条</span>
          <div className="flex flex-wrap items-center gap-1">
            {hasOverflow && <button type="button" disabled={disabled} onClick={split}
              className={action + " text-accent-fg"}><Scissors size={15} />拆分超长帖</button>}
            <button type="button" disabled={disabled || posts.some(p => !p.text)} className={action}
              onClick={() => void copy(-1, posts.map(p => p.text).join("\n\n"))}>
              {copied === -1 ? <Check size={15} /> : <Copy size={15} />}{copied === -1 ? "已复制" : "复制整串"}
            </button>
          </div>
        </div>
      )}
      <ol className="divide-y divide-line">
        {posts.map(({ prefix, text, length }, index) => (
          <li key={index} className="min-w-0 space-y-2 py-3">
            <div className="flex items-center justify-between gap-2 text-[13px]">
              <span className="font-semibold tabular-nums text-ink">{prefix || (thread ? "第 1 条" : "X 单帖")}</span>
              <span aria-live="polite" className={length > X_LIMIT ? "font-medium text-rose-600 dark:text-rose-300" : "tabular-nums text-ink-3"}>
                估算 {length} / {X_LIMIT}{length > X_LIMIT && " · 超出 " + (length - X_LIMIT)}
              </span>
            </div>
            <textarea aria-label={"第 " + (index + 1) + " 条帖子"} value={parts[index]}
              disabled={disabled} rows={Math.max(3, Math.min(10, Math.ceil(length / 66) + parts[index].split("\n").length))}
              onChange={e => update(parts.map((part, i) => i === index ? e.target.value : part))}
              className="block w-full resize-y rounded-lg border border-line bg-surface p-3 text-[15px] leading-6 text-ink focus:border-accent focus:outline-none" />
            {images.filter(image => image.after === index + 1 && image.src).map((image, i) => (
              <div key={image.id} className="flex flex-wrap items-center gap-2">
                <img src={image.src} alt={image.card?.text || image.name} className="max-h-56 w-full rounded-lg bg-subtle object-contain" />
                <span role="status" className="mr-auto text-xs text-ink-2">{imageNotice.startsWith(image.id + ":") ? imageNotice.slice(image.id.length + 1) : `配图 ${i + 1}`}</span>
                <button type="button" className={action + " text-accent-fg"} onClick={async () => {
                  try {
                    await copyImage(image.src);
                    setImageNotice(image.id + ":图片已复制");
                  } catch {
                    setImageNotice(image.id + ":请下载图片后上传");
                  }
                }}><Copy size={14} />复制图片</button>
                <a className={action} href={image.src} download={imageFilename(image)}><Download size={14} />下载</a>
              </div>
            ))}
            <div className="flex flex-wrap items-center justify-end gap-1">
              {parts.length > 1 && <button type="button" disabled={disabled} className={action + " mr-auto text-ink-3"}
                aria-label={"移除第 " + (index + 1) + " 条"} title="移除此条"
                onClick={() => {
                  if (!text || window.confirm("移除第 " + (index + 1) + " 条？")) {
                    update(parts.filter((_, i) => i !== index), parts.map((_, i) => i === index ? 0 : i < index ? i + 1 : i));
                  }
                }}><Trash2 size={15} /></button>}
              <button type="button" className={action} disabled={disabled || !text} onClick={() => void copy(index, text)}>
                {copied === index ? <Check size={15} /> : <Copy size={15} />}{copied === index ? "已复制" : "复制"}
              </button>
              <button type="button" className={action + " border border-line-strong px-3"}
                disabled={disabled || !text || length > X_LIMIT}
                onClick={() => window.open("https://x.com/intent/tweet?" + new URLSearchParams({ text }), "_blank", "noopener,noreferrer")}>
                在 X 起草<ArrowUpRight size={15} />
              </button>
            </div>
          </li>
        ))}
      </ol>
      {thread && <button type="button" className={action + " text-accent-fg"} disabled={disabled || !posts.at(-1)?.text}
        onClick={() => update([...parts, ""])}><Plus size={15} />新增一帖</button>}
    </section>
  );
}
