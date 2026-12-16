"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, X } from "lucide-react";
import type { GeneratedPost } from "@/lib/types";

export type DraftRange = { start: number; text: string };

// Textareas count UTF-16 offsets and normalize CRLF. The revision API counts Unicode code points.
export function draftRange(body: string, from: number, to: number): DraftRange | null {
  if (from < 0 || to <= from) return null;
  const normalized = body.replace(/\r\n?/g, "\n");
  if (to > normalized.length) return null;
  const picked = normalized.slice(from, to);
  if (!picked.trim()) return null;
  const left = from + picked.length - picked.trimStart().length;
  const right = left + picked.trim().length;
  const rawIndex = (n: number) => {
    if (!body.includes("\r\n")) return n;
    let i = 0;
    for (let j = 0; j < n; j++) i += body[i] === "\r" && body[i + 1] === "\n" ? 2 : 1;
    return i;
  };
  const at = rawIndex(left);
  return { start: Array.from(body.slice(0, at)).length, text: body.slice(at, rawIndex(right)) };
}

export function revisionExcerpt(body: string, range: DraftRange) {
  const chars = Array.from(body);
  const size = Array.from(range.text).length;
  const end = range.start + size;
  if (range.start < 0 || !range.text.trim() || chars.slice(range.start, end).join("") !== range.text) {
    throw new Error("正文已变化，请重新选中要改的文字。");
  }
  if (size > 12000) throw new Error("一次最多改写 12000 字，请缩小选区。");
  return { before: chars.slice(Math.max(0, range.start - 160), range.start).join(""),
    selected: range.text, after: chars.slice(end, end + 160).join("") };
}

export function replaceExcerpt(body: string, range: DraftRange, reply: string, title = "") {
  const excerpt = revisionExcerpt(body, range);
  let fragment = "";
  try {
    const result = JSON.parse(reply.trim().replace(/^\x60{3}(?:json)?\s*([\s\S]*?)\s*\x60{3}$/i, "$1"));
    if (typeof result?.replacement === "string" && Object.keys(result).length === 1 && Array.from(result.replacement).length <= 12000) {
      fragment = result.replacement.trim();
    }
  } catch { /* An incomplete result must never replace an author's selection. */ }
  const before = excerpt.before.trim(), after = excerpt.after.trim();
  const lines = fragment.split(/\r?\n/);
  if (!fragment || /^(?:\{\s*"|\x60{3}json|<think>)/i.test(fragment) ||
    (before && !range.text.includes(before) && (lines[0] === before.split("\n").at(-1) || (before.length >= 8 && fragment.startsWith(before)))) ||
    (after && !range.text.includes(after) && (lines.at(-1) === after.split("\n")[0] || (after.length >= 8 && fragment.endsWith(after)))) ||
    (title && lines[0].replace(/^#+\s*/, "") === title && !range.text.includes(title)) ||
    (body.trim() !== range.text && fragment.includes(body.trim()))) {
    throw new Error("AI 没有单独返回所选片段，原稿已保留。请重试。");
  }
  if (fragment === range.text) throw new Error("AI 没有改动选中文字，试试更具体的要求。");
  const at = Array.from(body).slice(0, range.start).join("").length;
  return { fragment, content_md: body.slice(0, at) + fragment + body.slice(at + range.text.length) };
}

// Follow explicit links in both directions. A deleted parent can still connect two siblings.
export function studioVersions(posts: GeneratedPost[], active: GeneratedPost): GeneratedPost[] {
  const drafts = new Map([[active.id, active]]);
  for (const post of posts) if (post.id && !drafts.has(post.id)) drafts.set(post.id, post);
  const children = new Map<string, string[]>();
  for (const post of drafts.values()) {
    const parent = post.metadata_json?.parent_post_id;
    if (typeof parent !== "string" || !parent.trim()) continue;
    const group = children.get(parent) || [];
    group.push(post.id);
    children.set(parent, group);
  }
  const connected = new Set([active.id]);
  const result: GeneratedPost[] = [];
  for (const id of connected) {
    const post = drafts.get(id);
    if (post) result.push(post);
    const parent = post?.metadata_json?.parent_post_id;
    if (typeof parent === "string" && parent.trim()) connected.add(parent);
    for (const child of children.get(id) || []) connected.add(child);
  }
  return result.sort((a, b) => (Date.parse(a.created_at) || 0) - (Date.parse(b.created_at) || 0)
    || a.id.localeCompare(b.id));
}

type Row = { before?: string; after?: string };

function paragraphs(text: string) {
  if (!text) return [];
  const blocks = text.replace(/\r\n?/g, "\n").split("\n\n");
  // Bound both the alignment table and DOM size even for pasted books.
  const stride = Math.ceil(blocks.length / 320);
  if (stride <= 1) return blocks;
  const groups: string[] = [];
  for (let i = 0; i < blocks.length; i += stride) groups.push(blocks.slice(i, i + stride).join("\n\n"));
  return groups;
}

// Anchor edits to unchanged paragraphs so inserting a lead doesn't mark the rest as rewritten.
export function compareDrafts(before: string, after: string): Row[] {
  const a = paragraphs(before), b = paragraphs(after);
  const matches = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      matches[i][j] = a[i] === b[j] ? 1 + matches[i + 1][j + 1] : Math.max(matches[i + 1][j], matches[i][j + 1]);
    }
  }
  const rows: Row[] = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    const startA = i, startB = j;
    while (i < a.length && j < b.length && a[i] !== b[j]) {
      if (matches[i + 1][j] >= matches[i][j + 1]) i++;
      else j++;
    }
    if (i === a.length || j === b.length) { i = a.length; j = b.length; }
    for (let k = 0; startA + k < i || startB + k < j; k++) {
      rows.push({ before: startA + k < i ? a[startA + k] : undefined, after: startB + k < j ? b[startB + k] : undefined });
    }
    if (i < a.length && j < b.length) rows.push({ before: a[i++], after: b[j++] });
  }
  return rows;
}

function ComparisonRow({ row: { before, after }, title = false }: { row: Row; title?: boolean }) {
  const same = before === after;
  const left = same ? [] : Array.from(before || ""), right = same ? [] : Array.from(after || "");
  let start = 0, end = 0;
  const size = Math.min(left.length, right.length);
  while (start < size && left[start] === right[start]) start++;
  while (end < size - start && left.at(-1 - end) === right.at(-1 - end)) end++;
  return (
    <div className={"grid gap-2 whitespace-pre-wrap [overflow-wrap:anywhere] sm:grid-cols-2 sm:gap-5 " + (title ? "text-base font-semibold" : "text-sm leading-7")}>
      {[before, after].map((text, index) => {
        const chars = index === 0 ? left : right;
        const changed = chars.slice(start, chars.length - end).join("");
        return (
          <p key={index} className={"min-w-0 rounded-md px-2 py-1 " + (same ? index ? "hidden sm:block" : ""
            : index ? "bg-emerald-500/[.06]" : "bg-rose-500/[.06]")}>
            {!same && <span className="block text-xs font-medium text-ink-2 sm:hidden">{index ? "当前稿" : "对比稿"}</span>}
            {text === undefined ? <span className="text-xs text-ink-3">{index ? "当前稿无此段" : "对比稿无此段"}</span>
              : !text && title ? "无标题" : !changed ? text : <>
                {chars.slice(0, start).join("")}
                <mark className={index ? "bg-emerald-500/20 text-ink" : "bg-rose-500/20 text-ink"}>{changed}</mark>
                {chars.slice(chars.length - end).join("")}
              </>}
          </p>
        );
      })}
    </div>
  );
}

type Props = {
  versions: GeneratedPost[];
  active: GeneratedPost;
  onOpen: (post: GeneratedPost) => void;
  onClose: () => void;
  platformName: (id: string) => string;
};

export function StudioVersions({ versions, active, onOpen, onClose, platformName }: Props) {
  const [selectedId, setSelectedId] = useState(active.metadata_json?.parent_post_id);
  const [changesOnly, setChangesOnly] = useState(false);
  const selection = useRef<HTMLButtonElement>(null);
  const options = versions.filter(p => p.id !== active.id);
  const selected = options.find(p => p.id === selectedId) || options.at(-1);
  const numbers = new Map(versions.map((p, i) => [p.id, i + 1]));
  const rows = useMemo(() => compareDrafts(selected?.content_md || "", active.content_md), [selected?.content_md, active.content_md]);
  const titleChanged = selected?.title !== active.title;
  const changes = rows.filter(row => row.before !== row.after);
  const identical = !titleChanged && !changes.length;
  useEffect(() => {
    selection.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [selected?.id]);

  return (
    <section className="flex max-h-[88dvh] min-w-0 flex-col overflow-y-auto overscroll-contain bg-surface text-ink" aria-label="稿件版本">
      <header className="flex shrink-0 items-center gap-2 px-3 pt-2 sm:px-5 sm:pt-3">
        <h2 className="mr-auto font-semibold">版本对比</h2>
        {selected && <label className="flex min-h-9 cursor-pointer items-center gap-1.5 text-[13px] text-ink-2">
          <input type="checkbox" checked={changesOnly} onChange={e => setChangesOnly(e.target.checked)} className="accent-accent" />只看变化
        </label>}
        <button type="button" className="tool-button" aria-label="关闭版本对比" onClick={onClose}><X size={17}/></button>
      </header>
      {!selected ? <p className="p-5 text-sm text-ink-2">暂无其他版本。AI 改稿后可在这里比较。</p> : <>
        <ol className="flex shrink-0 gap-2 overflow-x-auto overscroll-x-contain border-b border-line px-3 py-3 sm:px-5" aria-label="版本记录">
          {versions.map(post => {
            const parent = post.metadata_json?.parent_post_id;
            const number = numbers.get(post.id);
            const current = post.id === active.id;
            const comparing = post.id === selected.id;
            const instruction = (post.metadata_json?.selection_only ? "选段 · " : "") +
              (post.extra_instruction?.trim() || (parent ? "AI 改稿" : post.title || "初稿"));
            return <li key={post.id} className="w-44 shrink-0 sm:w-52">
              <button type="button" aria-pressed={comparing} aria-current={current} disabled={current}
                ref={comparing ? selection : null} aria-label={current ? "当前第 " + number + " 版" : "对比第 " + number + " 版"}
                className="block w-full space-y-1 rounded-lg border border-line px-3 py-2 text-left text-[13px] hover:bg-subtle aria-pressed:border-accent aria-pressed:bg-accent-soft"
                onClick={() => setSelectedId(post.id)}>
                <span className="flex items-center gap-1.5">
                  <strong className="shrink-0 text-accent-fg">第 {number} 版</strong>
                  <span className="truncate">{platformName(post.platform)}</span>
                  {current && <span className="ml-auto shrink-0 text-xs text-ink-2">当前</span>}
                </span>
                <span className="block truncate text-xs text-ink-2" title={instruction}>{parent && numbers.has(parent) && "从第 " + numbers.get(parent) + " 版 · "}{instruction}</span>
              </button>
            </li>;
          })}
        </ol>
        <div key={selected.id + changesOnly} className="min-h-24 overflow-y-auto overscroll-contain px-3 pb-5 sm:px-5">
          <div className="sticky top-0 z-10 mb-1 grid grid-cols-2 gap-2 border-b border-line bg-surface py-3 text-[13px] sm:gap-5">
            {[selected, active].map((draft, i) => <div key={draft.id} className="min-w-0 px-2">
              <p className="font-semibold">{i ? "当前稿" : "对比稿"} · 第 {numbers.get(draft.id)} 版</p>
              <p className="truncate text-xs text-ink-2">{platformName(draft.platform)} · {Array.from(draft.content_md.trim()).length} 字</p>
            </div>)}
          </div>
          {[selected, active].map((draft, i) => draft.extra_instruction?.trim() && (
            <details key={draft.id} className="group px-2 py-1.5 text-xs leading-5 text-ink-2">
              <summary className="cursor-pointer truncate">{i ? "当前稿" : "对比稿"}要求<span className="group-open:hidden"> · {draft.extra_instruction}</span></summary>
              <p className="whitespace-pre-wrap py-1 [overflow-wrap:anywhere]">{draft.extra_instruction}</p>
            </details>
          ))}
          <div className="mt-2 space-y-3">
            {identical && <p role="status" className="p-2 text-center text-sm text-ink-2">两版标题和正文相同。</p>}
            {(!changesOnly || titleChanged) && <ComparisonRow row={{ before: selected.title, after: active.title }} title/>}
            {(changesOnly ? changes : rows).map((row, i) => <ComparisonRow key={i} row={row}/>)}
          </div>
        </div>
        <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-line px-3 py-3 sm:px-5">
          <p className="text-xs leading-5 text-ink-2">打开后可接着改，已保存的版本都会保留。</p>
          <button type="button" onClick={() => onOpen(selected)}
            className="ml-auto inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-accent px-4 text-sm font-semibold text-white shadow-action">
            打开第 {numbers.get(selected.id)} 版<ArrowRight size={15}/>
          </button>
        </footer>
      </>}
    </section>
  );
}
