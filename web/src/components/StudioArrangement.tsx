"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Copy, Download, GripVertical, ImagePlus, Images, ListOrdered, Pencil, Trash2 } from "lucide-react";
import { articleBlocks } from "@/components/ArticlePreview";
import { divider, readParts } from "@/components/XPostPreview";
import { StudioCardEditor, type CardSource } from "@/components/StudioCardEditor";
import { copyImage, imageFilename, imageStore, MAX_IMAGES, readLocalPicture, type CardDesign, type StudioImage } from "@/lib/studioMedia";
import type { EventCard, GeneratedPost, OpinionQuote } from "@/lib/types";

type Props = {
  post: GeneratedPost;
  title: string;
  content: string;
  images: StudioImage[];
  events: EventCard[];
  excerpts: Record<string, { facts: string[]; quotes: OpinionQuote[] }>;
  visible: boolean;
  disabled: boolean;
  onImporting: (value: boolean) => void;
  onImages: (images: StudioImage[]) => void;
  onBody: (content: string, positions: number[]) => void;
  onLocate: (index: number) => void;
};

const tab = "inline-flex items-center gap-2 border-b-2 border-transparent text-sm font-semibold text-ink-2 aria-pressed:border-accent aria-pressed:text-accent-fg";
const control = "h-9 rounded-lg border border-line bg-surface px-2.5 text-xs text-ink-2 focus:border-accent";
const action = "inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 text-xs font-medium hover:bg-subtle hover:text-accent-fg disabled:opacity-40";
const arrow = "tool-button h-8 w-8 disabled:opacity-30";
const cards = ["封面", "要点", "引用"] as const;

export function StudioArrangement({ post, title, content, events, excerpts, images, visible, disabled, onImporting, onImages, onBody, onLocate }: Props) {
  const thread = post.platform === "x_thread";
  const x = thread || post.platform === "x_post";
  const [outline, setOutline] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [target, setTarget] = useState(x ? 1 : 0);
  const [message, setMessage] = useState("");
  const [card, setCard] = useState<{ initial: CardDesign; id?: string; sources: CardSource[] } | null>(null);
  const files = useRef<HTMLInputElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const blocks = useMemo(() => x ? (thread ? readParts(content) : [content]).map(text => ({ text, start: 0, end: 0 }))
    : articleBlocks(content, title), [x, thread, content, title]);
  const position = Math.min(target, blocks.length);
  const imageOrder = [...images].sort((a, b) => a.after - b.after);
  const previewImages = imageOrder.filter(image => image.src && (!x || (image.after > 0 && image.after <= blocks.length)));
  const isFull = (index: number) => x && images.filter(image => image.after === index).length >= 4;
  const maxed = images.length >= MAX_IMAGES || isFull(position);
  const options = (current: number) => (
    <>
      {!x && <option value={0}>正文开头</option>}
      {!x && <option value={-1}>仅作封面（不插入正文）</option>}
      {x && !current && <option value={0} disabled>选择归属帖子</option>}
      {blocks.map(({ text }, i) => (
        <option key={i} value={i + 1} disabled={i + 1 !== current && isFull(i + 1)}>
          {x ? `第 ${i + 1} 帖` : `第 ${i + 1} 段后`} · {text.trim().replace(/^[#>\s]+/, "").slice(0, 24) || "空帖"}
        </option>
      ))}
    </>
  );

  function makeCard(kind: CardDesign["kind"], existing?: StudioImage) {
    const sources: CardSource[] = [];
    if (kind !== "引用") {
      if (kind === "封面" && title) sources.push({ label: "稿件标题", text: title, credit: "" });
      if (post.metadata_json?.summary) sources.push({ label: "摘要", text: post.metadata_json.summary, credit: "" });
    }
    for (const id of post.source_event_ids_json) {
      const event = events.find(item => item.id === id);
      const brief = event?.deep_brief_json;
      if (kind === "引用") {
        const quotes = [...(excerpts[id]?.quotes || []), ...(brief?.opinion_synthesis || [])];
        for (const q of quotes) {
          const credit = [q.author, q.platform || q.source].filter(Boolean).join(" · ");
          const text = q.quote_zh || q.quote_en;
          if (credit && text && !sources.some(item => item.text === text && item.credit === credit)) {
            sources.push({ label: credit, text, credit });
          }
        }
      } else {
        const credit = event?.source_names?.[0] || "";
        for (const text of excerpts[id]?.facts || []) sources.push({ label: "摘选原稿", text, credit });
        for (const text of brief?.hard_signals || []) sources.push({ label: "关键信息", text, credit });
      }
    }
    for (const [i, block] of blocks.entries()) {
      const text = block.text.trim().replace(/^[#>\s]+/gm, "").replaceAll("**", "");
      if (!text || (kind === "引用" && !/^>/.test(block.text)) || (kind === "要点" && /^#/.test(block.text))) continue;
      sources.push({ label: x ? `第 ${i + 1} 帖` : `第 ${i + 1} 段`, text, credit: "" });
    }
    const first = sources[0];
    const initial: CardDesign = existing?.card || {
      kind, text: first?.text || "", credit: first?.credit || "",
      shape: kind === "封面" && post.platform === "wechat" ? "2.35:1" : kind === "引用" ? "1:1" : "16:9",
      theme: kind === "引用" ? "朱砂" : kind === "要点" ? "松绿" : "蓝调",
    };
    setMessage("");
    setCard({ id: existing?.id, initial, sources });
  }

  async function insert(items: { name: string; src: string; card?: CardDesign }[], replaceId?: string) {
    const original = images.find(image => image.id === replaceId);
    const added: StudioImage[] = items.map(item => ({
      id: crypto.randomUUID(), name: item.name, caption: original?.caption || "",
      width: original?.width || 100, after: original?.after ?? position, card: item.card, src: item.src,
    }));
    try {
      await imageStore(post.id, "put", added);
    } catch {
      throw new Error("无法在本机存储图片，请检查浏览器权限和可用空间。");
    }
    onImages(original ? images.map(image => image === original ? added[0] : image) : [...images, ...added]);
    setMessage("");
    setOutline(false);
  }

  async function importFiles(list: File[]) {
    if (!list.length || disabled || card) return;
    if (images.length + list.length > MAX_IMAGES) return setMessage(`每篇稿件最多添加 ${MAX_IMAGES} 张图。`);
    if (x && images.filter(image => image.after === position).length + list.length > 4) return setMessage("每帖最多 4 张图，请选择其他帖子。");
    onImporting(true);
    setMessage("正在处理图片…");
    try {
      const items = [];
      for (const file of list) items.push({ name: file.name, src: await readLocalPicture(file) });
      await insert(items);
    } catch (error) {
      setMessage(error instanceof Error && !(error instanceof DOMException) ? error.message : "无法读取图片，请检查格式或更换文件。");
    } finally {
      onImporting(false);
    }
  }

  useEffect(() => {
    function paste(e: ClipboardEvent) {
      if (card || !e.clipboardData?.files.length || !scroller.current?.offsetWidth) return;
      const list = Array.from(e.clipboardData.files).filter(file => file.type.startsWith("image/"));
      if (!list.length) return;
      e.preventDefault();
      void importFiles(list);
    }
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  });

  function updateImage(image: StudioImage, changes: Partial<StudioImage>) {
    setMessage("");
    onImages(images.map(item => item.id === image.id ? { ...item, ...changes } : item));
  }

  function moveImage(index: number, direction: number) {
    const other = imageOrder[index + direction];
    const current = imageOrder[index];
    const next = [...imageOrder];
    next[index] = { ...other, after: current.after };
    next[index + direction] = { ...current, after: other.after };
    onImages(next);
  }

  function moveBlock(from: number, to: number) {
    if (from === to || from < 0 || to < 0 || from >= blocks.length || to >= blocks.length) return;
    const order = blocks.map((_, i) => i);
    order.splice(to, 0, order.splice(from, 1)[0]);
    const positions: number[] = [];
    order.forEach((oldIndex, i) => { positions[oldIndex] = i + 1; });
    let next = "";
    if (x) next = order.map(i => blocks[i].text).join(divider);
    else {
      // Preserve the title and reference definitions. New neighbors can otherwise
      // merge into one Markdown paragraph when a heading moves.
      let cursor = 0;
      blocks.forEach(({ start, end }, i) => {
        const gap = content.slice(cursor, start);
        const newNeighbors = i > 0 && (order[i] !== i || order[i - 1] !== i - 1);
        const separator = newNeighbors && !gap.trim() && gap.split("\n").length < 3 ? "\n\n" : gap;
        next += separator + blocks[order[i]].text;
        cursor = end;
      });
      next += content.slice(cursor);
    }
    if (position > 0) setTarget(positions[position - 1]);
    onBody(next, positions);
  }

  return (
    <aside aria-label="编排工具" className={`min-h-0 min-w-0 flex-col md:border-l md:border-line ${visible ? "flex" : "hidden md:flex"}`}
      onDragOver={e => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDragOver(true); } }}
      onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragOver(false); }}
      onDrop={e => {
        if (!e.dataTransfer.files.length) return;
        e.preventDefault();
        setDragOver(false);
        void importFiles(Array.from(e.dataTransfer.files));
      }}>
      <div className="flex h-12 shrink-0 gap-5 border-b border-line md:px-5">
        <button type="button" className={tab} aria-pressed={!outline} onClick={() => { setOutline(false); setMessage(""); }}>
          <Images size={16} />素材配图
        </button>
        {(!x || thread) && <button type="button" className={tab} aria-pressed={outline} onClick={() => { setOutline(true); setMessage(""); }}>
          <ListOrdered size={16} />{thread ? "串帖顺序" : "段落顺序"}
        </button>}
      </div>
      {message && <p role="status" className="bg-accent-soft px-4 py-2 text-xs text-accent-fg">{message}</p>}
      <div ref={scroller} className={`min-h-0 flex-1 overflow-y-auto overscroll-contain md:px-5 ${dragOver ? "bg-accent-soft" : ""}`}>
        <fieldset disabled={disabled} className="min-w-0 pb-6 pt-4">
          {outline ? (
            <>
              <p className="mb-3 text-xs leading-5 text-ink-2">拖动或用箭头调整顺序，配图随{thread ? "帖子" : "段落"}移动。点击文字可在此处配图。</p>
              {!blocks.length && <p className="text-sm text-ink-3">请先在编辑区填写正文。</p>}
              <ol className="divide-y divide-line border-y border-line">
                {blocks.map(({ text }, i) => (
                  <li className="flex items-center gap-1 py-2" key={i} draggable={!disabled}
                    onDragStart={e => e.dataTransfer.setData("application/x-studio-block", String(i))}
                    onDragOver={e => { if (e.dataTransfer.types.includes("application/x-studio-block")) e.preventDefault(); }}
                    onDrop={e => {
                      if (!e.dataTransfer.types.includes("application/x-studio-block") || disabled) return;
                      e.preventDefault();
                      moveBlock(Number(e.dataTransfer.getData("application/x-studio-block")), i);
                    }}>
                    <GripVertical size={15} className="shrink-0 cursor-grab text-ink-3" />
                    <button type="button" className="min-w-0 flex-1 py-1 pr-1 text-left text-[13px] leading-5 hover:text-accent-fg"
                      onClick={() => { setTarget(i + 1); setOutline(false); if (scroller.current) scroller.current.scrollTop = 0; }}>
                      <span className={`line-clamp-2 break-words ${/^#/.test(text) ? "font-semibold" : ""}`}>
                        <span className="mr-2 tabular-nums text-ink-3">{i + 1}</span>{text.trim() || "空帖"}
                      </span>
                      {images.some(image => image.after === i + 1) && <span className="mt-1 flex gap-1">
                        {images.filter(image => image.after === i + 1 && image.src).map(image =>
                          <img key={image.id} alt="" className="h-7 w-10 rounded object-cover" src={image.src} />)}
                      </span>}
                    </button>
                    <button type="button" className={arrow} disabled={!i} onClick={() => moveBlock(i, i - 1)}
                      aria-label={`上移第 ${i + 1} ${thread ? "帖" : "段"}`}><ArrowUp size={15} /></button>
                    <button type="button" className={arrow} disabled={i === blocks.length - 1} onClick={() => moveBlock(i, i + 1)}
                      aria-label={`下移第 ${i + 1} ${thread ? "帖" : "段"}`}><ArrowDown size={15} /></button>
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <>
              {(!x || thread) && <label className="mb-3 flex items-center gap-3 text-[13px] font-medium">
                <span className="shrink-0">{x ? "配图帖子" : "插入位置"}</span>
                <select className={`${control} min-w-0 flex-1 truncate`} value={position} aria-label="新图插入位置"
                  onChange={e => { setTarget(Number(e.target.value)); setMessage(""); }}>
                  {options(position)}
                </select>
              </label>}
              <input type="file" multiple ref={files} className="hidden" aria-label="添加本地图片" accept="image/jpeg,image/png,image/webp"
                onChange={e => { void importFiles(Array.from(e.target.files || [])); e.target.value = ""; }} />
              <button type="button" aria-label="选择本地图片" disabled={maxed} onClick={() => files.current?.click()}
                className="flex min-h-[92px] w-full flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-line-strong bg-subtle px-1 py-3 text-sm font-medium hover:border-accent hover:bg-accent-soft disabled:opacity-50">
                <span className="inline-flex items-center gap-2 text-accent-fg"><ImagePlus size={19} />选择本地图片</span>
                <span className="text-xs font-normal text-ink-2">支持拖放或粘贴 · JPG / PNG / WebP</span>
              </button>
              <div className="mt-5 flex items-center justify-between gap-2 text-[13px] font-semibold">用素材制图
                <span className="text-xs font-normal text-ink-3">仅在本机处理</span>
              </div>
              <div className="mt-2.5 grid grid-cols-3 gap-2.5">
                {cards.map((kind, i) => (
                  <button type="button" key={kind} onClick={() => makeCard(kind)} disabled={maxed}
                    className="group space-y-1.5 text-xs font-medium text-ink-2 hover:text-accent-fg disabled:opacity-40">
                    <span aria-hidden className={`relative flex aspect-[2/1] items-center overflow-hidden rounded-md px-3 text-left group-hover:ring-2 group-hover:ring-accent ${["bg-[#102458]", "bg-[#e1f5eb]", "bg-[#fff0e7]"][i]}`}>
                      {i === 0 ? <>
                        <span className="flex w-1/2 flex-col gap-1"><span className="h-1 w-1/2 bg-[#8dcdff]" /><span className="h-1.5 bg-white" /></span>
                        {[0, 1, 2, 3, 4].map(n => <span key={n} className="absolute -right-1 h-[135%] w-1/3 rounded-[50%] border border-[#8dcdff]" style={{ transform: `rotate(${28 + n * 6}deg) translateX(-${n * 8}%)` }} />)}
                      </> : i === 1 ? <span className="flex w-full flex-col gap-1"><span className="h-1 w-1/4 bg-[#00725f]" /><span className="h-1.5 w-4/5 bg-[#0a3836]" /><span className="h-1 w-3/5 bg-[#4dab95]" /></span>
                        : <><span className="pt-3 font-serif text-4xl font-bold leading-none text-[#b23829]">“</span><span className="ml-1 h-1.5 w-1/2 bg-[#4f1c1c]" /></>}
                    </span>
                    <span className="block">{i === 0 ? "标题封面" : kind + "卡"}</span>
                  </button>
                ))}
              </div>
              {maxed && <p className="mt-3 text-xs text-amber-700 dark:text-amber-300">
                {images.length >= MAX_IMAGES ? `每篇最多 ${MAX_IMAGES} 张图。` : "每帖最多 4 张图。"}
              </p>}
              <div className="mt-5 flex items-center justify-between border-t border-line pt-4 text-[13px] font-semibold">
                稿件配图<span className="text-xs font-normal tabular-nums text-ink-3">{images.length} / {MAX_IMAGES}</span>
              </div>
              <p className="mt-2 text-xs leading-5 text-ink-2">
                {x ? "文字和图片请分开复制，每帖最多 4 张图。" : "用「复制图文」粘贴到平台。若图片被过滤，可在这里单独复制或下载。"}
              </p>
              <ol className="divide-y divide-line">
                {imageOrder.map((image, i) => (
                  <li key={image.id} className="min-w-0 space-y-2.5 py-4">
                    <div className="flex min-w-0 items-center gap-2.5">
                      {image.src ? <button type="button" className="shrink-0 rounded-md bg-subtle hover:ring-2 hover:ring-accent"
                        disabled={!previewImages.includes(image)} title="在预览中定位配图" aria-label={`查看配图 ${i + 1}`}
                        onClick={() => onLocate(previewImages.indexOf(image))}>
                        <img alt={image.name} src={image.src} className="h-14 w-20 rounded-md object-contain" />
                      </button>
                        : <span className="shrink-0 text-xs text-rose-600">图片缺失</span>}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="truncate text-[13px] font-semibold" title={image.name}>{i + 1}. {image.name}</span>
                          <div className="flex shrink-0">
                            {imageOrder.length > 1 && <>
                              <button type="button" className={arrow} aria-label={`上移配图 ${i + 1}`} disabled={!i} onClick={() => moveImage(i, -1)}><ArrowUp size={14} /></button>
                              <button type="button" className={arrow} aria-label={`下移配图 ${i + 1}`} disabled={i === imageOrder.length - 1} onClick={() => moveImage(i, 1)}><ArrowDown size={14} /></button>
                            </>}
                            <button type="button" className={arrow + " hover:text-rose-600"} aria-label={`移除配图 ${i + 1}`}
                              onClick={() => { setMessage(""); onImages(images.filter(item => item.id !== image.id)); }}><Trash2 size={14} /></button>
                          </div>
                        </div>
                        <div className="-ml-2 flex flex-wrap text-ink-2">
                          {image.card && <button type="button" className={action} onClick={() => makeCard(image.card!.kind, image)}>
                            <Pencil size={13} />改图</button>}
                          {image.src && <>
                            <button type="button" className={`${action} text-accent-fg`} onClick={async () => {
                              try { await copyImage(image.src); setMessage(`已复制第 ${i + 1} 张图片。`); }
                              catch { setMessage("当前浏览器无法复制图片，请下载后上传。"); }
                            }}><Copy size={13} />复制图片</button>
                            <a href={image.src} className={action} download={imageFilename(image)}><Download size={13} />下载</a>
                          </>}
                        </div>
                      </div>
                    </div>
                    {(!x || thread) && <div className="flex gap-2">
                      <select value={image.after} aria-label={`配图 ${i + 1} 位置`} className={`${control} min-w-0 flex-1 truncate`}
                        onChange={e => updateImage(image, { after: Number(e.target.value) })}>{options(image.after)}</select>
                      {!x && image.after !== -1 && <select value={image.width} aria-label={`配图 ${i + 1} 宽度`} className={control}
                        onChange={e => updateImage(image, { width: Number(e.target.value) as StudioImage["width"] })}>
                        {[100, 75, 50].map(n => <option value={n} key={n}>{n}%</option>)}
                      </select>}
                    </div>}
                    {!x && image.after !== -1 && <input type="text" aria-label={`配图 ${i + 1} 图注`} placeholder="图注或来源（可选）" maxLength={180}
                      className={`${control} w-full`} value={image.caption} onChange={e => updateImage(image, { caption: e.target.value })} />}
                  </li>
                ))}
              </ol>
            </>
          )}
        </fieldset>
      </div>
      <p className="shrink-0 border-t border-line py-3 text-xs leading-5 text-ink-3 md:px-5">配图仅存于此浏览器，保存稿件后可再次编辑。</p>
      {card && <StudioCardEditor initial={card.initial} editing={!!card.id} sources={card.sources} disabled={disabled}
        onClose={() => setCard(null)} onInsert={async (design, src) => {
          onImporting(true);
          try {
            await insert([{ name: design.kind === "封面" ? "标题封面" : design.kind + "卡", card: design, src }], card.id);
          } finally {
            onImporting(false);
          }
        }} />}
    </aside>
  );
}
