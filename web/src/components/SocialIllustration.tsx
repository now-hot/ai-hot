"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Download, FileDown, ImagePlus, Images, Plus, Trash2, Upload, X } from "lucide-react";
import { readLocalPicture } from "@/lib/studioMedia";

type Target = "wechat" | "xhs" | "all";
const themes = {
  cobalt: { label: "钴蓝", bg: "#102866", ink: "#f8fbff", line: "#8fe8ff", shade: "#3973ff" },
  paper: { label: "纸墨", bg: "#faf4e7", ink: "#24201d", line: "#b23d26", shade: "#e6a07a" },
  pine: { label: "松绿", bg: "#eef4e7", ink: "#103e32", line: "#126755", shade: "#77c398" },
  night: { label: "夜航", bg: "#101423", ink: "#f2f2fd", line: "#e6ba72", shade: "#9f77d2" },
};
type Theme = keyof typeof themes;
type Page = { title: string; body: string };
type Book = { title: string; short: string; subtitle: string; series: string; pages: Page[] };
type Output = { name: string; label: string; width: number; height: number; page?: number };
type Props = {
  title: string;
  content: string;
  platform: string;
  onAttach?: (name: string, src: string) => Promise<void>;
  onClose: () => void;
};
const maxPages = 17;
const field = "mt-1.5 block w-full rounded-lg border border-line-strong bg-surface px-2.5 py-2 text-sm font-normal leading-5 text-ink";
const button = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-2 text-xs font-medium text-ink-2 hover:bg-subtle disabled:opacity-40";
const clean = (s: string) => s.replace(/^#{1,6}\s+|^>\s*/g, "").replace(/!\[[^\]]*]\([^)]*\)/g, "")
  .replace(/\[([^\]]+)]\([^)]+\)/g, "$1").replace(/\*\*|__|\x60/g, "").trim();

function fromArticle(title: string, content: string): Book {
  const pages: Page[] = [];
  let heading = "";
  let text = "";
  const lines = content.split(/\r?\n/).map(v => v.trim()).filter(Boolean);
  const main = clean(title) || clean(lines[0] || "");
  function flush() {
    if (text) pages.push({ title: heading || main || "要点", body: text });
    text = "";
  }
  for (const line of lines) {
    const value = clean(line);
    if (!value || (value === main && !text && !pages.length) || /^https?:\/\/\S+$/.test(value)) continue;
    if (/^---+$/.test(line)) { flush(); heading = ""; continue; }
    if (/^#{1,6}\s/.test(line)) { flush(); heading = value; continue; }
    for (const sentence of value.split(/(?<=[。！？])/u)) {
      if (!sentence) continue;
      if (text && text.length + sentence.length > 155) flush();
      text += (text && sentence === value ? "\n" : "") + sentence;
    }
  }
  flush();
  return { title: main, short: "", subtitle: "", series: "", pages };
}

// Canvas text metrics keep the PNG and the on-screen proof identical across system fonts.
function typeset(ctx: CanvasRenderingContext2D, text: string, box: [number, number, number, number],
  size: number, min: number, weight: number, family: string, center = false) {
  if (!text.trim()) return true;
  const [x, y, width, height] = box;
  for (let px = size; px >= min; px -= 2) {
    ctx.font = weight + " " + px + "px " + family;
    const lines: string[] = [];
    for (const paragraph of text.trim().split(/\r?\n/)) {
      let row = "";
      for (const part of paragraph.match(/[a-zA-Z0-9_.%+-]+|./gu) || []) {
        const words = ctx.measureText(part).width > width ? Array.from(part) : [part];
        for (const word of words) {
          if (row && ctx.measureText(row + word).width > width) {
            // Keep closing punctuation with at least one preceding character.
            const last = /^[，。、；：！？）”」]$/.test(word) ? Array.from(row).pop() || "" : "";
            lines.push(row.slice(0, row.length - last.length).trimEnd());
            row = last;
          }
          row += word;
        }
      }
      lines.push(row.trim());
    }
    const step = px * (weight >= 700 ? 1.27 : 1.55);
    if (lines.length * step > height) continue;
    // Try a smaller size before stranding a single glyph on a new line.
    if (weight >= 700 && lines.length > 1 && !text.includes("\n") && px >= min + 2 &&
        ctx.measureText(lines[lines.length - 1]).width < width * .32) continue;
    ctx.textBaseline = "middle";
    const top = y + (center ? (height - lines.length * step) / 2 : 0);
    lines.forEach((line, i) => ctx.fillText(line, x, top + (i + 0.5) * step, width));
    return true;
  }
  return false;
}

function paint(canvas: HTMLCanvasElement, output: Output, book: Book, theme: Theme, photo: HTMLImageElement | null) {
  const { width: w, height: h, page } = output;
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("浏览器不支持画布。");
  const { bg, ink, line, shade } = themes[theme];
  const font = theme === "paper" ? '"Songti SC", SimSun, "Noto Serif SC", serif'
    : '"PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif';
  const inner = page !== undefined;
  const wide = w > h;
  const pad = wide ? 115 : 82;
  const title = inner ? book.pages[page].title : w === h && book.short.trim() ? book.short : book.title;
  const body = inner ? book.pages[page].body : book.subtitle;
  const maxW = wide ? 1150 : w - pad * 2;
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);
  ctx.save();
  if (photo && !inner) {
    const [x, y, iw, ih] = wide ? [1375, 84, 630, 732] : [pad, h * .62, w - pad * 2, h * .31];
    const scale = Math.min(iw / photo.naturalWidth, ih / photo.naturalHeight);
    const sw = photo.naturalWidth * scale, sh = photo.naturalHeight * scale;
    ctx.drawImage(photo, x + (iw - sw) / 2, y + (ih - sh) / 2, sw, sh);
  } else {
    // Offset wave crests form an original, scalable editorial illustration.
    const grad = ctx.createLinearGradient(wide ? w * .57 : 0, h, w, h * .44);
    grad.addColorStop(0, shade);
    grad.addColorStop(1, line);
    ctx.strokeStyle = grad;
    ctx.lineWidth = wide ? 5 : 3;
    ctx.globalAlpha = inner ? .25 : .88;
    const left = wide ? w * .62 : 0;
    const baseline = inner ? h * .98 : wide ? h * .5 : h * .87;
    const depth = inner ? h * .07 : wide ? h * .40 : h * .17;
    for (let i = 0; i < 46; i++) {
      const phase = i / 45;
      ctx.beginPath();
      for (let j = 0; j <= 160; j++) {
        const u = j / 160;
        const curve = Math.sin((u * 1.55 + phase * .35) * Math.PI * 2);
        const envelope = Math.sin(Math.PI * u) ** 2;
        const y = baseline + depth * (curve * envelope * .78 + (phase - .45) * .74);
        ctx.lineTo(left + (w - left) * u, y);
      }
      ctx.stroke();
    }
  }
  ctx.restore();
  ctx.fillStyle = line;
  ctx.fillRect(pad, 72, 70, 8);
  ctx.fillRect(pad + 80, 72, 12, 8);
  if (!typeset(ctx, book.series, [pad + 120, 48, maxW - 345, 56], 32, 22, 600, font)) return "请缩短栏目名。";
  if (!wide && w !== h && book.pages.length) {
    const n = String(inner ? page + 2 : 1).padStart(2, "0") + " / " + String(book.pages.length + 1).padStart(2, "0");
    ctx.font = "600 31px sans-serif";
    ctx.textBaseline = "middle";
    ctx.fillText(n, w - pad - ctx.measureText(n).width, 76);
  }
  ctx.fillStyle = ink;
  if (!title.trim()) return "请填写标题。";
  const top = inner ? 143 : wide ? 158 : 146;
  const edge = inner ? 410 : wide ? 795 : photo ? h * .59 : h * .68;
  const gap = inner ? 0 : body.trim() ? wide ? 172 : h * .145 : 0;
  if (!typeset(ctx, title, [pad, top, maxW, edge - top - gap], inner ? 80 : wide ? 122 : 102,
    inner ? 42 : wide ? 60 : 48, 800, font, true)) return "标题过长，请精简或调整换行。";
  if (inner && !body.trim()) return "请填写内页正文，或移除本页。";
  if (inner) {
    ctx.fillStyle = line;
    ctx.fillRect(pad, edge + 10, maxW, 2);
    ctx.fillStyle = ink;
  } else ctx.fillStyle = line;
  if (!typeset(ctx, body, [pad, inner ? 482 : edge - gap + 8, maxW, inner ? 792 : gap - 8],
    inner ? 54 : wide ? 48 : 40, inner ? 36 : 28, 500, font)) return inner ? "本页文字排不下，请精简或另加一页。" : "请缩短副标题。";
  return "";
}

function download(blob: Blob, name: string) {
  const link = document.createElement("a");
  link.download = name;
  link.href = URL.createObjectURL(blob);
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 2000);
}

export default function SocialIllustration({ title, content, platform, onAttach, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [target, setTarget] = useState<Target>(platform === "wechat" ? "wechat" : "xhs");
  const [theme, setTheme] = useState<Theme>("cobalt");
  const [original] = useState(() => fromArticle(title, content));
  const [book, setBook] = useState<Book>(() => ({ ...original, pages: original.pages.slice(0, maxPages) }));
  const [index, setIndex] = useState(0);
  const [photo, setPhoto] = useState<HTMLImageElement | null>(null);
  const [warning, setWarning] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [pageOverflow, setPageOverflow] = useState(original.pages.length > maxPages);
  const outputs: Output[] = [];
  if (target !== "xhs") outputs.push(
    { label: "公众号横图", name: "wechat-wide.png", width: 2100, height: 900 },
    { label: "公众号方图", name: "wechat-square.png", width: 1080, height: 1080 },
  );
  if (target !== "wechat") {
    outputs.push({ label: "小红书封面", name: "xhs-01.png", width: 1080, height: 1440 });
    book.pages.forEach((_, i) => outputs.push({
      label: "内页 " + (i + 1), name: "xhs-" + String(i + 2).padStart(2, "0") + ".png", width: 1080, height: 1440, page: i,
    }));
  }
  const active = outputs[index];
  const page = active.page;
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    try {
      setWarning(paint(canvas.current!, active, book, theme, photo));
    } catch {
      setWarning("无法生成预览，请检查浏览器的画布支持。");
    }
  }, [book, index, target, theme, photo]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = true; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  function close() {
    if (!busy && (!dirty || confirm("插图有未导出的修改，确定关闭吗？"))) onClose();
  }
  function edit(changes: Partial<Book>) {
    setBook({ ...book, ...changes });
    setError("");
    setDirty(true);
  }
  function move(direction: number) {
    if (page === undefined) return;
    const pages = [...book.pages];
    const destination = page + direction;
    [pages[page], pages[destination]] = [pages[destination], pages[page]];
    edit({ pages });
    setIndex(index + direction);
  }
  async function importPhoto(file?: File) {
    if (!file) return;
    setError("");
    setBusy(true);
    try {
      const image = new Image();
      image.src = await readLocalPicture(file);
      await image.decode();
      setPhoto(image);
      setDirty(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "图片读取失败。");
    } finally {
      setBusy(false);
    }
  }
  async function openDraft(file?: File) {
    if (!file || busy || (dirty && !confirm("载入插图稿件会替换当前未导出的修改，确定继续吗？"))) return;
    setBusy(true);
    setError("");
    try {
      if (file.size > 10 * 1024 * 1024) throw new Error("稿件超过 10 MB，请先缩小内嵌图片。");
      const raw = JSON.parse(await file.text());
      const text = (value: unknown) => typeof value === "string" ? value.trim() : "";
      const cover = raw?.cover;
      const pages = raw?.pages ?? [];
      if (!text(cover?.title) || !Array.isArray(pages) || pages.length > maxPages)
        throw new Error("请选择带有封面标题、最多 17 个内页的插图 JSON 稿件。");
      const next: Book = {
        title: text(cover.title), short: text(cover.short), subtitle: text(cover.subtitle), series: text(raw.series),
        pages: pages.map(p => {
          const parts = [text(p?.caption), text(p?.body)];
          if (p?.image) throw new Error("当前仅支持封面内嵌图片。带图内页请用外部工具处理。");
          if (Array.isArray(p?.items)) {
            if (p.layout === "bars") throw new Error("数据图表请用外部工具处理，以保留刻度和单位。");
            for (const item of p.items) parts.push([text(item?.title), text(item?.body)].filter(Boolean).join(" · "));
          }
          if (p?.source) parts.push(text(p.source));
          const body = parts.filter(Boolean).join("\n");
          if (!text(p?.title) || !body) throw new Error("部分内页缺少标题或正文，请检查稿件。");
          return { title: text(p.title), body };
        }),
      };
      let picture: HTMLImageElement | null = null;
      if (cover.image) {
        if (typeof cover.image !== "string" || !/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(cover.image))
          throw new Error("仅支持内嵌 PNG、JPG 或 WebP 封面，不读取外部路径。");
        picture = new Image();
        picture.src = cover.image;
        await picture.decode();
      }
      setBook(next);
      setPhoto(picture);
      setPageOverflow(false);
      setIndex(0);
      setTheme(typeof raw.theme === "string" && Object.hasOwn(themes, raw.theme) ? raw.theme : "cobalt");
      setTarget(raw.target === "wechat" || raw.target === "all" ? raw.target : "xhs");
      setDirty(false);
    } catch (e) {
      setError(e instanceof Error && !(e instanceof SyntaxError) ? e.message : "无法读取稿件，请检查 JSON 文件格式。");
    } finally {
      setBusy(false);
    }
  }
  function manuscript() {
    const cover = {
      title: book.title.trim(), short: book.short.trim() || undefined, subtitle: book.subtitle.trim() || undefined,
      ...(photo ? { image: photo.src, fit: "contain" } : { art: "fold" }),
    };
    const pages = target === "wechat" ? [] : book.pages.map(p => ({
      layout: "feature", title: p.title.trim(), body: p.body.trim(), art: "fold",
    }));
    return JSON.stringify({ series: book.series.trim() || undefined, theme, target, cover, pages }, null, 2);
  }
  async function save(kind: "single" | "set" | "json" | "attach") {
    if (busy || !canvas.current) return;
    setError("");
    setBusy(true);
    const output = document.createElement("canvas");
    try {
      if ((kind === "json" || kind === "set") && !book.title.trim()) throw new Error("请填写主标题。");
      const entries: Record<string, Uint8Array> = {};
      const selected = kind === "single" || kind === "attach" ? [active] : outputs;
      for (const item of selected) {
        const message = paint(output, item, book, theme, photo);
        if (message) {
          setIndex(outputs.indexOf(item));
          throw new Error(item.label + " · " + message);
        }
        if (kind === "json") continue;
        if (kind === "attach") {
          await onAttach?.(item.name, output.toDataURL("image/png"));
          return;
        }
        const png = await new Promise<Blob>((resolve, reject) => output.toBlob(
          data => data ? resolve(data) : reject(new Error("图片编码失败。")), "image/png"));
        if (kind === "single") { download(png, item.name); return; }
        entries[item.name] = new Uint8Array(await png.arrayBuffer());
      }
      if (kind === "json") {
        download(new Blob([manuscript()], { type: "application/json" }), "draft.json");
      } else {
        const { zipSync, strToU8 } = await import("fflate");
        entries["draft.json"] = strToU8(manuscript());
        const zip = zipSync(entries, { level: 0 });
        download(new Blob([new Uint8Array(zip)], { type: "application/zip" }), "social-illustration.zip");
      }
      if (target !== "wechat" || !book.pages.length) setDirty(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "导出失败，请重试。");
    } finally {
      output.width = output.height = 0;
      setBusy(false);
    }
  }

  return (
    <dialog ref={ref} onCancel={e => { e.preventDefault(); close(); }} aria-label="社交插图"
      className="m-auto h-[min(760px,95dvh)] w-[min(1080px,96vw)] max-w-none overflow-hidden rounded-xl bg-surface p-0 text-ink shadow-2xl backdrop:bg-black/40">
      <div className="flex h-full min-w-0 flex-col">
        <header className="flex shrink-0 items-center justify-between gap-2 border-b border-line px-3 py-2.5 sm:px-5">
          <h2 className="inline-flex shrink-0 items-center gap-2 text-sm font-semibold sm:text-base"><Images size={17} className="text-accent-fg" />社交插图</h2>
          <span className="mr-auto hidden text-xs text-ink-3 sm:block">本机排版 · 不上传图片</span>
          <label className={button + " relative cursor-pointer overflow-hidden focus-within:ring-2 focus-within:ring-accent"}>
            <Upload size={15} /><span>载入<span className="hidden sm:inline">稿件</span></span>
            <input type="file" aria-label="载入插图稿件" accept=".json,application/json" disabled={busy}
              className="absolute inset-0 cursor-pointer opacity-0"
              onChange={e => { void openDraft(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          <button className={button} type="button" disabled={busy || !!warning} onClick={() => void save("json")}>
            <FileDown size={15} />导出<span className="hidden sm:inline">稿件 JSON</span>
          </button>
          <button type="button" aria-label="关闭社交插图" className="tool-button" disabled={busy} onClick={close}><X size={18} /></button>
        </header>
        <div className="grid min-h-0 min-w-0 flex-1 grid-rows-[minmax(0,38%)_minmax(0,1fr)] md:grid-cols-[minmax(0,1fr)_350px] md:grid-rows-1">
          <section className="flex min-h-0 min-w-0 flex-col items-center gap-2 bg-subtle px-3 pb-2 pt-2 md:gap-4 md:p-5">
            <div className="flex w-full shrink-0 items-center justify-between text-xs text-ink-2">
              <span className="font-semibold">{active.label}</span>
              <span className="font-mono tabular-nums">{active.width} × {active.height} px</span>
            </div>
            <div className="flex min-h-0 min-w-0 flex-1 items-center justify-center">
              <canvas ref={canvas} aria-label="插图预览" className="max-h-full max-w-full rounded-sm shadow-elevated" />
            </div>
            <div className="flex max-w-full shrink-0 items-center gap-1.5 overflow-x-auto overscroll-contain pb-0.5">
              {outputs.map((item, i) => (
                <button key={item.name} type="button" aria-pressed={index === i} disabled={busy}
                  onClick={() => { setIndex(i); setError(""); }}
                  className="inline-flex h-8 shrink-0 items-center rounded-lg border border-line-strong bg-surface px-2.5 text-xs text-ink-2 aria-pressed:border-accent aria-pressed:bg-accent-soft aria-pressed:text-accent-fg">
                  {item.label}
                </button>
              ))}
              {target !== "wechat" && book.pages.length < maxPages &&
                <button type="button" className={button + " shrink-0"} disabled={busy}
                  onClick={() => { edit({ pages: [...book.pages, { title: "", body: "" }] }); setIndex(outputs.length); }}>
                  <Plus size={14} />加一页
                </button>}
            </div>
          </section>
          <div className="flex min-h-0 min-w-0 flex-col border-t border-line md:border-l md:border-t-0">
            <fieldset disabled={busy} className="min-h-0 min-w-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4 text-[13px] font-medium md:p-5">
              <label className="block">导出尺寸
                <select className={field} value={target} aria-label="导出尺寸"
                  onChange={e => { setTarget(e.target.value as Target); setIndex(0); setError(""); }}>
                  <option value="wechat">公众号 · 横图与方图</option>
                  <option value="xhs">小红书 · 3:4 轮播图</option>
                  <option value="all">公众号 + 小红书 · 全套</option>
                </select>
              </label>
              <div className="grid grid-cols-4 gap-1.5" role="group" aria-label="插图主题">
                {Object.entries(themes).map(([key, info]) => <button type="button" key={key} aria-pressed={theme === key}
                  className="inline-flex h-9 items-center justify-center gap-1 rounded-lg border border-line bg-surface text-xs aria-pressed:border-accent aria-pressed:text-accent-fg"
                  onClick={() => { setTheme(key as Theme); setDirty(true); }}>
                  <span style={{ backgroundColor: info.bg, color: info.ink }} className="grid h-4 w-4 place-items-center rounded-full border border-line">
                    {theme === key && <Check size={11} />}
                  </span>
                  {info.label}
                </button>)}
              </div>
              {target !== "wechat" && pageOverflow &&
                <p className="text-xs text-amber-700 dark:text-amber-300">长文已选取前 {maxPages} 个内容页，请核对后导出。</p>}
              {page === undefined ? <>
                <label className="block">主标题
                  <textarea value={book.title} rows={2} className={field} aria-label="插图主标题" placeholder="输入封面标题，回车可分行"
                    onFocus={() => { if (active.width === active.height) setIndex(0); }} onChange={e => edit({ title: e.target.value })} />
                </label>
                {target !== "xhs" && <label className="block">方图短标题
                  <input value={book.short} className={field} placeholder="留空时沿用主标题" aria-label="方图短标题"
                    onFocus={() => setIndex(1)} onChange={e => edit({ short: e.target.value })} />
                </label>}
                <label className="block">副标题
                  <textarea value={book.subtitle} rows={2} className={field} placeholder="可选，补充条件或结论" aria-label="插图副标题"
                    onChange={e => edit({ subtitle: e.target.value })} />
                </label>
                <div className="flex items-center gap-2">
                  <label className={button + " relative cursor-pointer overflow-hidden border border-line focus-within:ring-2 focus-within:ring-accent"}>
                    <ImagePlus size={15} />{photo ? "更换封面图片" : "使用本机图片"}
                    <input type="file" accept=".png,.jpg,.jpeg,.webp" className="absolute inset-0 cursor-pointer opacity-0"
                      onChange={e => { void importPhoto(e.target.files?.[0]); e.target.value = ""; }} />
                  </label>
                  {photo && <button type="button" className={button} onClick={() => { setPhoto(null); setDirty(true); }}>移除图片</button>}
                </div>
                {photo && <p className="text-xs font-normal text-ink-2">导出稿件会包含完整图片，请先检查敏感信息。</p>}
              </> : <>
                <label className="block">内页标题
                  <input className={field} value={book.pages[page].title} aria-label="内页标题"
                    onChange={e => edit({ pages: book.pages.map((p, i) => i === page ? { ...p, title: e.target.value } : p) })} />
                </label>
                <label className="block">内页正文
                  <textarea className={field} rows={6} value={book.pages[page].body} aria-label="内页正文"
                    onChange={e => edit({ pages: book.pages.map((p, i) => i === page ? { ...p, body: e.target.value } : p) })} />
                </label>
                <div className="flex flex-wrap gap-1">
                  <button type="button" className={button} disabled={page === 0} onClick={() => move(-1)}><ArrowLeft size={14}/>前移</button>
                  <button type="button" className={button} disabled={page === book.pages.length - 1} onClick={() => move(1)}>后移<ArrowRight size={14}/></button>
                  <button type="button" className={button + " ml-auto"} onClick={() => {
                    if (book.pages[page].body && !confirm("确定移除此页？原稿会保留。")) return;
                    edit({ pages: book.pages.filter((_, i) => i !== page) });
                    setIndex(Math.min(outputs.length - 2, index));
                  }}><Trash2 size={14}/>移除此页</button>
                </div>
              </>}
              <label className="block">栏目名
                <input value={book.series} className={field} aria-label="栏目名" placeholder="可选，应用到所有图片"
                  onChange={e => edit({ series: e.target.value })} />
              </label>
              <p className="text-xs font-normal leading-5 text-ink-3">静态图在本机生成。下载整组包含 PNG 和可再次载入的 draft.json。外部插图稿件按本站样式排版，列表和对比页转为文字。</p>
            </fieldset>
            <div className="shrink-0 space-y-2 border-t border-line p-3 md:p-4">
              {(warning || error) && <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">{error || warning}</p>}
              {onAttach && <button type="button" disabled={busy || !!warning} className={button + " w-full border border-line"}
                onClick={() => void save("attach")}><Upload size={15} />把当前图加入{platform.startsWith("x_") ? "首帖" : "稿件封面"}</button>}
              <div className="grid grid-cols-2 gap-2">
                <button type="button" className={button + " border border-line"} disabled={busy || !!warning}
                  onClick={() => void save("single")}><Download size={15} />当前 PNG</button>
                <button type="button" disabled={busy || !!warning} onClick={() => void save("set")}
                  className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-lg bg-accent px-2 text-[13px] font-semibold text-white disabled:opacity-50">
                  {busy ? "处理中…" : "下载整组 · " + outputs.length}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </dialog>
  );
}
