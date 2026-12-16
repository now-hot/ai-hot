"use client";

import { useEffect, useRef, useState } from "react";
import { Check, X } from "lucide-react";
import type { CardDesign } from "@/lib/studioMedia";

const palettes = {
  蓝调: { ink: "#102458", accent: "#235dd4", light: "#8dcdff", paper: "#eef4ff" },
  松绿: { ink: "#0a3836", accent: "#00725f", light: "#83e5bb", paper: "#edfaf4" },
  朱砂: { ink: "#4f1c1c", accent: "#b23829", light: "#ffb57c", paper: "#fff4ea" },
};
const shapes = { "2.35:1": [1410, 600], "16:9": [1280, 720], "1:1": [1080, 1080], "3:4": [1080, 1440] };
const font = '"PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif';

export type CardSource = Pick<CardDesign, "text" | "credit"> & { label: string };

function drawCard(canvas: HTMLCanvasElement, spec: CardDesign) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return "浏览器无法绘制图片。";
  const { ink, accent, light, paper } = palettes[spec.theme];
  const [w, h] = shapes[spec.shape];
  const cover = spec.kind === "封面";
  const quote = spec.kind === "引用";
  const pad = Math.round(w * 0.072);
  const portrait = w <= h;
  canvas.width = w;
  canvas.height = h;
  ctx.fillStyle = cover ? ink : paper;
  ctx.fillRect(0, 0, w, h);

  // A stack of offset ellipses gives the cover a distinct silhouette at thumbnail size.
  ctx.save();
  ctx.translate(w * (portrait ? 0.91 : 0.96), h * (portrait ? 0.12 : 0.58));
  ctx.rotate(-0.56);
  const r = w * (portrait ? 0.28 : 0.19);
  const gradient = ctx.createLinearGradient(-r, -r, r, r);
  gradient.addColorStop(0, accent);
  gradient.addColorStop(0.56, light);
  gradient.addColorStop(1, accent);
  ctx.strokeStyle = gradient;
  ctx.globalAlpha = cover ? 0.92 : 0.16;
  for (let i = 0; i < 27; i++) {
    ctx.beginPath();
    ctx.lineWidth = 3 + i * 0.21;
    ctx.ellipse(i * r * 0.018, 0, r * (1.04 - i * 0.03), r * (1.6 - i * 0.024), i * 0.021, 0, 2 * Math.PI);
    ctx.stroke();
  }
  ctx.restore();

  ctx.fillStyle = cover ? light : accent;
  if (quote) {
    ctx.font = 'bold 180px Georgia, serif';
    ctx.fillText("“", pad - 5, h * 0.115 + 111);
  } else {
    ctx.fillRect(pad, h * 0.135, 90, 9);
    ctx.fillRect(pad + 100, h * 0.135, 12, 9);
  }
  const top = h * (portrait ? 0.3 : quote ? 0.29 : 0.21);
  const bottom = h * (spec.credit.trim() ? 0.76 : 0.88);
  const maxWidth = cover && !portrait ? w * 0.62 : w - 2 * pad;
  const text = spec.text.trim();
  const paragraphs = text.split(/\r?\n/);
  let lines: string[] = [];
  let size = Math.round(w * (cover ? 0.071 : 0.056));
  for (; size >= 32; size -= 2) {
    ctx.font = `${cover ? 800 : 650} ${size}px ${font}`;
    lines = [];
    for (const paragraph of paragraphs) {
      let line = "";
      for (const word of paragraph.match(/[A-Za-z0-9.%-]+|./gu) || []) {
        const tokens = ctx.measureText(word).width > maxWidth ? Array.from(word) : [word];
        for (const token of tokens) {
          if (line && ctx.measureText(line + token).width > maxWidth && !/^[。！？：、，；”）]$/.test(token)) {
            lines.push(line.trimEnd());
            line = "";
          }
          line += token;
        }
      }
      lines.push(line.trim());
    }
    if (lines.length * size * 1.32 > bottom - top) continue;
    // Prefer the editor's manual breaks and avoid leaving just a word on the last line.
    const shortTail = lines.length > 1 && ctx.measureText(lines[lines.length - 1]).width < maxWidth * 0.38;
    if (!cover || size < w * 0.047 || (paragraphs.length === 1 ? !shortTail : lines.length === paragraphs.length)) break;
  }
  if (size < 32) return "文字排不下，请精简内容或改用方图、竖图。";
  ctx.textBaseline = "middle";
  ctx.fillStyle = cover ? "#ffffff" : ink;
  lines.forEach((line, i) => ctx.fillText(line, pad, (top + bottom) / 2 + (i - (lines.length - 1) / 2) * size * 1.32, maxWidth));
  if (spec.credit.trim()) {
    ctx.font = `500 ${Math.round(w * 0.026)}px ${font}`;
    ctx.fillStyle = cover ? light : accent;
    const label = (quote ? "—  " : "") + spec.credit.trim();
    if (ctx.measureText(label).width > maxWidth * 1.28) return "请缩短署名或副标题。";
    ctx.fillText(label, pad, h * 0.865, maxWidth);
  }
  if (!text) return "请填写图片文字。";
  if (quote && !spec.credit.trim()) return "引用卡请保留作者和来源。";
  return "";
}

export function StudioCardEditor({ initial, sources, editing, disabled, onInsert, onClose }: {
  initial: CardDesign;
  sources: CardSource[];
  editing: boolean;
  disabled: boolean;
  onInsert: (design: CardDesign, src: string) => Promise<void>;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [design, setDesign] = useState(initial);
  const [warning, setWarning] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    if (canvas.current) setWarning(drawCard(canvas.current, design));
  }, [design]);

  const field = "mt-1.5 block w-full rounded-lg border border-line-strong bg-surface px-2.5 py-2 text-sm text-ink";
  return (
    <dialog ref={dialog} aria-label="制作素材图" onClose={onClose} onCancel={event => { if (disabled) event.preventDefault(); }}
      className="m-auto max-h-[92dvh] w-[calc(100%-1.5rem)] max-w-4xl overflow-y-auto rounded-xl border border-line bg-surface p-0 text-ink shadow-elevated backdrop:bg-black/40">
      <div className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-surface px-4 py-2">
        <h2 className="text-sm font-semibold">{editing ? "编辑" : "制作"}{design.kind}{design.kind !== "封面" && "卡"}</h2>
        <button type="button" className="tool-button" aria-label="关闭制图" disabled={disabled} onClick={() => dialog.current?.close()}><X size={17} /></button>
      </div>
      <div className="grid min-w-0 md:grid-cols-[minmax(0,1fr)_328px]">
        <div className="flex min-h-0 min-w-0 items-center justify-center bg-subtle p-3 md:p-6">
          <canvas ref={canvas} aria-label="配图预览" className="max-h-[28dvh] max-w-full rounded-sm shadow-card md:max-h-[62dvh]" />
        </div>
        <fieldset disabled={disabled} className="min-w-0 space-y-3 p-4 text-xs font-medium text-ink-2 md:space-y-4 md:p-5">
          {!!sources.length && <label className="block">从稿件或素材填入
            <select className={field} aria-label="从稿件或素材填入" value="" onChange={e => {
              const source = sources[Number(e.target.value)];
              setDesign({ ...design, text: source.text, credit: source.credit });
            }}>
              <option value="" disabled>选择内容</option>
              {sources.map((source, i) => <option key={i} value={i}>{source.label} · {source.text.slice(0, 32)}</option>)}
            </select>
          </label>}
          <label className="block">图片文字
            <textarea aria-label="图片文字" className={`${field} resize-y leading-6`} rows={4} maxLength={600} placeholder="输入标题、数据或摘录" value={design.text}
              onChange={e => setDesign({ ...design, text: e.target.value })} />
          </label>
          <label className="block">{design.kind === "引用" ? "作者与来源" : "副标题或来源（可选）"}
            <input className={field} maxLength={80} value={design.credit} onChange={e => setDesign({ ...design, credit: e.target.value })} />
          </label>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <label>图片比例
              <select aria-label="图片比例" className={field} value={design.shape} onChange={e => setDesign({ ...design, shape: e.target.value as CardDesign["shape"] })}>
                {Object.keys(shapes).map(s => <option key={s} value={s}>{s} {s === "2.35:1" ? "宽封面" : s === "16:9" ? "横图" : s === "1:1" ? "方图" : "竖图"}</option>)}
              </select>
            </label>
            <div className="flex gap-2 pb-1">
              {(Object.keys(palettes) as CardDesign["theme"][]).map(theme => (
                <button key={theme} type="button" title={theme} aria-label={theme} aria-pressed={theme === design.theme}
                  style={{ backgroundColor: palettes[theme].accent }} onClick={() => setDesign({ ...design, theme })}
                  className="flex h-8 w-8 items-center justify-center rounded-full text-white aria-pressed:ring-1 aria-pressed:ring-line-strong aria-pressed:ring-offset-2">
                  {theme === design.theme && <Check size={17} />}
                </button>
              ))}
            </div>
          </div>
          {(warning || error) && <p role="alert" className="text-rose-600 dark:text-rose-300">{warning || error}</p>}
          <button type="button" disabled={!!warning} className="h-10 w-full rounded-lg bg-accent text-sm font-semibold text-white disabled:opacity-45"
            onClick={async () => {
              if (!canvas.current) return;
              setError("");
              try {
                await onInsert(design, canvas.current.toDataURL("image/png"));
                dialog.current?.close();
              } catch (e) {
                setError(e instanceof Error ? e.message : "无法插入图片。");
              }
            }}>{editing ? "更新配图" : "插入配图"}</button>
        </fieldset>
      </div>
    </dialog>
  );
}
