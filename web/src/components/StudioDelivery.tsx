"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { ArrowUpRight, ChevronDown, CircleAlert, Copy, Download, Images, PackageOpen, PencilLine } from "lucide-react";
import { ArticleSection, articleBody, articleDocument, articleText, copyArticle } from "@/components/ArticlePreview";
import { readParts, xPosts, X_LIMIT } from "@/components/XPostPreview";
import { copyImage, imageFilename, type StudioImage } from "@/lib/studioMedia";
import type { GeneratedPost } from "@/lib/types";

type Draft = { post: GeneratedPost; title: string; content: string; images: StudioImage[]; reference?: string };
type Props = Draft & { disabled: boolean; onEdit: () => void; onArrange: () => void };

const channels: Record<string, { label: string; target?: number; home?: string }> = {
  wechat: { label: "微信公众号", target: 32, home: "https://mp.weixin.qq.com/" },
  toutiao: { label: "今日头条", target: 30, home: "https://mp.toutiao.com/" },
  x_post: { label: "X 单帖" },
  x_thread: { label: "X 串帖" },
  xiaohongshu: { label: "小红书", target: 20, home: "https://creator.xiaohongshu.com/" },
  newsletter: { label: "深度专栏", home: "https://zhuanlan.zhihu.com/" },
  short_video: { label: "短视频", home: "https://creator.douyin.com/" },
  custom: { label: "自定义渠道" },
};

const count = (s: string) => Array.from(s.normalize("NFC")).length;
const button = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-2 text-[13px] font-medium hover:bg-subtle disabled:cursor-not-allowed disabled:opacity-50";
const link = button + " text-accent-fg";

// Recognize explicit cues from older scripts. The full script is always available.
function narration(script: string) {
  let direction = false;
  const result: string[] = [];
  for (let line of script.replace(/【(画面(?:\/字幕建议)?|分镜|字幕|口播(?:台词)?|旁白)】/g, "\n$1｜").split(/\n/)) {
    line = line.trim().replace(/^【\s*\d+\s*[-~—–至]\s*\d+\s*(?:s|秒).*?】\s*/i, "");
    if (/^(?:画面(?:\/字幕建议|提示)?|分镜|字幕|音效|镜头|BGM|来源)\s*[：:｜|]/i.test(line)) {
      direction = true;
      continue;
    }
    if (/^(?:口播(?:台词)?|旁白|台词)\s*[：:｜|]/.test(line)) {
      direction = false;
      line = line.replace(/^[^：:｜|]+[：:｜|]\s*/, "");
    } else if (!line) direction = false;
    if (direction) continue;
    line = line.replace(/（https?:\/\/[^）]+）|https?:\/\/[^\s，。！？；、<>）]+/gi, "").trim();
    if (line) result.push(line);
  }
  return result.join("\n\n");
}

function strings(values?: string[]) {
  return Array.isArray(values) ? values.filter((s): s is string => typeof s === "string").map(s => s.trim()).filter(Boolean) : [];
}

// Generate all clipboard fields and the package from this version of the draft.
// The template selected for the *next* draft cannot affect the current one.
// Flag comparable quantities, never list numbers, URLs or version identifiers on their own.
function quantities(input: string) {
  const text = input.normalize("NFKC").replace(/https?:\/\/[^\s，。！？、]+/giu, " ").replace(/(\d),(?=\d{3}(?!\d))/g, "$1");
  const units = /(?<![\d.a-z])\d+(?:\.\d+)?[ \t]*(?:%|个百分点|倍|亿元|万元|美元|欧元|人民币|元|毫秒|秒钟?|分钟|小时|天|周|个月|万人|人次|人|GB|MB|KB|TB|GiB|MiB|ms|tokens?)(?![a-z])/gi;
  return new Set((text.match(units) || []).map(value => value.replace(/[ \t]/g, "").toLowerCase()));
}

export function publication({ post, title: input, content, images, reference }: Draft) {
  const platform = post.platform;
  const channel = Object.hasOwn(channels, platform) ? channels[platform] : channels.custom;
  const video = platform === "short_video";
  const note = platform === "xiaohongshu";
  const rich = platform === "wechat" || platform === "toutiao" || platform === "newsletter";
  const x = platform === "x_thread" || platform === "x_post";
  const title = x ? "" : input.trim();
  const body = x ? content : articleBody(content, title);
  const posts = x ? xPosts(platform === "x_thread" ? readParts(body) : [body]) : [];
  const raw = x ? { text: posts.map(p => p.text).join("\n\n"), summary: "" } : articleText(body);
  const text = video ? narration(raw.text) : raw.text;
  const meta = post.metadata_json;
  const aiSummary = !x && !!meta?.ai_enhanced && content === post.content_md && typeof meta.summary === "string"
    && count(meta.summary) <= 120 ? meta.summary.trim() : "";
  const summary = aiSummary || (video ? articleText(text).summary : raw.summary);
  const tags = [...new Set(strings(meta?.hashtags).map(t => "#" + t.replace(/^[#＃]+/, "")).filter(t => t.length > 1))];
  const sources = [...new Set(strings(meta?.source_urls).filter(url => {
    if (!/^https?:\/\/\S+$/i.test(url)) return false;
    try {
      const parsed = new URL(url);
      return !parsed.username && !parsed.password;
    } catch { return false; }
  }))];
  const issues: string[] = [];
  if (!x && !title) issues.push("还没有标题。");
  if (!text) issues.push(video ? "没有可读的口播词。请用「口播｜」标出台词。" : "还没有正文。");
  else if (text === title || (meta?.needs_material && content === post.content_md)) {
    issues.push("只有选题或一句提示，请补充有依据的事实。");
  }
  if (meta?.unverified_event_ids?.length) issues.push("含尚未核实的线索，请对照原文确认措辞。");
  if (meta?.ai_enhanced && reference?.trim()) {
    const known = quantities(reference);
    const added = [...quantities([title, text, aiSummary].join("\n"))].filter(q => !known.has(q));
    if (added.length) {
      const baseline = meta.parent_post_id ? "上一版" : "本次素材";
      issues.push(baseline + "未见 " + added.slice(0, 5).join("、") + (added.length > 5 ? " 等" : "") + "。如为推算，请核对计算依据。");
    }
  }
  if (/^(?:#{1,4}\s*)?(?:原稿事实|观察与思考|多方观点与社区反馈|创作切入点|待补充|在此填写)(?:\s*$|[：:])/m.test(body) ||
    /(?:\{\{[^}\n]+\}\}|【待(?:填|补|核)[^】]*】|^\s*\{\s*"(?:content_md|title)")/m.test(body)) {
    issues.push("正文疑似含提纲、占位符或格式残留，请检查。");
  }
  if (channel.target && count(title) > channel.target) {
    issues.push("标题比" + (platform === "wechat" ? "公众号草稿接口的 32 字" : "编辑建议的 " + channel.target + " 字") + "多 " + (count(title) - channel.target) + " 字。");
  }
  if (note && count(text) > 1000) issues.push("笔记正文超过 1,000 字的编辑建议，请核对发布页。");
  if (note && !images.length) issues.push("图文笔记还需要配图，可在工坊编排或在平台上传。");
  if (posts.some(p => !p.text) && text) issues.push("串帖里有空帖，请补齐或移除。");
  const long = posts.flatMap((p, i) => p.length > X_LIMIT ? [i + 1] : []);
  if (long.length) issues.push("第 " + long.join("、") + " 帖超过标准 280 加权字符。" + (posts.length > 1 ? "可在预览中拆分。" : "建议精简或改用串帖。"));
  if (x && images.some(img => img.after < 1 || img.after > posts.length)) issues.push("请将每张配图分配到对应的帖子。");
  if (x && posts.some((_, index) => images.filter(img => img.after === index + 1).length > 4)) issues.push("单帖超过 4 张图片，请调整分配。");
  const missing = images.filter(img => !img.src).length;
  if (missing) issues.push("此浏览器缺少 " + missing + " 张配图。请补齐或移除后再打包。");
  return { channel, video, note, rich, x, title, body, posts, text, summary, aiSummary, script: video ? raw.text : "",
    tags, sources, issues, missing };
}

type Fields = ReturnType<typeof publication>;

function download(data: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(data);
  a.download = name;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

const pad = (n: number) => String(n).padStart(2, "0");

function assetName(image: StudioImage, i: number, x: boolean) {
  const role = image.after === -1 ? "封面" : x ? "第" + pad(image.after) + "帖" : "配图";
  return "图片/" + pad(i + 1) + "-" + role + (image.src.startsWith("data:image/jpeg") ? ".jpg" : ".png");
}

// Keep private prompts, notes, service configuration and draft history out of the ZIP.
export async function publicationZip(fields: Fields, pictures: StudioImage[], article: HTMLElement | null) {
  if (fields.missing) throw new Error("请先补齐配图。");
  const { zipSync, strToU8 } = await import("fflate");
  const files: Record<string, Uint8Array> = {};
  const add = (name: string, value: string) => {
    if (value) files[name] = strToU8(value);
  };
  add("标题.txt", fields.title);
  add(fields.video ? "口播词.txt" : fields.note ? "笔记.txt" : "正文.txt", fields.text);
  add(fields.video ? "发布描述.txt" : "摘要.txt", fields.summary);
  add("话题.txt", fields.tags.join(" "));
  add("来源.txt", fields.sources.join("\n"));
  if (fields.video && fields.script !== fields.text) add("完整脚本.txt", fields.script);
  if (!fields.x && !fields.video && !fields.note) add("正文.md", fields.body);
  if (fields.posts.length > 1) fields.posts.forEach((p, i) => add("串帖/" + pad(i + 1) + ".txt", p.text));
  const names = pictures.map((image, i) => {
    const name = assetName(image, i, fields.x);
    if (!/^data:image\/(?:jpeg|png);base64,/.test(image.src)) throw new Error("请检查第 " + (i + 1) + " 张图片。");
    const raw = atob(image.src.slice(image.src.indexOf(",") + 1));
    const bytes = new Uint8Array(raw.length);
    for (let j = 0; j < raw.length; j++) bytes[j] = raw.charCodeAt(j);
    files[name] = bytes;
    return name;
  });
  if (article) {
    const inline = names.filter((_, i) => pictures[i].after >= 0);
    add("图文.html", articleDocument(article, fields.title, inline));
  }
  const zip = zipSync(files, { level: 0 });
  return new Blob([new Uint8Array(zip)], { type: "application/zip" });
}

export function StudioDelivery({ post, title, content, images, reference, disabled, onEdit, onArrange }: Props) {
  const fields = useMemo(() => publication({ post, title, content, images, reference }), [post, title, content, images, reference]);
  const { channel, video, note, x, posts, rich, text, summary, issues, missing } = fields;
  const [packing, setPacking] = useState(false);
  const [notice, setNotice] = useState("");
  const [manual, setManual] = useState("");
  const article = useRef<HTMLElement>(null);
  const [printing, setPrinting] = useState(false);

  // Render rich HTML only when requested. No duplicate article tree while typing.
  function snapshot() {
    flushSync(() => setPrinting(true));
    const node = article.current;
    setPrinting(false);
    if (!node) throw new Error("排版未就绪，请重试。");
    return node;
  }
  const pictures = useMemo(() => [...images].sort((a, b) => a.after - b.after), [images]);
  const inline = useMemo(() => pictures.filter(img => img.after >= 0), [pictures]);
  const filename = (fields.title || channel.label).replace(/[\\/:*?"<>|\u0000-\u001f]/g, "").slice(0, 64) || "稿件";
  const label = video ? "口播词" : note ? "笔记正文" : x ? posts.length > 1 ? "整串" : "帖子" : "正文";
  const main = rich ? inline.length ? "图文" : "排版正文" : label;
  const stillMissing = rich && inline.some(i => !i.src);
  const busy = disabled || packing;
  const present = new Set(text.match(/#[\p{L}\p{N}_]+/gu));
  const noteTags = fields.tags.filter(tag => !present.has(tag));
  const hint = x ? "长度按标准 280 加权字符估算，含序号和链接。" :
    video ? "口播词和发布描述可分别复制。请对照完整脚本检查台词。" :
    note ? "先上传图片，再分别粘贴标题和笔记。" :
    rich ? "标题单独粘贴。若平台过滤了图片，可从发布包上传。" :
    "先复制正文，再按需填写标题和其他字段。";

  useEffect(() => {
    setNotice("");
    setManual("");
  }, [fields]);

  async function copy(name: string, value: string, formatted = false) {
    setManual("");
    try {
      if (formatted) {
        const copied = await copyArticle(snapshot(), value);
        setNotice(copied ? "已复制" + name : "浏览器仅支持纯文本，已复制正文。");
      } else {
        await navigator.clipboard.writeText(value);
        setNotice("已复制" + name);
      }
    } catch {
      setManual(value);
      setNotice("无法访问剪贴板，请手动复制下方文本。");
    }
  }

  async function pack() {
    setPacking(true);
    setManual("");
    setNotice("");
    try {
      const file = await publicationZip(fields, pictures, rich ? snapshot() : null);
      download(file, filename + "-发布包.zip");
      setNotice("已生成 ZIP 发布包。");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "导出失败，请重试。");
    } finally {
      setPacking(false);
    }
  }

  function row(name: string, value: string, detail?: string, tweetable = false) {
    return value ? (
      <div key={name} className="flex items-start gap-1 py-1">
        <details className="group min-w-0 flex-1">
          <summary className="flex min-h-9 cursor-pointer list-none items-center gap-1.5 text-[13px] font-medium text-ink [&::-webkit-details-marker]:hidden">
            <ChevronDown size={14} className="shrink-0 text-ink-3 transition-transform group-open:rotate-180" />
            {name}<span className="ml-auto text-xs font-normal tabular-nums text-ink-3">{detail || count(value) + " 字"}</span>
          </summary>
          <p className="max-h-48 select-text overflow-auto whitespace-pre-wrap pb-2 pl-5 text-[13px] leading-6 text-ink-2 [overflow-wrap:anywhere]">{value}</p>
        </details>
        {name !== main && (
          <div className="flex shrink-0 items-center gap-0.5">
            <button type="button" className={link} disabled={busy} aria-label={"复制" + name} onClick={() => void copy(name, value)}>
              <Copy size={14} />复制
            </button>
            {tweetable && (
              <button
                type="button"
                className={link}
                disabled={busy}
                aria-label={name + " 在 X 起草"}
                onClick={() =>
                  window.open(
                    "https://x.com/intent/tweet?" + new URLSearchParams({ text: value }),
                    "_blank",
                    "noopener,noreferrer"
                  )
                }
              >
                起草<ArrowUpRight size={13} />
              </button>
            )}
          </div>
        )}
      </div>
    ) : null;
  }

  return (
    <section aria-label="发布准备" className="min-w-0 space-y-3 p-4 text-ink">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="inline-flex items-center gap-2 text-[15px] font-bold"><PackageOpen size={18} className="text-accent-fg" />发布准备</h2>
        <span className="text-xs font-medium text-ink-2">{channel.label}</span>
      </div>

      {issues.length > 0 && (
        <details className="group rounded-lg bg-amber-500/10 px-3 text-[13px] leading-5 text-amber-800 dark:text-amber-300">
          <summary className="flex cursor-pointer list-none items-center gap-2 py-2 font-medium [&::-webkit-details-marker]:hidden">
            <CircleAlert className="shrink-0" size={15} />{issues.length === 1 ? issues[0] : issues.length + " 项待核对"}
            <ChevronDown className="ml-auto shrink-0 transition-transform group-open:rotate-180" size={15} />
          </summary>
          {issues.length > 1 && <ul className="list-disc space-y-1 pl-4 text-xs leading-5">{issues.map(issue => <li key={issue}>{issue}</li>)}</ul>}
          <button disabled={busy} type="button" className={button + " mb-1"} onClick={onEdit}><PencilLine size={13} />修改文稿</button>
        </details>
      )}

      <div>
        <button type="button" disabled={busy || !text || stillMissing} onClick={() => void copy(main, text, rich)}
          className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg bg-accent px-3 text-sm font-semibold text-white shadow-action hover:brightness-95 disabled:opacity-50">
          <Copy size={16} />复制{main}
        </button>
        <p role="status" className="mt-2 text-xs leading-5 text-ink-2">{notice || hint}</p>
        {manual && <textarea aria-label="手动复制" rows={4} readOnly value={manual} onFocus={e => e.target.select()}
          className="mt-2 block w-full rounded-md border border-line bg-surface p-2 text-sm" />}
      </div>
      <div className="divide-y divide-line border-y border-line">
        {row("标题", fields.title, channel.target ? count(fields.title) + " 字 · 建议 " + channel.target + " 以内" : "")}
        {x ? posts.map((p, i) => row("第 " + (i + 1) + " 帖", p.text, "估算 " + p.length + " / " + X_LIMIT, Boolean(p.text && p.length <= X_LIMIT))) :
          row(rich ? "纯文本正文" : label, text)}
        {!x && !video && text && fields.sources.length > 0 &&
          row("正文（附参考来源）", `${text}\n\n参考来源：\n${fields.sources.join("\n")}`, `${fields.sources.length} 条链接`)}
        {video && fields.script !== text && row("完整脚本", fields.script)}
        {!x && !note && row(video ? "发布描述" : fields.aiSummary ? "AI 摘要" : "首段摘要", summary)}
        {row("建议话题", fields.tags.join(" "), fields.tags.length + " 个")}
        {note && text && noteTags.length > 0 && row("含话题笔记", text + "\n\n" + noteTags.join(" "))}
        {row("来源", fields.sources.join("\n"), fields.sources.length + " 条")}
      </div>

      <div className="flex items-center justify-between gap-1 text-[13px]">
        <span className="inline-flex min-w-0 items-center gap-1.5 font-medium"><Images size={15} />{images.length ? images.length + " 张图片" : "封面与配图"}</span>
        <button type="button" disabled={busy} onClick={onArrange} className={link}>{images.length ? "调整编排" : "添加图片"}</button>
      </div>
      {pictures.length > 0 && (
        <ul className="max-h-48 space-y-2 overflow-y-auto">
          {pictures.map((pic, i) => {
            const name = pic.after === -1 ? "封面" : x && pic.after > 0 ? "第 " + pic.after + " 帖" : "图片 " + (i + 1);
            return (
              <li key={pic.id} className="flex items-center gap-2 text-xs text-ink-2">
                {pic.src ? <img className="h-10 w-14 rounded bg-subtle object-contain" src={pic.src} alt={pic.caption || name} />
                  : <span className="w-14 text-amber-700 dark:text-amber-300">缺失</span>}
                <span className="mr-auto truncate">{name}</span>
                {pic.src && <>
                  <button type="button" className={link} disabled={busy} aria-label={"复制第 " + (i + 1) + " 张图片"}
                    onClick={async () => {
                      try { await copyImage(pic.src); setNotice("已复制" + name); }
                      catch { setNotice("无法复制图片，请下载后上传。"); }
                    }}><Copy size={14} /></button>
                  <a className={link} href={pic.src} download={imageFilename(pic)} aria-label={"下载第 " + (i + 1) + " 张图片"}><Download size={15} /></a>
                </>}
              </li>
            );
          })}
        </ul>
      )}
      <div className="space-y-1 border-t border-line pt-3">
        <button type="button" disabled={busy || (!text && !fields.script) || missing > 0} className={button + " w-full border border-line-strong"}
          onClick={() => void pack()}><Download size={15} />{packing ? "正在打包…" : "下载发布包 · ZIP"}</button>
        <div className="flex flex-wrap items-center justify-between">
          {rich && <button type="button" className={link} disabled={busy || !text || stillMissing} onClick={() => {
            download(new Blob([articleDocument(snapshot(), fields.title)], { type: "text/html;charset=utf-8" }), filename + ".html");
          }}>导出 HTML</button>}
          {video && <>
            <a className={link} target="_blank" rel="noopener noreferrer" href="https://channels.weixin.qq.com/">视频号<ArrowUpRight size={14} /></a>
            <a className={link} target="_blank" rel="noopener noreferrer" href="https://member.bilibili.com/">B 站<ArrowUpRight size={14} /></a>
          </>}
          {channel.home && <a className={link + " ml-auto"} target="_blank" rel="noopener noreferrer"
            href={channel.home}>{video ? "抖音" : post.platform === "newsletter" ? "打开知乎专栏" : "打开创作后台"}<ArrowUpRight size={14} /></a>}
        </div>
      </div>
      {printing && <div hidden>
        <ArticleSection articleRef={article} body={fields.body} wechat={post.platform === "wechat"} images={inline} />
      </div>}
    </section>
  );
}
